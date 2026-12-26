"""Minimalist GTK 4 + Libadwaita main window for Sonor."""

from __future__ import annotations

import math
import os
import random
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

from . import __app_id__, __app_name__, __version__
from .config import (
    AUDIO_EXTENSIONS,
    AppConfig,
    discover_extra_folders,
)
from .lyrics import LyricsData, find_lyrics, invalidate_lyrics_cache, parse_lrc
from .player import AudioPlayer
from .scanner import (
    LibraryScanner,
    Track,
    load_cached_tracks,
    prune_tracks_outside_folders,
    update_track_duration,
    upsert_single_track,
)
from .style import CSS
from .visualizer import MusicWave


def format_time(seconds: float) -> str:
    if not seconds or seconds < 0:
        return "0:00"
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def format_total_duration(seconds: float) -> str:
    total = int(seconds)
    if total < 60:
        return f"{total}s"
    h, rem = divmod(total, 3600)
    m = rem // 60
    if h > 0:
        return f"{h}h {m}m"
    return f"{m}m"


class TrackItem(GObject.Object):
    """Lightweight GObject wrapper for Gio.ListStore / Gtk.ListView."""

    __gtype_name__ = "SonorTrackItem"

    def __init__(self, track: Track, index: int = 0) -> None:
        super().__init__()
        self.track = track
        self.index = index


class SonorWindow(Adw.ApplicationWindow):
    def __init__(self, app: Adw.Application) -> None:
        super().__init__(application=app, title=__app_name__)

        self.config = AppConfig.load()
        self.player = AudioPlayer()
        self.scanner = LibraryScanner()

        self._all_tracks: List[Track] = []
        self._visible_tracks: List[Track] = []
        self._track_by_path: Dict[str, Track] = {}
        self._current_track: Optional[Track] = None
        self._queue: List[Track] = []
        self._history: List[str] = []
        self._favorites = set(self.config.favorites)

        self._search_text = ""
        self._active_tab = "library"
        self._seeking = False
        self._updating_seek = False
        self._updating_volume = False
        self._current_duration = 0.0
        self._lyrics: Optional[LyricsData] = None
        self._lyric_buttons: List[Gtk.Button] = []
        self._active_lyric_idx = -1
        self._cover_cache: Dict[str, Optional[Gdk.Texture]] = {}
        self._focus_mode = "lyrics" if self.config.show_lyrics else "cover"
        self._save_tick = 0
        self._folder_filter: Optional[str] = None
        self._is_miniplayer = False
        self._auto_mini = False
        self._normal_size = (self.config.window_width, self.config.window_height)
        self._normal_maximized = self.config.window_maximized
        self._vol_save_id = 0
        self._last_playing_path: Optional[str] = None
        self._current_lyric_text = ""
        self._scroll_anim_id = 0
        self._scroll_anim_start = 0.0
        self._scroll_anim_from = 0.0
        self._scroll_anim_to = 0.0
        self._glow_level = 0.0
        self._glow_last_update = 0.0
        self._glow_quant = -1
        self._glow_provider: Optional[Gtk.CssProvider] = None

        self.set_size_request(340, 120)
        self.set_default_size(self.config.window_width, self.config.window_height)
        if self.config.window_maximized:
            self.maximize()

        self._apply_theme()
        self._load_css()
        self._build_ui()
        self._setup_responsive_breakpoint()
        self._wire_player()
        self._wire_shortcuts()
        self._wire_drag_drop()

        # Connect window lifecycle
        self.connect("close-request", self._on_close_request)

        # Load cached library instantly, then scan incrementally in background
        cached = load_cached_tracks()
        if cached:
            self._set_library(cached)
            if self.config.last_track and self.config.last_track in self._track_by_path:
                self._restore_last_track(self._track_by_path[self.config.last_track])

        self._start_scan(force=False)
        self._progress_timer = GLib.timeout_add(120, self._on_progress_tick)

    # ── Theme & CSS ──────────────────────────────────────────────────────────

    def _apply_theme(self) -> None:
        sm = Adw.StyleManager.get_default()
        sm.set_color_scheme(Adw.ColorScheme.FORCE_DARK)

    def _load_css(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_string(CSS)
        self._glow_provider = Gtk.CssProvider()
        display = Gdk.Display.get_default()
        if display is not None:
            Gtk.StyleContext.add_provider_for_display(
                display, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )
            Gtk.StyleContext.add_provider_for_display(
                display, self._glow_provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1
            )

    def _get_texture(self, cover_path: Optional[str]) -> Optional[Gdk.Texture]:
        if not cover_path:
            return None
        if cover_path in self._cover_cache:
            return self._cover_cache[cover_path]
        tex: Optional[Gdk.Texture] = None
        if os.path.isfile(cover_path):
            try:
                tex = Gdk.Texture.new_from_filename(cover_path)
            except Exception:
                tex = None
        if len(self._cover_cache) > 120:
            self._cover_cache.clear()
        self._cover_cache[cover_path] = tex
        return tex

    # ── UI Construction ──────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self._toast_overlay = Adw.ToastOverlay()
        self.set_content(self._toast_overlay)

        self._root_stack = Gtk.Stack()
        self._root_stack.set_transition_type(Gtk.StackTransitionType.NONE)
        self._root_stack.set_hhomogeneous(False)
        self._root_stack.set_vhomogeneous(False)
        self._toast_overlay.set_child(self._root_stack)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self._root_stack.add_named(root, "full")
        self._root_stack.set_visible_child_name("full")

        # Header Bar
        header = Adw.HeaderBar()
        header.add_css_class("sonor-headerbar")
        header.set_centering_policy(Adw.CenteringPolicy.STRICT)

        # Left header controls
        left_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        brand_dot = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        brand_dot.set_pixel_size(16)
        brand_dot.set_opacity(0.85)
        brand_label = Gtk.Label(label=__app_name__)
        brand_label.add_css_class("sonor-brand")
        left_box.append(brand_dot)
        left_box.append(brand_label)

        self._search_toggle = Gtk.ToggleButton()
        self._search_toggle.set_icon_name("system-search-symbolic")
        self._search_toggle.set_tooltip_text("Search (Ctrl+F)")
        self._search_toggle.add_css_class("flat")
        left_box.append(self._search_toggle)
        header.pack_start(left_box)

        # Center segmented nav
        nav_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        nav_box.add_css_class("sonor-nav-box")
        self._nav_buttons: Dict[str, Gtk.ToggleButton] = {}
        first_btn: Optional[Gtk.ToggleButton] = None
        for key, label in (("library", "Library"), ("favorites", "Favorites"), ("folders", "Folders"), ("queue", "Queue")):
            btn = Gtk.ToggleButton(label=label)
            btn.add_css_class("sonor-nav-btn")
            if first_btn is None:
                first_btn = btn
                btn.set_active(True)
            else:
                btn.set_group(first_btn)
            btn.connect("toggled", self._on_nav_toggled, key)
            nav_box.append(btn)
            self._nav_buttons[key] = btn
        header.set_title_widget(nav_box)

        # Right header controls
        right_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        add_btn = Gtk.Button()
        add_btn.set_icon_name("folder-new-symbolic")
        add_btn.set_tooltip_text("Add Music Folder (Ctrl+Shift+O)")
        add_btn.add_css_class("flat")
        add_btn.connect("clicked", lambda *_: self._pick_folder_dialog())
        right_box.append(add_btn)

        self._panel_toggle = Gtk.ToggleButton()
        self._panel_toggle.set_icon_name("sidebar-show-right-symbolic")
        self._panel_toggle.set_tooltip_text("Now Playing & Lyrics (L)")
        self._panel_toggle.add_css_class("flat")
        self._panel_toggle.set_active(True)
        self._panel_toggle.connect("toggled", self._on_panel_toggled)
        right_box.append(self._panel_toggle)

        mini_toggle_btn = Gtk.Button()
        mini_toggle_btn.set_icon_name("view-restore-symbolic")
        mini_toggle_btn.set_tooltip_text("Miniplayer (Ctrl+M)")
        mini_toggle_btn.add_css_class("flat")
        mini_toggle_btn.connect("clicked", lambda *_: self.toggle_miniplayer())
        right_box.append(mini_toggle_btn)

        menu_btn = Gtk.MenuButton()
        menu_btn.set_icon_name("open-menu-symbolic")
        menu_btn.set_tooltip_text("Menu")
        menu_btn.add_css_class("flat")
        menu_btn.set_menu_model(self._build_menu())
        right_box.append(menu_btn)
        header.pack_end(right_box)

        root.append(header)

        # Search bar
        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_placeholder_text("Search title, artist, album, format…")
        self._search_entry.add_css_class("sonor-search-entry")
        self._search_entry.set_hexpand(True)
        self._search_entry.connect("search-changed", self._on_search_changed)

        search_clamp = Adw.Clamp(maximum_size=520)
        search_clamp.set_child(self._search_entry)

        self._search_bar = Gtk.SearchBar()
        self._search_bar.set_child(search_clamp)
        self._search_bar.connect_entry(self._search_entry)
        self._search_toggle.bind_property(
            "active", self._search_bar, "search-mode-enabled",
            GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
        )
        root.append(self._search_bar)

        # Slim scan progress bar
        self._scan_bar = Gtk.ProgressBar()
        self._scan_bar.set_visible(False)
        root.append(self._scan_bar)

        # Main middle area (content stack + Now Playing / Lyrics panel)
        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        body.set_vexpand(True)
        body.set_hexpand(True)
        root.append(body)

        self._main_stack = Gtk.Stack()
        self._main_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._main_stack.set_transition_duration(220)
        self._main_stack.set_hhomogeneous(False)
        self._main_stack.set_vhomogeneous(False)
        self._main_stack.set_hexpand(True)
        self._main_stack.set_vexpand(True)
        body.append(self._main_stack)

        self._main_stack.add_named(self._build_library_page(), "library")
        self._main_stack.add_named(self._build_favorites_page(), "favorites")
        self._main_stack.add_named(self._build_folders_page(), "folders")
        self._main_stack.add_named(self._build_queue_page(), "queue")

        # Right Focus Panel wrapped in smooth Gtk.Revealer for silky open/close glide
        self._focus_panel = self._build_focus_panel()
        self._focus_revealer = Gtk.Revealer()
        self._focus_revealer.set_transition_type(Gtk.RevealerTransitionType.SLIDE_LEFT)
        self._focus_revealer.set_transition_duration(240)
        self._focus_revealer.set_reveal_child(True)
        self._focus_revealer.set_child(self._focus_panel)
        body.append(self._focus_revealer)

        # Bottom Transport Bar
        root.append(self._build_player_bar())

        # Miniplayer view (built after transport bar so shared adjustment & shuffle exist)
        self._root_stack.add_named(self._build_miniplayer_page(), "mini")
        self._update_volume_icon()
        self._update_favorite_button()

    def _build_miniplayer_page(self) -> Gtk.Widget:
        """Compact, draggable minimalist miniplayer sharing live state & seek."""
        handle = Gtk.WindowHandle()
        handle.add_css_class("sonor-mini-root")

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        handle.set_child(outer)

        content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        content.set_margin_start(12)
        content.set_margin_end(10)
        content.set_margin_top(10)
        content.set_margin_bottom(8)
        content.set_vexpand(True)
        content.set_valign(Gtk.Align.CENTER)
        outer.append(content)

        # Rounded miniplayer album art
        art_frame = Gtk.Box()
        art_frame.set_size_request(82, 82)
        art_frame.set_overflow(Gtk.Overflow.HIDDEN)
        art_frame.set_valign(Gtk.Align.CENTER)
        art_frame.add_css_class("sonor-mini-art-frame")
        self._mp_cover_stack = Gtk.Stack()
        self._mp_cover_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._mp_cover_stack.set_transition_duration(220)
        self._mp_cover_img = Gtk.Picture()
        self._mp_cover_img.set_content_fit(Gtk.ContentFit.COVER)
        self._mp_cover_img.set_size_request(82, 82)
        self._mp_cover_stack.add_named(self._mp_cover_img, "art")
        mp_ph = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        mp_ph.set_pixel_size(32)
        mp_ph.set_opacity(0.45)
        self._mp_cover_stack.add_named(mp_ph, "placeholder")
        self._mp_cover_stack.set_visible_child_name("placeholder")
        art_frame.append(self._mp_cover_stack)
        content.append(art_frame)

        # Right side: info + corner actions + transport
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        right.set_hexpand(True)
        right.set_valign(Gtk.Align.CENTER)
        content.append(right)

        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        meta_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        meta_box.set_hexpand(True)

        self._mp_title = Gtk.Label(label="Not playing")
        self._mp_title.set_xalign(0.0)
        self._mp_title.set_ellipsize(Pango.EllipsizeMode.END)
        self._mp_title.add_css_class("sonor-mini-title")
        meta_box.append(self._mp_title)

        self._mp_artist = Gtk.Label(label="Pick a track in full view")
        self._mp_artist.set_xalign(0.0)
        self._mp_artist.set_ellipsize(Pango.EllipsizeMode.END)
        self._mp_artist.add_css_class("sonor-mini-artist")
        meta_box.append(self._mp_artist)

        self._mp_lyric = Gtk.Label(label="")
        self._mp_lyric.set_xalign(0.0)
        self._mp_lyric.set_ellipsize(Pango.EllipsizeMode.END)
        self._mp_lyric.add_css_class("sonor-mini-lyric")
        self._mp_lyric.set_visible(False)
        meta_box.append(self._mp_lyric)
        top_row.append(meta_box)

        # Corner window buttons
        corner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        corner.set_valign(Gtk.Align.START)

        expand_btn = Gtk.Button()
        expand_btn.set_icon_name("view-fullscreen-symbolic")
        expand_btn.set_tooltip_text("Expand to Full Player (Ctrl+M)")
        expand_btn.add_css_class("flat")
        expand_btn.add_css_class("sonor-mini-ctrl")
        expand_btn.connect("clicked", lambda *_: self.set_miniplayer(False))
        corner.append(expand_btn)

        close_btn = Gtk.Button()
        close_btn.set_icon_name("window-close-symbolic")
        close_btn.set_tooltip_text("Close")
        close_btn.add_css_class("flat")
        close_btn.add_css_class("sonor-mini-ctrl")
        close_btn.connect("clicked", lambda *_: self.close())
        corner.append(close_btn)
        top_row.append(corner)
        right.append(top_row)

        # Compact transport row
        ctrl_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        ctrl_row.set_margin_top(2)

        self._mp_shuffle_btn = Gtk.ToggleButton()
        self._mp_shuffle_btn.set_icon_name("media-playlist-shuffle-symbolic")
        self._mp_shuffle_btn.set_tooltip_text("Shuffle (S)")
        self._mp_shuffle_btn.add_css_class("flat")
        self._mp_shuffle_btn.add_css_class("sonor-mini-ctrl")
        self._mp_shuffle_btn.set_active(self.config.shuffle)
        self._mp_shuffle_btn.bind_property(
            "active", self._shuffle_btn, "active",
            GObject.BindingFlags.BIDIRECTIONAL | GObject.BindingFlags.SYNC_CREATE,
        )
        ctrl_row.append(self._mp_shuffle_btn)

        mp_prev = Gtk.Button()
        mp_prev.set_icon_name("media-skip-backward-symbolic")
        mp_prev.set_tooltip_text("Previous (P)")
        mp_prev.add_css_class("flat")
        mp_prev.add_css_class("sonor-mini-ctrl")
        mp_prev.connect("clicked", lambda *_: self._play_previous())
        ctrl_row.append(mp_prev)

        self._mp_play_btn = Gtk.Button()
        self._mp_play_btn.set_icon_name("media-playback-start-symbolic")
        self._mp_play_btn.set_tooltip_text("Play / Pause (Space)")
        self._mp_play_btn.add_css_class("sonor-mini-play-btn")
        self._mp_play_btn.connect("clicked", lambda *_: self._on_play_pause_clicked())
        ctrl_row.append(self._mp_play_btn)

        mp_next = Gtk.Button()
        mp_next.set_icon_name("media-skip-forward-symbolic")
        mp_next.set_tooltip_text("Next (N)")
        mp_next.add_css_class("flat")
        mp_next.add_css_class("sonor-mini-ctrl")
        mp_next.connect("clicked", lambda *_: self._play_next())
        ctrl_row.append(mp_next)

        self._mp_fav_btn = Gtk.Button()
        self._mp_fav_btn.set_icon_name("non-starred-symbolic")
        self._mp_fav_btn.set_tooltip_text("Favorite (F)")
        self._mp_fav_btn.add_css_class("flat")
        self._mp_fav_btn.add_css_class("sonor-mini-ctrl")
        self._mp_fav_btn.connect("clicked", lambda *_: self._toggle_current_favorite())
        ctrl_row.append(self._mp_fav_btn)

        self._mp_mute_btn = Gtk.Button()
        self._mp_mute_btn.set_icon_name("audio-volume-high-symbolic")
        self._mp_mute_btn.set_tooltip_text("Mute (M)")
        self._mp_mute_btn.add_css_class("flat")
        self._mp_mute_btn.add_css_class("sonor-mini-ctrl")
        self._mp_mute_btn.connect("clicked", lambda *_: self._toggle_mute())
        ctrl_row.append(self._mp_mute_btn)

        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        ctrl_row.append(spacer)

        self._mini_wave = MusicWave(bars=8, mode="mini")
        self._mini_wave.set_size_request(40, 20)
        self._mini_wave.set_valign(Gtk.Align.CENTER)
        self._mini_wave.set_margin_end(2)
        ctrl_row.append(self._mini_wave)

        self._mp_time_label = Gtk.Label(label="0:00 / 0:00")
        self._mp_time_label.add_css_class("sonor-mini-time")
        ctrl_row.append(self._mp_time_label)
        right.append(ctrl_row)

        # Edge-to-edge slim seek slider sharing self._seek_adj
        self._mp_seek = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self._seek_adj)
        self._mp_seek.set_draw_value(False)
        self._mp_seek.set_hexpand(True)
        self._mp_seek.add_css_class("sonor-mini-seek")
        self._attach_seek_handlers(self._mp_seek)
        outer.append(self._mp_seek)

        return handle

    def _setup_responsive_breakpoint(self) -> None:
        """Automatically show compact miniplayer when user shrinks window narrow."""
        cond = Adw.BreakpointCondition.parse("max-width: 520sp")
        bp = Adw.Breakpoint.new(cond)
        bp.connect("apply", self._on_narrow_breakpoint_apply)
        bp.connect("unapply", self._on_narrow_breakpoint_unapply)
        self.add_breakpoint(bp)

    def _on_narrow_breakpoint_apply(self, _bp: Adw.Breakpoint) -> None:
        if not self._is_miniplayer:
            self._auto_mini = True
            self._root_stack.set_visible_child_name("mini")

    def _on_narrow_breakpoint_unapply(self, _bp: Adw.Breakpoint) -> None:
        if self._auto_mini and not self._is_miniplayer:
            self._auto_mini = False
            self._root_stack.set_visible_child_name("full")

    def toggle_miniplayer(self) -> None:
        self.set_miniplayer(not self._is_miniplayer)

    def set_miniplayer(self, enable: bool) -> None:
        if enable == self._is_miniplayer and not (not enable and self._auto_mini):
            return
        if enable:
            if not self._auto_mini:
                self._normal_maximized = self.is_maximized()
                if not self._normal_maximized:
                    w, h = self.get_width(), self.get_height()
                    if w > 520 and h > 260:
                        self._normal_size = (w, h)
            self._is_miniplayer = True
            self._auto_mini = False
            if self.is_maximized():
                self.unmaximize()
            self._root_stack.set_visible_child_name("mini")
            self.set_default_size(456, 120)
            self.queue_resize()
        else:
            self._is_miniplayer = False
            self._auto_mini = False
            self._root_stack.set_visible_child_name("full")
            nw, nh = self._normal_size
            self.set_default_size(max(780, nw), max(520, nh))
            if self._normal_maximized:
                self.maximize()
            self.queue_resize()

    def _build_menu(self) -> Gio.Menu:
        menu = Gio.Menu()

        file_sec = Gio.Menu()
        file_sec.append("Open Audio Files…", "win.open-files")
        file_sec.append("Add Music Folder…", "win.add-folder")
        file_sec.append("Rescan Library", "win.rescan")
        file_sec.append("Miniplayer", "win.miniplayer")
        menu.append_section(None, file_sec)

        sort_menu = Gio.Menu()
        for key, label in (
            ("title", "Title"),
            ("artist", "Artist"),
            ("album", "Album"),
            ("duration", "Duration"),
            ("date_added", "Recently Added"),
        ):
            sort_menu.append(label, f"win.sort::{key}")
        menu.append_submenu("Sort By", sort_menu)

        theme_menu = Gio.Menu()
        theme_menu.append("System", "win.theme::system")
        theme_menu.append("Light", "win.theme::light")
        theme_menu.append("Dark", "win.theme::dark")
        menu.append_submenu("Appearance", theme_menu)

        help_sec = Gio.Menu()
        help_sec.append("Keyboard Shortcuts", "win.shortcuts")
        help_sec.append("About Sonor", "win.about")
        menu.append_section(None, help_sec)

        self._register_actions()
        return menu

    def _register_actions(self) -> None:
        def add(name: str, cb, param_type=None):
            act = Gio.SimpleAction.new(name, param_type)
            act.connect("activate", cb)
            self.add_action(act)

        add("open-files", lambda *_: self._pick_files_dialog())
        add("add-folder", lambda *_: self._pick_folder_dialog())
        add("rescan", lambda *_: self._start_scan(force=True))
        add("miniplayer", lambda *_: self.toggle_miniplayer())
        add("sort", self._on_sort_action, GLib.VariantType.new("s"))
        add("theme", self._on_theme_action, GLib.VariantType.new("s"))
        add("shortcuts", lambda *_: self._show_shortcuts_dialog())
        add("about", lambda *_: self._show_about_dialog())

    def _create_track_listview(self, store: Gio.ListStore) -> Gtk.ListView:
        sel = Gtk.NoSelection.new(store)
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._on_row_setup)
        factory.connect("bind", self._on_row_bind)

        lv = Gtk.ListView.new(sel, factory)
        lv.add_css_class("sonor-track-list")
        lv.set_single_click_activate(True)
        lv.set_vexpand(True)
        lv.set_hexpand(True)
        lv.connect("activate", self._on_list_activate, store)
        return lv

    def _build_library_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        # Subtle summary & quick-filter bar
        sub = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sub.add_css_class("sonor-subtle-bar")
        self._summary_label = Gtk.Label(label="0 tracks")
        self._summary_label.set_halign(Gtk.Align.START)
        self._summary_label.set_hexpand(True)
        sub.append(self._summary_label)

        self._clear_filter_btn = Gtk.Button(label="Clear folder filter")
        self._clear_filter_btn.add_css_class("flat")
        self._clear_filter_btn.set_visible(False)
        self._clear_filter_btn.connect("clicked", lambda *_: self._clear_folder_filter())
        sub.append(self._clear_filter_btn)

        shuffle_all = Gtk.Button(label="Shuffle")
        shuffle_all.add_css_class("flat")
        shuffle_all.set_tooltip_text("Shuffle and play all visible tracks")
        shuffle_all.connect("clicked", lambda *_: self._shuffle_play_all())
        sub.append(shuffle_all)
        box.append(sub)

        self._library_stack = Gtk.Stack()
        self._library_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._library_stack.set_transition_duration(200)
        self._library_stack.set_vexpand(True)
        box.append(self._library_stack)

        # Track list
        self._library_store = Gio.ListStore.new(TrackItem)
        lv = self._create_track_listview(self._library_store)
        sw = self._make_smooth_scrolled()
        sw.set_child(lv)
        self._library_stack.add_named(sw, "list")

        # Empty state
        empty = Adw.StatusPage()
        empty.set_icon_name("folder-music-symbolic")
        empty.set_title("No music found yet")
        empty.set_description(
            "Add any folder containing your internal audio files — MP3, FLAC, M4A, AAC, OGG, Opus, WAV, WMA, and more."
        )
        btn_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        btn_box.set_halign(Gtk.Align.CENTER)
        b_add = Gtk.Button(label="Add Music Folder")
        b_add.add_css_class("suggested-action")
        b_add.add_css_class("pill")
        b_add.connect("clicked", lambda *_: self._pick_folder_dialog())
        b_open = Gtk.Button(label="Open Files")
        b_open.add_css_class("pill")
        b_open.connect("clicked", lambda *_: self._pick_files_dialog())
        btn_box.append(b_add)
        btn_box.append(b_open)
        empty.set_child(btn_box)
        self._empty_status = empty
        self._library_stack.add_named(empty, "empty")

        return box

    def _build_favorites_page(self) -> Gtk.Widget:
        self._fav_stack = Gtk.Stack()
        self._fav_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._fav_stack.set_transition_duration(200)
        self._fav_stack.set_vexpand(True)

        self._fav_store = Gio.ListStore.new(TrackItem)
        lv = self._create_track_listview(self._fav_store)
        sw = self._make_smooth_scrolled()
        sw.set_child(lv)
        self._fav_stack.add_named(sw, "list")

        empty = Adw.StatusPage()
        empty.set_icon_name("starred-symbolic")
        empty.set_title("No favorites yet")
        empty.set_description("Tap the heart icon on any song to keep it close.")
        self._fav_stack.add_named(empty, "empty")
        return self._fav_stack

    def _build_folders_page(self) -> Gtk.Widget:
        sw = self._make_smooth_scrolled()
        sw.set_vexpand(True)

        clamp = Adw.Clamp(maximum_size=640)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)
        sw.set_child(clamp)

        self._folders_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=20)
        clamp.set_child(self._folders_container)
        self._rebuild_folders_page()
        return sw

    def _rebuild_folders_page(self) -> None:
        while (child := self._folders_container.get_first_child()) is not None:
            self._folders_container.remove(child)

        # Active folders group
        g_active = Adw.PreferencesGroup()
        g_active.set_title("Music Folders")
        g_active.set_description("Sonor scans these folders recursively for all internal audio formats.")

        add_row = Adw.ActionRow()
        add_row.set_title("Add Folder…")
        add_row.set_subtitle("Include internal storage, Downloads, SD cards, or Windows partitions")
        add_row.set_activatable(True)
        add_icon = Gtk.Image.new_from_icon_name("list-add-symbolic")
        add_row.add_suffix(add_icon)
        add_row.connect("activated", lambda *_: self._pick_folder_dialog())
        g_active.add(add_row)

        folder_counts: Dict[str, int] = {}
        for t in self._all_tracks:
            for root_f in self.config.folders:
                try:
                    if t.path.startswith(os.path.realpath(root_f)):
                        folder_counts[root_f] = folder_counts.get(root_f, 0) + 1
                except OSError:
                    pass

        for folder in self.config.folders:
            row = Adw.ActionRow()
            row.set_title(Path(folder).name or folder)
            count = folder_counts.get(folder, 0)
            row.set_subtitle(f"{folder}  ·  {count} {'track' if count == 1 else 'tracks'}")
            row.set_activatable(True)
            row.connect("activated", self._on_filter_folder, folder)

            btn_rm = Gtk.Button()
            btn_rm.set_icon_name("user-trash-symbolic")
            btn_rm.set_tooltip_text("Remove folder")
            btn_rm.add_css_class("flat")
            btn_rm.set_valign(Gtk.Align.CENTER)
            btn_rm.connect("clicked", self._on_remove_folder, folder)
            row.add_suffix(btn_rm)
            g_active.add(row)

        self._folders_container.append(g_active)

        # Suggested internal folders on this system
        existing_real = {os.path.realpath(f) for f in self.config.folders if os.path.exists(f)}
        suggestions = [f for f in discover_extra_folders() if os.path.realpath(f) not in existing_real]
        if suggestions:
            g_sugg = Adw.PreferencesGroup()
            g_sugg.set_title("Quick Add")
            g_sugg.set_description("Other locations on this computer that may contain music.")
            for sf in suggestions:
                row = Adw.ActionRow()
                row.set_title(Path(sf).name or sf)
                row.set_subtitle(sf)
                b = Gtk.Button(label="Add")
                b.add_css_class("flat")
                b.set_valign(Gtk.Align.CENTER)
                b.connect("clicked", self._on_quick_add_folder, sf)
                row.add_suffix(b)
                g_sugg.add(row)
            self._folders_container.append(g_sugg)

        # Supported formats summary card
        g_fmt = Adw.PreferencesGroup()
        g_fmt.set_title("Supported Formats")
        fmt_row = Adw.ActionRow()
        fmt_list = ", ".join(sorted(ext.lstrip(".").upper() for ext in AUDIO_EXTENSIONS))
        fmt_row.set_title("All local audio codecs")
        fmt_row.set_subtitle(fmt_list + " · Synced .LRC lyrics")
        fmt_row.set_subtitle_lines(3)
        g_fmt.add(fmt_row)
        self._folders_container.append(g_fmt)

    def _build_queue_page(self) -> Gtk.Widget:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sub = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sub.add_css_class("sonor-subtle-bar")
        self._queue_label = Gtk.Label(label="Up next")
        self._queue_label.set_halign(Gtk.Align.START)
        self._queue_label.set_hexpand(True)
        sub.append(self._queue_label)
        clear_btn = Gtk.Button(label="Clear")
        clear_btn.add_css_class("flat")
        clear_btn.connect("clicked", lambda *_: self._clear_queue())
        sub.append(clear_btn)
        box.append(sub)

        self._queue_stack = Gtk.Stack()
        self._queue_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._queue_stack.set_transition_duration(200)
        self._queue_stack.set_vexpand(True)
        box.append(self._queue_stack)

        self._queue_store = Gio.ListStore.new(TrackItem)
        lv = self._create_track_listview(self._queue_store)
        sw = self._make_smooth_scrolled()
        sw.set_child(lv)
        self._queue_stack.add_named(sw, "list")

        empty = Adw.StatusPage()
        empty.set_icon_name("view-list-symbolic")
        empty.set_title("Queue is empty")
        empty.set_description("Use the menu on any track to play it next or add it to the queue.")
        self._queue_stack.add_named(empty, "empty")
        return box

    def _build_focus_panel(self) -> Gtk.Widget:
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        panel.add_css_class("sonor-focus-panel")
        panel.set_size_request(330, -1)
        panel.set_margin_top(0)
        panel.set_margin_bottom(0)

        # Mini switcher: Cover / Lyrics
        sw_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        sw_box.add_css_class("sonor-nav-box")
        sw_box.set_halign(Gtk.Align.CENTER)
        sw_box.set_margin_top(16)

        self._btn_focus_cover = Gtk.ToggleButton(label="Cover")
        self._btn_focus_cover.add_css_class("sonor-nav-btn")
        self._btn_focus_lyrics = Gtk.ToggleButton(label="Lyrics")
        self._btn_focus_lyrics.add_css_class("sonor-nav-btn")
        self._btn_focus_lyrics.set_group(self._btn_focus_cover)

        if self._focus_mode == "lyrics":
            self._btn_focus_lyrics.set_active(True)
        else:
            self._btn_focus_cover.set_active(True)

        self._btn_focus_cover.connect("toggled", self._on_focus_mode_changed, "cover")
        self._btn_focus_lyrics.connect("toggled", self._on_focus_mode_changed, "lyrics")
        sw_box.append(self._btn_focus_cover)
        sw_box.append(self._btn_focus_lyrics)
        panel.append(sw_box)

        self._focus_stack = Gtk.Stack()
        self._focus_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._focus_stack.set_transition_duration(180)
        self._focus_stack.set_hhomogeneous(False)
        self._focus_stack.set_vhomogeneous(False)
        self._focus_stack.set_vexpand(True)
        panel.append(self._focus_stack)

        # ── Cover sub-view
        cover_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        cover_box.set_valign(Gtk.Align.CENTER)
        cover_box.set_margin_start(28)
        cover_box.set_margin_end(28)
        cover_box.set_margin_bottom(24)

        self._cover_frame = Gtk.Box()
        self._cover_frame.set_size_request(256, 256)
        self._cover_frame.set_halign(Gtk.Align.CENTER)
        self._cover_frame.set_overflow(Gtk.Overflow.HIDDEN)
        self._cover_frame.add_css_class("sonor-cover-placeholder")

        self._cover_stack = Gtk.Stack()
        self._cover_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._cover_stack.set_transition_duration(260)
        self._cover_img = Gtk.Picture()
        self._cover_img.set_content_fit(Gtk.ContentFit.COVER)
        self._cover_img.set_size_request(256, 256)
        self._cover_img.add_css_class("sonor-cover-large")
        self._cover_stack.add_named(self._cover_img, "art")

        placeholder = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        placeholder.set_valign(Gtk.Align.CENTER)
        placeholder.set_halign(Gtk.Align.CENTER)
        placeholder.set_size_request(256, 256)
        ph_icon = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        ph_icon.set_pixel_size(72)
        ph_icon.set_opacity(0.45)
        placeholder.append(ph_icon)
        self._cover_stack.add_named(placeholder, "placeholder")
        self._cover_stack.set_visible_child_name("placeholder")
        self._cover_frame.append(self._cover_stack)
        cover_box.append(self._cover_frame)

        info_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        info_box.set_halign(Gtk.Align.CENTER)
        self._now_title = Gtk.Label(label="Nothing playing")
        self._now_title.add_css_class("sonor-now-title")
        self._now_title.set_ellipsize(Pango.EllipsizeMode.END)
        self._now_title.set_max_width_chars(26)
        self._now_title.set_justify(Gtk.Justification.CENTER)
        info_box.append(self._now_title)

        self._now_artist = Gtk.Label(label="Select a track to begin")
        self._now_artist.add_css_class("sonor-now-artist")
        self._now_artist.set_ellipsize(Pango.EllipsizeMode.END)
        self._now_artist.set_max_width_chars(30)
        info_box.append(self._now_artist)

        self._now_meta = Gtk.Label(label="")
        self._now_meta.add_css_class("sonor-now-meta")
        info_box.append(self._now_meta)
        cover_box.append(info_box)

        self._focus_stack.add_named(cover_box, "cover")

        # ── Lyrics sub-view
        lyrics_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self._lyrics_scroll = self._make_smooth_scrolled()
        self._lyrics_scroll.set_vexpand(True)

        self._lyrics_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self._lyrics_box.set_margin_top(24)
        self._lyrics_box.set_margin_bottom(80)
        self._lyrics_box.set_margin_start(16)
        self._lyrics_box.set_margin_end(16)
        self._lyrics_scroll.set_child(self._lyrics_box)
        lyrics_wrap.append(self._lyrics_scroll)

        self._lyrics_empty = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._lyrics_empty.set_valign(Gtk.Align.CENTER)
        self._lyrics_empty.set_halign(Gtk.Align.CENTER)
        self._lyrics_empty.set_vexpand(True)
        le_lbl = Gtk.Label(label="No synced lyrics found")
        le_lbl.set_opacity(0.55)
        le_btn = Gtk.Button(label="Attach .lrc file…")
        le_btn.add_css_class("pill")
        le_btn.connect("clicked", lambda *_: self._pick_lrc_dialog())
        self._lyrics_empty.append(le_lbl)
        self._lyrics_empty.append(le_btn)

        self._lyrics_stack = Gtk.Stack()
        self._lyrics_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._lyrics_stack.set_transition_duration(240)
        self._lyrics_stack.set_vexpand(True)
        self._lyrics_stack.add_named(lyrics_wrap, "lines")
        self._lyrics_stack.add_named(self._lyrics_empty, "empty")
        self._lyrics_stack.set_visible_child_name("empty")
        self._focus_stack.add_named(self._lyrics_stack, "lyrics")

        self._focus_stack.set_visible_child_name(self._focus_mode)

        # Edge-to-edge Nyx-style glowing wave anchored flush at bottom of panel
        wave_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        wave_wrap.set_margin_start(0)
        wave_wrap.set_margin_end(0)
        wave_wrap.set_margin_top(0)
        wave_wrap.set_margin_bottom(0)
        self._full_wave = MusicWave(bars=32, mode="full")
        wave_wrap.append(self._full_wave)
        panel.append(wave_wrap)
        return panel

    def _build_player_bar(self) -> Gtk.Widget:
        bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        bar.add_css_class("sonor-player-bar")

        # Top slim progress row
        prog_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._elapsed_label = Gtk.Label(label="0:00")
        self._elapsed_label.add_css_class("sonor-time-label")
        self._elapsed_label.set_xalign(1.0)
        prog_row.append(self._elapsed_label)

        self._seek_adj = Gtk.Adjustment(value=0, lower=0, upper=100, step_increment=1, page_increment=5)
        self._seek_scale = Gtk.Scale(orientation=Gtk.Orientation.HORIZONTAL, adjustment=self._seek_adj)
        self._seek_scale.set_draw_value(False)
        self._seek_scale.set_hexpand(True)
        self._seek_scale.add_css_class("sonor-seek")
        self._attach_seek_handlers(self._seek_scale)
        prog_row.append(self._seek_scale)

        self._duration_label = Gtk.Label(label="0:00")
        self._duration_label.add_css_class("sonor-time-label")
        self._duration_label.set_xalign(0.0)
        prog_row.append(self._duration_label)
        bar.append(prog_row)

        # Controls row: 3-column balanced CenterBox
        controls = Gtk.CenterBox()

        # Start: mini cover + track info
        mini_btn = Gtk.Button()
        mini_btn.add_css_class("flat")
        mini_btn.set_tooltip_text("Toggle Now Playing panel")
        mini_btn.connect("clicked", lambda *_: self._panel_toggle.set_active(not self._panel_toggle.get_active()))
        mini_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        mini_box.set_size_request(220, -1)

        self._mini_cover_frame = Gtk.Box()
        self._mini_cover_frame.set_size_request(42, 42)
        self._mini_cover_frame.set_overflow(Gtk.Overflow.HIDDEN)
        self._mini_cover_frame.add_css_class("sonor-cover-mini-placeholder")
        self._mini_cover_stack = Gtk.Stack()
        self._mini_cover_stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._mini_cover_stack.set_transition_duration(220)
        self._mini_cover_img = Gtk.Picture()
        self._mini_cover_img.set_content_fit(Gtk.ContentFit.COVER)
        self._mini_cover_img.set_size_request(42, 42)
        self._mini_cover_stack.add_named(self._mini_cover_img, "art")
        mini_ph = Gtk.Image.new_from_icon_name("audio-x-generic-symbolic")
        mini_ph.set_pixel_size(18)
        mini_ph.set_opacity(0.55)
        self._mini_cover_stack.add_named(mini_ph, "placeholder")
        self._mini_cover_stack.set_visible_child_name("placeholder")
        self._mini_cover_frame.append(self._mini_cover_stack)
        mini_box.append(self._mini_cover_frame)

        mini_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        mini_text.set_valign(Gtk.Align.CENTER)
        self._mini_title = Gtk.Label(label="Not playing")
        self._mini_title.set_xalign(0.0)
        self._mini_title.set_ellipsize(Pango.EllipsizeMode.END)
        self._mini_title.set_max_width_chars(24)
        self._mini_title.add_css_class("sonor-row-title")
        self._mini_artist = Gtk.Label(label="")
        self._mini_artist.set_xalign(0.0)
        self._mini_artist.set_ellipsize(Pango.EllipsizeMode.END)
        self._mini_artist.set_max_width_chars(24)
        self._mini_artist.add_css_class("sonor-row-sub")
        mini_text.append(self._mini_title)
        mini_text.append(self._mini_artist)
        mini_box.append(mini_text)
        mini_btn.set_child(mini_box)
        controls.set_start_widget(mini_btn)

        # Center: transport controls
        center = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        center.set_valign(Gtk.Align.CENTER)

        self._shuffle_btn = Gtk.ToggleButton()
        self._shuffle_btn.set_icon_name("media-playlist-shuffle-symbolic")
        self._shuffle_btn.set_tooltip_text("Shuffle (S)")
        self._shuffle_btn.add_css_class("flat")
        self._shuffle_btn.add_css_class("sonor-ctrl-btn")
        self._shuffle_btn.set_active(self.config.shuffle)
        self._shuffle_btn.connect("toggled", self._on_shuffle_toggled)
        center.append(self._shuffle_btn)

        prev_btn = Gtk.Button()
        prev_btn.set_icon_name("media-skip-backward-symbolic")
        prev_btn.set_tooltip_text("Previous (P)")
        prev_btn.add_css_class("flat")
        prev_btn.add_css_class("sonor-ctrl-btn")
        prev_btn.connect("clicked", lambda *_: self._play_previous())
        center.append(prev_btn)

        self._play_btn = Gtk.Button()
        self._play_btn.set_icon_name("media-playback-start-symbolic")
        self._play_btn.set_tooltip_text("Play / Pause (Space)")
        self._play_btn.add_css_class("sonor-play-btn")
        self._play_btn.connect("clicked", lambda *_: self._on_play_pause_clicked())
        center.append(self._play_btn)

        next_btn = Gtk.Button()
        next_btn.set_icon_name("media-skip-forward-symbolic")
        next_btn.set_tooltip_text("Next (N)")
        next_btn.add_css_class("flat")
        next_btn.add_css_class("sonor-ctrl-btn")
        next_btn.connect("clicked", lambda *_: self._play_next())
        center.append(next_btn)

        self._repeat_btn = Gtk.Button()
        self._repeat_btn.add_css_class("flat")
        self._repeat_btn.add_css_class("sonor-ctrl-btn")
        self._repeat_btn.connect("clicked", lambda *_: self._cycle_repeat())
        self._update_repeat_icon()
        center.append(self._repeat_btn)

        controls.set_center_widget(center)

        # End: mini wave, favorite, lyrics quick-toggle, volume
        end = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        end.set_valign(Gtk.Align.CENTER)
        end.set_halign(Gtk.Align.END)
        end.set_size_request(260, -1)

        self._bar_wave = MusicWave(bars=12, mode="mini")
        self._bar_wave.set_valign(Gtk.Align.CENTER)
        self._bar_wave.set_margin_end(4)
        end.append(self._bar_wave)

        self._fav_btn = Gtk.Button()
        self._fav_btn.set_icon_name("non-starred-symbolic")
        self._fav_btn.set_tooltip_text("Favorite (F)")
        self._fav_btn.add_css_class("flat")
        self._fav_btn.add_css_class("sonor-ctrl-btn")
        self._fav_btn.connect("clicked", lambda *_: self._toggle_current_favorite())
        end.append(self._fav_btn)

        lyrics_btn = Gtk.Button()
        lyrics_btn.set_icon_name("format-justify-center-symbolic")
        lyrics_btn.set_tooltip_text("Lyrics (L)")
        lyrics_btn.add_css_class("flat")
        lyrics_btn.add_css_class("sonor-ctrl-btn")
        lyrics_btn.connect("clicked", lambda *_: self._toggle_lyrics_quick())
        end.append(lyrics_btn)

        self._mute_btn = Gtk.Button()
        self._mute_btn.add_css_class("flat")
        self._mute_btn.add_css_class("sonor-ctrl-btn")
        self._mute_btn.set_tooltip_text("Mute (M)")
        self._mute_btn.connect("clicked", lambda *_: self._toggle_mute())
        end.append(self._mute_btn)

        self._vol_scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0.0, 1.0, 0.02)
        self._vol_scale.set_draw_value(False)
        self._vol_scale.set_size_request(88, -1)
        self._vol_scale.add_css_class("sonor-seek")
        self._vol_scale.set_value(0.0 if self.config.muted else self.config.volume)
        self._vol_scale.connect("value-changed", self._on_volume_changed)
        end.append(self._vol_scale)
        self._update_volume_icon()

        controls.set_end_widget(end)
        bar.append(controls)
        return bar

    # ── Track List Item Factory ──────────────────────────────────────────────

    def _on_row_setup(self, _factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.add_css_class("sonor-track-row")

        idx_lbl = Gtk.Label()
        idx_lbl.add_css_class("sonor-row-index")
        idx_lbl.set_xalign(1.0)
        row.append(idx_lbl)

        text_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        text_box.set_hexpand(True)
        title_lbl = Gtk.Label()
        title_lbl.set_xalign(0.0)
        title_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        title_lbl.add_css_class("sonor-row-title")
        sub_lbl = Gtk.Label()
        sub_lbl.set_xalign(0.0)
        sub_lbl.set_ellipsize(Pango.EllipsizeMode.END)
        sub_lbl.add_css_class("sonor-row-sub")
        text_box.append(title_lbl)
        text_box.append(sub_lbl)
        row.append(text_box)

        fmt_lbl = Gtk.Label()
        fmt_lbl.add_css_class("sonor-format-pill")
        fmt_lbl.set_valign(Gtk.Align.CENTER)
        row.append(fmt_lbl)

        dur_lbl = Gtk.Label()
        dur_lbl.add_css_class("sonor-row-duration")
        dur_lbl.set_xalign(1.0)
        dur_lbl.set_valign(Gtk.Align.CENTER)
        row.append(dur_lbl)

        more_btn = Gtk.MenuButton()
        more_btn.set_icon_name("view-more-symbolic")
        more_btn.add_css_class("flat")
        more_btn.add_css_class("sonor-ctrl-btn")
        more_btn.set_valign(Gtk.Align.CENTER)
        more_btn.set_create_popup_func(self._create_row_popover, row)
        row.append(more_btn)

        # Store widget refs & current track slot (avoids allocating popovers during scroll!)
        row._refs = (idx_lbl, title_lbl, sub_lbl, fmt_lbl, dur_lbl, more_btn)
        row._track = None
        list_item.set_child(row)

    def _create_row_popover(self, more_btn: Gtk.MenuButton, row: Gtk.Box) -> None:
        track: Optional[Track] = getattr(row, "_track", None)
        if track is None:
            more_btn.set_popover(None)
            return
        pop = Gtk.Popover()
        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        pop_box.set_margin_top(4)
        pop_box.set_margin_bottom(4)
        pop_box.set_margin_start(4)
        pop_box.set_margin_end(4)

        def add_action_btn(label: str, cb):
            b = Gtk.Button(label=label)
            b.add_css_class("flat")
            b.set_halign(Gtk.Align.FILL)
            lbl = b.get_child()
            if isinstance(lbl, Gtk.Label):
                lbl.set_xalign(0.0)
            b.connect("clicked", lambda *_: (pop.popdown(), cb()))
            pop_box.append(b)

        add_action_btn("Play Now", lambda: self._play_track(track))
        add_action_btn("Play Next", lambda: self._enqueue_next(track))
        add_action_btn("Add to Queue", lambda: self._enqueue_end(track))
        if self._active_tab == "queue":
            add_action_btn("Remove from Queue", lambda: self._remove_from_queue(track))
        fav_label = "Remove from Favorites" if track.path in self._favorites else "Add to Favorites"
        add_action_btn(fav_label, lambda: self._toggle_favorite(track))
        add_action_btn("Show in Folder", lambda: self._reveal_in_folder(track.path))
        pop.set_child(pop_box)
        more_btn.set_popover(pop)

    def _on_row_bind(self, _factory: Gtk.SignalListItemFactory, list_item: Gtk.ListItem) -> None:
        item: TrackItem = list_item.get_item()
        track = item.track
        row: Gtk.Box = list_item.get_child()
        idx_lbl, title_lbl, sub_lbl, fmt_lbl, dur_lbl, _more_btn = row._refs
        row._track = track

        is_current = self._current_track is not None and self._current_track.path == track.path
        if is_current:
            row.add_css_class("playing")
            idx_lbl.set_text("▶" if self.player.is_playing else "‖")
        else:
            row.remove_css_class("playing")
            idx_lbl.set_text(str(item.index + 1))

        title_lbl.set_text(track.title)
        sub_parts = [track.artist]
        if track.album and track.album != "Unknown Album":
            sub_parts.append(track.album)
        sub_lbl.set_text(" · ".join(sub_parts))
        fmt_lbl.set_text(track.format or "AUDIO")
        dur_lbl.set_text(format_time(track.duration) if track.duration > 0 else "–:––")

    # ── Library & Scanning ───────────────────────────────────────────────────

    def _start_scan(self, force: bool = False) -> None:
        invalidate_lyrics_cache()
        self._scan_bar.set_visible(True)
        self._scan_bar.set_fraction(0.0)
        self._scan_bar.pulse()

        def on_progress(done: int, total: int, _name: str) -> None:
            frac = done / max(1, total)
            GLib.idle_add(self._update_scan_progress, frac, done, total)

        def on_done(tracks: List[Track]) -> None:
            GLib.idle_add(self._finish_scan, tracks)

        self.scanner.scan_async(
            folders=list(self.config.folders),
            force_rescan=force,
            on_progress=on_progress,
            on_done=on_done,
        )

    def _update_scan_progress(self, frac: float, done: int, total: int) -> bool:
        self._scan_bar.set_fraction(frac)
        self._summary_label.set_text(f"Scanning {done} / {total} tracks…")
        return False

    def _finish_scan(self, tracks: List[Track]) -> bool:
        self._scan_bar.set_visible(False)
        self._set_library(tracks)
        if self.config.last_track and self._current_track is None and self.config.last_track in self._track_by_path:
            self._restore_last_track(self._track_by_path[self.config.last_track])
        return False

    def _set_library(self, tracks: List[Track]) -> None:
        self._all_tracks = tracks
        self._track_by_path = {t.path: t for t in tracks}
        self._refresh_views()
        self._rebuild_folders_page()

    def _sort_tracks(self, tracks: List[Track]) -> List[Track]:
        key = self.config.sort_by
        if key == "artist":
            kfn = lambda t: (t.artist.lower(), t.album.lower(), t.track_number, t.title.lower())
        elif key == "album":
            kfn = lambda t: (t.album.lower(), t.track_number, t.title.lower())
        elif key == "duration":
            kfn = lambda t: t.duration
        elif key == "date_added":
            kfn = lambda t: t.date_added
        else:
            kfn = lambda t: t.title.lower()
        return sorted(tracks, key=kfn, reverse=self.config.sort_desc)

    def _matches_search(self, track: Track) -> bool:
        if self._folder_filter:
            try:
                if not track.path.startswith(os.path.realpath(self._folder_filter)):
                    return False
            except OSError:
                return False
        q = self._search_text.strip().lower()
        if not q:
            return True
        hay = f"{track.title} {track.artist} {track.album} {track.format} {track.folder}".lower()
        return all(tok in hay for tok in q.split())

    def _refresh_views(self) -> None:
        filtered = self._sort_tracks([t for t in self._all_tracks if self._matches_search(t)])
        self._visible_tracks = filtered

        self._library_store.remove_all()
        for i, t in enumerate(filtered):
            self._library_store.append(TrackItem(t, i))

        total_dur = sum(t.duration for t in filtered if t.duration > 0)
        count = len(filtered)
        unit = "track" if count == 1 else "tracks"
        if total_dur > 0:
            self._summary_label.set_text(f"{count} {unit}  ·  {format_total_duration(total_dur)}")
        else:
            self._summary_label.set_text(f"{count} {unit}")
        self._clear_filter_btn.set_visible(self._folder_filter is not None)
        self._library_stack.set_visible_child_name("list" if filtered else "empty")

        # Favorites view
        favs = [t for t in filtered if t.path in self._favorites]
        self._fav_store.remove_all()
        for i, t in enumerate(favs):
            self._fav_store.append(TrackItem(t, i))
        self._fav_stack.set_visible_child_name("list" if favs else "empty")

        # Queue view
        self._refresh_queue_view()

    def _refresh_queue_view(self) -> None:
        self._queue_store.remove_all()
        for i, t in enumerate(self._queue):
            self._queue_store.append(TrackItem(t, i))
        n = len(self._queue)
        self._queue_label.set_text(f"Up next  ·  {n} {'track' if n == 1 else 'tracks'}")
        self._queue_stack.set_visible_child_name("list" if n > 0 else "empty")

    # ── Playback Control ─────────────────────────────────────────────────────

    def _wire_player(self) -> None:
        self.player.set_volume(self.config.volume)
        self.player.set_muted(self.config.muted)
        self.player.on_eos = lambda: GLib.idle_add(self._on_track_ended)
        self.player.on_error = lambda msg: GLib.idle_add(self._show_toast, msg)
        self.player.on_duration = lambda dur: GLib.idle_add(self._on_duration_known, dur)
        self.player.on_state_changed = lambda p: GLib.idle_add(self._on_state_changed, p)
        self.player.on_spectrum = self._on_spectrum

    def _on_spectrum(self, bands: List[float], bass: float, energy: float) -> None:
        """Feed live FFT spectrum into all waves and pulse synced lyric glow."""
        if not self.player.is_playing:
            return
        self._full_wave.feed_spectrum(bands, energy)
        self._mini_wave.feed_spectrum(bands, energy)
        self._bar_wave.feed_spectrum(bands, energy)

        # Calm, smooth beat-reactive glow intensity (0.0 -> 1.0)
        target = min(1.0, bass * 0.72 + energy * 0.46)
        alpha = 0.20 if target > self._glow_level else 0.08
        self._glow_level += (target - self._glow_level) * alpha
        now = time.monotonic()
        if now - self._glow_last_update >= 0.065:
            self._glow_last_update = now
            self._apply_lyric_glow(self._glow_level)

    def _make_smooth_scrolled(self) -> Gtk.ScrolledWindow:
        """Create a ScrolledWindow with VSync inertial mouse-wheel gliding."""
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_kinetic_scrolling(True)
        sw.set_overlay_scrolling(True)

        state = {"tick": 0, "target": 0.0, "last_us": 0}
        ctrl = Gtk.EventControllerScroll.new(Gtk.EventControllerScrollFlags.VERTICAL)

        def on_tick(widget: Gtk.Widget, frame_clock) -> bool:
            vadj = sw.get_vadjustment()
            now_us = frame_clock.get_frame_time()
            dt = (1.0 / 60.0) if state["last_us"] == 0 else max(0.004, min(0.05, (now_us - state["last_us"]) / 1_000_000.0))
            state["last_us"] = now_us

            cur = vadj.get_value()
            max_v = max(0.0, vadj.get_upper() - vadj.get_page_size())
            tgt = max(0.0, min(state["target"], max_v))
            state["target"] = tgt

            diff = tgt - cur
            if abs(diff) < 0.6:
                vadj.set_value(tgt)
                state["tick"] = 0
                state["last_us"] = 0
                return False
            # Frame-rate independent butter-smooth inertial glide
            alpha = 1.0 - math.exp(-11.5 * dt)
            vadj.set_value(cur + diff * alpha)
            return True

        def on_scroll(_ctrl, _dx: float, dy: float) -> bool:
            # Leave smooth touchpad scrolling to GTK's native kinetic engine;
            # glide discrete mouse-wheel ticks via VSync inertial animation.
            if _ctrl.get_unit() != Gdk.ScrollUnit.WHEEL:
                return False
            # Cancel any auto-lyric centering animation when the user scrolls manually
            if sw is getattr(self, "_lyrics_scroll", None):
                self._cancel_lyric_scroll()
            vadj = sw.get_vadjustment()
            max_v = max(0.0, vadj.get_upper() - vadj.get_page_size())
            if max_v <= 0.0 or dy == 0.0:
                return False
            step = max(68.0, min(140.0, vadj.get_page_size() * 0.22))
            if state["tick"] == 0:
                state["target"] = vadj.get_value()
            state["target"] = max(0.0, min(max_v, state["target"] + dy * step))
            if state["tick"] == 0:
                state["last_us"] = 0
                state["tick"] = sw.add_tick_callback(on_tick)
            return True

        ctrl.connect("scroll", on_scroll)
        sw.add_controller(ctrl)
        sw.connect("unmap", lambda *_: (sw.remove_tick_callback(state["tick"]) if state["tick"] else None, state.__setitem__("tick", 0)))
        return sw

    def _apply_lyric_glow(self, level: float) -> None:
        """Shift glowing lyric & cover halo smoothly with live music intensity."""
        if self._glow_provider is None:
            return
        g = max(0.0, min(1.0, level))
        # Quantize to 0.04 steps to prevent excessive full-tree CSS recalculations
        q = int(round(g * 25))
        if q == self._glow_quant:
            return
        self._glow_quant = q
        g = q / 25.0
        # Strictly obsidian navy -> luminous sapphire -> radiant ice-navy glow
        r_core = int(50 + 78 * g)
        g_core = int(102 + 86 * g)
        b_core = 255
        r_outer = int(24 + 44 * g)
        g_outer = int(60 + 68 * g)
        b_outer = int(172 + 78 * g)

        r1 = int(8 + 12 * g)
        r2 = int(16 + 22 * g)
        r3 = int(28 + 30 * g)
        a1 = 0.55 + 0.45 * g
        a2 = 0.35 + 0.45 * g
        a3 = 0.20 + 0.38 * g
        bg_a = 0.28 + 0.36 * g
        bd_a = 0.24 + 0.42 * g
        txt_r = int(202 + 48 * g)
        txt_g = int(220 + 32 * g)
        cover_spread = int(22 + 34 * g)
        cover_a = 0.20 + 0.40 * g

        dynamic_css = f"""
.sonor-lyric-active {{
    color: rgb({txt_r}, {txt_g}, 255);
    background: linear-gradient(
        90deg,
        rgba({r_outer}, {g_outer}, {b_outer}, {bg_a:.2f}) 0%,
        rgba(10, 26, 66, {bg_a * 0.52:.2f}) 100%
    );
    border-color: rgba({r_core}, {g_core}, {b_core}, {bd_a:.2f});
    box-shadow:
        inset 0 1px 0 rgba(186, 214, 255, {0.14 + 0.22 * g:.2f}),
        0 0 {int(14 + 24 * g)}px rgba({r_outer}, {g_outer}, {b_outer}, {0.26 + 0.42 * g:.2f}),
        0 4px 16px rgba(0, 0, 0, 0.44);
    text-shadow:
        0 0 {r1}px rgba({r_core}, {g_core}, {b_core}, {a1:.2f}),
        0 0 {r2}px rgba({r_outer}, {g_outer}, {b_outer}, {a2:.2f}),
        0 0 {r3}px rgba(18, 52, 148, {a3:.2f});
}}
.sonor-mini-lyric {{
    color: rgb({txt_r}, {txt_g}, 255);
    text-shadow:
        0 0 {r1}px rgba({r_core}, {g_core}, {b_core}, {a1:.2f}),
        0 0 {r2}px rgba({r_outer}, {g_outer}, {b_outer}, {a2:.2f});
}}
.sonor-cover-placeholder {{
    box-shadow:
        inset 0 1px 0 rgba(168, 202, 255, {0.14 + 0.14 * g:.2f}),
        0 18px 46px rgba(0, 0, 0, 0.72),
        0 0 {cover_spread}px rgba({r_outer}, {g_outer}, {b_outer}, {cover_a:.2f});
}}
"""
        self._glow_provider.load_from_string(dynamic_css)

    def _restore_last_track(self, track: Track) -> None:
        self._current_track = track
        self._current_duration = track.duration
        self._update_now_playing_ui(track)
        self._load_lyrics_for(track)
        if track.duration > 0:
            self._updating_seek = True
            self._seek_adj.set_upper(max(1.0, track.duration))
            self._seek_adj.set_value(min(self.config.last_position, track.duration))
            self._elapsed_label.set_text(format_time(self.config.last_position))
            self._duration_label.set_text(format_time(track.duration))
            self._updating_seek = False

    def _play_track(self, track: Track, push_history: bool = True, start_at: float = 0.0) -> None:
        if not os.path.isfile(track.path):
            self._show_toast(f"File not found: {track.title}")
            return
        if push_history and self._current_track and self._current_track.path != track.path:
            self._history.append(self._current_track.path)
            if len(self._history) > 100:
                self._history.pop(0)

        prev_path = self._current_track.path if self._current_track else None
        self._current_track = track
        self._current_duration = track.duration
        self.config.last_track = track.path
        self.config.last_position = start_at
        self.config.play_counts[track.path] = self.config.play_counts.get(track.path, 0) + 1
        self.config.save()

        self.player.load(track.path, autoplay=True, start_at=start_at)
        self._update_now_playing_ui(track)
        self._load_lyrics_for(track)
        # Update only the previous & current track rows to preserve scroll position
        self._refresh_active_indicators(prev_path)
        if self._active_tab == "queue":
            self._refresh_queue_view()

    def _on_play_pause_clicked(self) -> None:
        if self._current_track is None:
            if self._visible_tracks:
                self._play_track(self._visible_tracks[0])
            return
        if self.player.current_path != self._current_track.path:
            self.player.load(
                self._current_track.path,
                autoplay=True,
                start_at=self.config.last_position,
            )
        else:
            self.player.toggle_play_pause()

    def _on_state_changed(self, playing: bool) -> bool:
        icon = "media-playback-pause-symbolic" if playing else "media-playback-start-symbolic"
        self._play_btn.set_icon_name(icon)
        self._mp_play_btn.set_icon_name(icon)
        use_synth = playing and (self.player.engine_name != "GStreamer")
        self._full_wave.set_playing(playing, synthetic=use_synth)
        self._mini_wave.set_playing(playing, synthetic=use_synth)
        self._bar_wave.set_playing(playing, synthetic=use_synth)
        if not playing:
            self._glow_level = 0.0
            self._apply_lyric_glow(0.0)
        self._refresh_active_indicators()
        return False

    def _refresh_active_indicators(self, old_path: Optional[str] = None) -> None:
        targets = set()
        if old_path:
            targets.add(old_path)
        if self._last_playing_path:
            targets.add(self._last_playing_path)
        if self._current_track:
            targets.add(self._current_track.path)
            self._last_playing_path = self._current_track.path
        if not targets:
            return
        for store in (self._library_store, self._fav_store, self._queue_store):
            n = store.get_n_items()
            for i in range(n):
                it = store.get_item(i)
                if it is not None and it.track.path in targets:
                    store.items_changed(i, 1, 1)

    def _on_duration_known(self, duration: float) -> bool:
        if duration <= 0:
            return False
        self._current_duration = duration
        self._updating_seek = True
        self._seek_adj.set_upper(max(1.0, duration))
        self._updating_seek = False
        self._duration_label.set_text(format_time(duration))
        self._mp_time_label.set_text(f"{format_time(self.player.get_position())} / {format_time(duration)}")
        if self._current_track and abs(self._current_track.duration - duration) > 1.0:
            self._current_track.duration = duration
            update_track_duration(self._current_track.path, duration)
        return False

    def _on_track_ended(self) -> bool:
        if not self._current_track:
            return False
        if self.config.repeat == "one":
            self.player.load(self._current_track.path, autoplay=True, start_at=0.0)
            return False
        self._play_next(from_eos=True)
        return False

    def _play_next(self, from_eos: bool = False) -> None:
        if self._queue:
            nxt = self._queue.pop(0)
            self._play_track(nxt)
            return
        pool = self._visible_tracks or self._all_tracks
        if not pool:
            return
        if self.config.shuffle and len(pool) > 1:
            choices = [t for t in pool if not self._current_track or t.path != self._current_track.path]
            self._play_track(random.choice(choices))
            return
        if self._current_track:
            paths = [t.path for t in pool]
            if self._current_track.path in paths:
                idx = paths.index(self._current_track.path)
                if idx + 1 < len(pool):
                    self._play_track(pool[idx + 1])
                    return
                if self.config.repeat == "all" or not from_eos:
                    self._play_track(pool[0])
                    return
                # End of list with repeat off
                self.player.stop()
                return
        self._play_track(pool[0])

    def _play_previous(self) -> None:
        if self.player.get_position() > 4.0:
            self.player.seek(0.0)
            return
        while self._history:
            prev_path = self._history.pop()
            if prev_path in self._track_by_path:
                self._play_track(self._track_by_path[prev_path], push_history=False)
                return
        pool = self._visible_tracks or self._all_tracks
        if pool and self._current_track:
            paths = [t.path for t in pool]
            if self._current_track.path in paths:
                idx = paths.index(self._current_track.path)
                self._play_track(pool[(idx - 1) % len(pool)], push_history=False)

    def _shuffle_play_all(self) -> None:
        pool = self._visible_tracks or self._all_tracks
        if not pool:
            return
        self.config.shuffle = True
        self._shuffle_btn.set_active(True)
        self.config.save()
        self._play_track(random.choice(pool))

    def _on_progress_tick(self) -> bool:
        if self.player.is_playing and self._current_track:
            pos = self.player.get_position()
            dur = self.player.get_duration() or self._current_duration
            if not self._seeking and dur > 0:
                self._updating_seek = True
                self._seek_adj.set_upper(max(1.0, dur))
                self._seek_adj.set_value(min(pos, dur))
                self._updating_seek = False
                self._elapsed_label.set_text(format_time(pos))
                self._duration_label.set_text(format_time(dur))
                self._mp_time_label.set_text(f"{format_time(pos)} / {format_time(dur)}")
            self.config.last_position = pos
            self._highlight_active_lyric(pos)
            self._save_tick += 1
            if self._save_tick >= 40:
                self._save_tick = 0
                self.config.save()
        return True

    def _seek_x_to_seconds(self, scale: Gtk.Scale, x: float) -> float:
        dur = self._current_duration or self._seek_adj.get_upper()
        if dur <= 0:
            return 0.0
        rng = scale.get_range_rect()
        width = rng.width if rng.width > 0 else scale.get_width()
        start_x = rng.x if rng.width > 0 else 0
        if width <= 0:
            return scale.get_value()
        ratio = max(0.0, min(1.0, (x - start_x) / float(width)))
        return ratio * dur

    def _apply_seek_ui(self, target: float) -> None:
        dur = max(self._current_duration, self._seek_adj.get_upper(), 0.0)
        clamped = max(0.0, min(target, dur)) if dur > 0 else max(0.0, target)
        self._updating_seek = True
        self._seek_adj.set_value(clamped)
        self._updating_seek = False
        self._elapsed_label.set_text(format_time(clamped))
        if hasattr(self, "_mp_time_label"):
            self._mp_time_label.set_text(f"{format_time(clamped)} / {format_time(dur)}")

    def _attach_seek_handlers(self, scale: Gtk.Scale) -> None:
        """Deterministic click-to-jump and smooth drag seeking for a Gtk.Scale."""
        scale.connect("change-value", self._on_seek_change_value)

        drag = Gtk.GestureDrag.new()
        drag.set_button(1)
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        drag_state = {"start_x": 0.0, "active": False}

        def on_begin(g: Gtk.GestureDrag, start_x: float, _start_y: float) -> None:
            if not self._current_track:
                return
            g.set_state(Gtk.EventSequenceState.CLAIMED)
            drag_state["start_x"] = start_x
            drag_state["active"] = True
            self._seeking = True
            target = self._seek_x_to_seconds(scale, start_x)
            self._apply_seek_ui(target)
            self.player.seek(target)

        def on_update(_g: Gtk.GestureDrag, offset_x: float, _offset_y: float) -> None:
            if not drag_state["active"] or not self._current_track:
                return
            target = self._seek_x_to_seconds(scale, drag_state["start_x"] + offset_x)
            self._apply_seek_ui(target)

        def on_end(_g: Gtk.GestureDrag, offset_x: float, _offset_y: float) -> None:
            if not drag_state["active"]:
                return
            drag_state["active"] = False
            self._seeking = False
            if self._current_track:
                target = self._seek_x_to_seconds(scale, drag_state["start_x"] + offset_x)
                self._apply_seek_ui(target)
                if abs(offset_x) >= 2.0:
                    self.player.seek(target)
                self.config.last_position = target
                self._highlight_active_lyric(target)

        def on_cancel(*_args) -> None:
            drag_state["active"] = False
            self._seeking = False

        drag.connect("drag-begin", on_begin)
        drag.connect("drag-update", on_update)
        drag.connect("drag-end", on_end)
        drag.connect("cancel", on_cancel)
        scale.add_controller(drag)

    def _on_seek_change_value(self, _scale: Gtk.Scale, _scroll, value: float) -> bool:
        """Handle keyboard arrows and scroll wheel seeking on the slider."""
        if not self._current_track:
            return False
        dur = self._current_duration or self._seek_adj.get_upper()
        target = max(0.0, min(value, dur)) if dur > 0 else max(0.0, value)
        self._apply_seek_ui(target)
        self.player.seek(target)
        self.config.last_position = target
        self._highlight_active_lyric(target)
        return True

    def _on_volume_changed(self, scale: Gtk.Scale) -> None:
        if self._updating_volume:
            return
        vol = scale.get_value()
        self.config.volume = vol
        if vol > 0.0 and self.config.muted:
            self.config.muted = False
            self.player.set_muted(False)
        self.player.set_volume(vol)
        self._update_volume_icon()
        if self._vol_save_id:
            GLib.source_remove(self._vol_save_id)
        self._vol_save_id = GLib.timeout_add(400, self._flush_volume_save)

    def _flush_volume_save(self) -> bool:
        self._vol_save_id = 0
        self.config.save()
        return False

    def _toggle_mute(self) -> None:
        self.config.muted = not self.config.muted
        self.player.set_muted(self.config.muted)
        self._updating_volume = True
        self._vol_scale.set_value(0.0 if self.config.muted else self.config.volume)
        self._updating_volume = False
        self._update_volume_icon()
        self.config.save()

    def _update_volume_icon(self) -> None:
        if self.config.muted or self.config.volume <= 0.001:
            icon = "audio-volume-muted-symbolic"
        elif self.config.volume < 0.35:
            icon = "audio-volume-low-symbolic"
        elif self.config.volume < 0.7:
            icon = "audio-volume-medium-symbolic"
        else:
            icon = "audio-volume-high-symbolic"
        self._mute_btn.set_icon_name(icon)
        if hasattr(self, "_mp_mute_btn"):
            self._mp_mute_btn.set_icon_name(icon)

    def _on_shuffle_toggled(self, btn: Gtk.ToggleButton) -> None:
        self.config.shuffle = btn.get_active()
        self.config.save()

    def _cycle_repeat(self) -> None:
        order = ["off", "all", "one"]
        idx = (order.index(self.config.repeat) + 1) % len(order)
        self.config.repeat = order[idx]
        self._update_repeat_icon()
        self.config.save()

    def _update_repeat_icon(self) -> None:
        if self.config.repeat == "one":
            self._repeat_btn.set_icon_name("media-playlist-repeat-song-symbolic")
            self._repeat_btn.set_tooltip_text("Repeat One (R)")
            self._repeat_btn.add_css_class("accent")
        elif self.config.repeat == "all":
            self._repeat_btn.set_icon_name("media-playlist-repeat-symbolic")
            self._repeat_btn.set_tooltip_text("Repeat All (R)")
            self._repeat_btn.add_css_class("accent")
        else:
            self._repeat_btn.set_icon_name("media-playlist-repeat-symbolic")
            self._repeat_btn.set_tooltip_text("Repeat Off (R)")
            self._repeat_btn.remove_css_class("accent")

    # ── Now Playing & Synced Lyrics ──────────────────────────────────────────

    def _update_now_playing_ui(self, track: Track) -> None:
        self._now_title.set_text(track.title)
        artist_line = track.artist
        if track.album and track.album != "Unknown Album":
            artist_line = f"{track.artist}  ·  {track.album}"
        self._now_artist.set_text(artist_line)

        meta_parts = []
        if track.format:
            meta_parts.append(track.format)
        if track.bitrate:
            meta_parts.append(f"{track.bitrate} kbps")
        if track.sample_rate:
            meta_parts.append(f"{track.sample_rate / 1000:.1f} kHz".replace(".0 ", " "))
        if track.year:
            meta_parts.append(track.year)
        self._now_meta.set_text("  ·  ".join(meta_parts))

        self._mini_title.set_text(track.title)
        self._mini_artist.set_text(track.artist)
        self._mp_title.set_text(track.title)
        self._mp_artist.set_text(artist_line)
        self._mp_lyric.set_text("")
        self._mp_lyric.set_visible(False)
        self._mp_time_label.set_text(f"0:00 / {format_time(track.duration)}")

        tex = self._get_texture(track.cover_path)
        if tex is not None:
            self._cover_img.set_paintable(tex)
            self._cover_stack.set_visible_child_name("art")
            self._mini_cover_img.set_paintable(tex)
            self._mini_cover_stack.set_visible_child_name("art")
            self._mp_cover_img.set_paintable(tex)
            self._mp_cover_stack.set_visible_child_name("art")
        else:
            self._cover_stack.set_visible_child_name("placeholder")
            self._mini_cover_stack.set_visible_child_name("placeholder")
            self._mp_cover_stack.set_visible_child_name("placeholder")

        self._update_favorite_button()

    def _load_lyrics_for(self, track: Track) -> None:
        self._lyrics = find_lyrics(track.path, track.title, track.artist, self.config.folders)
        self._render_lyrics()

    def _render_lyrics(self) -> None:
        while (child := self._lyrics_box.get_first_child()) is not None:
            self._lyrics_box.remove(child)
        self._lyric_buttons = []
        self._active_lyric_idx = -1

        if not self._lyrics or not self._lyrics.lines:
            self._lyrics_stack.set_visible_child_name("empty")
            return

        for line in self._lyrics.lines:
            if self._lyrics.synced:
                btn = Gtk.Button(label=line.text)
                btn.add_css_class("sonor-lyric-line")
                btn.set_halign(Gtk.Align.START)
                lbl = btn.get_child()
                if isinstance(lbl, Gtk.Label):
                    lbl.set_wrap(True)
                    lbl.set_xalign(0.0)
                    lbl.set_max_width_chars(30)
                ts = line.time
                btn.connect("clicked", lambda _b, t=ts: self._seek_from_lyric(t))
                self._lyrics_box.append(btn)
                self._lyric_buttons.append(btn)
            else:
                lbl = Gtk.Label(label=line.text)
                lbl.set_wrap(True)
                lbl.set_xalign(0.0)
                lbl.set_max_width_chars(32)
                lbl.add_css_class("sonor-lyric-plain")
                self._lyrics_box.append(lbl)

        self._lyrics_stack.set_visible_child_name("lines")

    def _seek_from_lyric(self, seconds: float) -> None:
        if self._current_track:
            self.player.seek(seconds)
            if not self.player.is_playing:
                self.player.play()

    def _highlight_active_lyric(self, position: float) -> None:
        if not self._lyrics or not self._lyrics.synced or not self._lyric_buttons:
            return
        idx = self._lyrics.active_index(position)
        if idx == self._active_lyric_idx:
            return
        if 0 <= self._active_lyric_idx < len(self._lyric_buttons):
            self._lyric_buttons[self._active_lyric_idx].remove_css_class("sonor-lyric-active")
        self._active_lyric_idx = idx
        if 0 <= idx < len(self._lyric_buttons):
            btn = self._lyric_buttons[idx]
            btn.add_css_class("sonor-lyric-active")
            lyric_txt = self._lyrics.lines[idx].text
            if lyric_txt and lyric_txt != "·":
                self._mp_lyric.set_text(lyric_txt)
                self._mp_lyric.set_visible(True)
            else:
                self._mp_lyric.set_visible(False)
            # Butter-smooth ease-out scroll to center the glowing active lyric
            vadj = self._lyrics_scroll.get_vadjustment()
            ok, rect = btn.compute_bounds(self._lyrics_box)
            page = vadj.get_page_size()
            if ok and page > 0:
                y = rect.get_y()
                max_val = max(0.0, vadj.get_upper() - page)
                target = max(0.0, min(y - page * 0.36, max_val))
                self._smooth_scroll_to(vadj, target)

    def _cancel_lyric_scroll(self) -> None:
        if self._scroll_anim_id:
            self._lyrics_scroll.remove_tick_callback(self._scroll_anim_id)
            self._scroll_anim_id = 0

    def _smooth_scroll_to(self, vadj: Gtk.Adjustment, target: float, duration_s: float = 0.44) -> None:
        self._cancel_lyric_scroll()
        start_val = vadj.get_value()
        if abs(target - start_val) < 1.5 or not self._lyrics_scroll.get_mapped():
            vadj.set_value(target)
            return
        self._scroll_anim_start = 0.0
        self._scroll_anim_from = start_val
        self._scroll_anim_to = target

        def on_tick(_widget: Gtk.Widget, frame_clock) -> bool:
            now_us = frame_clock.get_frame_time()
            if self._scroll_anim_start == 0.0:
                self._scroll_anim_start = now_us
            elapsed = (now_us - self._scroll_anim_start) / 1_000_000.0
            t = min(1.0, elapsed / duration_s)
            # Quartic ease-out for luxuriously smooth deceleration
            eased = 1.0 - (1.0 - t) ** 4
            val = self._scroll_anim_from + (self._scroll_anim_to - self._scroll_anim_from) * eased
            vadj.set_value(val)
            if t >= 1.0:
                self._scroll_anim_id = 0
                return False
            return True

        self._scroll_anim_id = self._lyrics_scroll.add_tick_callback(on_tick)

    # ── Favorites & Queue ────────────────────────────────────────────────────

    def _toggle_favorite(self, track: Track) -> None:
        if track.path in self._favorites:
            self._favorites.discard(track.path)
        else:
            self._favorites.add(track.path)
        self.config.favorites = sorted(self._favorites)
        self.config.save()
        self._update_favorite_button()
        self._refresh_views()

    def _toggle_current_favorite(self) -> None:
        if self._current_track:
            self._toggle_favorite(self._current_track)

    def _update_favorite_button(self) -> None:
        is_fav = self._current_track is not None and self._current_track.path in self._favorites
        icon = "starred-symbolic" if is_fav else "non-starred-symbolic"
        self._fav_btn.set_icon_name(icon)
        if hasattr(self, "_mp_fav_btn"):
            self._mp_fav_btn.set_icon_name(icon)
        if is_fav:
            self._fav_btn.add_css_class("sonor-fav-active")
            if hasattr(self, "_mp_fav_btn"):
                self._mp_fav_btn.add_css_class("sonor-fav-active")
        else:
            self._fav_btn.remove_css_class("sonor-fav-active")
            if hasattr(self, "_mp_fav_btn"):
                self._mp_fav_btn.remove_css_class("sonor-fav-active")

    def _enqueue_next(self, track: Track) -> None:
        self._queue.insert(0, track)
        self._refresh_queue_view()
        self._show_toast(f"Playing next: {track.title}")

    def _enqueue_end(self, track: Track) -> None:
        self._queue.append(track)
        self._refresh_queue_view()
        self._show_toast(f"Added to queue: {track.title}")

    def _remove_from_queue(self, track: Track) -> None:
        for i, t in enumerate(self._queue):
            if t.path == track.path:
                self._queue.pop(i)
                break
        self._refresh_queue_view()

    def _clear_queue(self) -> None:
        self._queue.clear()
        self._refresh_queue_view()

    # ── Events & Navigation ──────────────────────────────────────────────────

    def _on_nav_toggled(self, btn: Gtk.ToggleButton, key: str) -> None:
        if not btn.get_active():
            return
        self._active_tab = key
        self._main_stack.set_visible_child_name(key)

    def _on_panel_toggled(self, btn: Gtk.ToggleButton) -> None:
        self._focus_revealer.set_reveal_child(btn.get_active())

    def _on_focus_mode_changed(self, btn: Gtk.ToggleButton, mode: str) -> None:
        if not btn.get_active():
            return
        self._focus_mode = mode
        self._focus_stack.set_visible_child_name(mode)
        self.config.show_lyrics = mode == "lyrics"
        self.config.save()

    def _toggle_lyrics_quick(self) -> None:
        if not self._panel_toggle.get_active():
            self._panel_toggle.set_active(True)
            self._btn_focus_lyrics.set_active(True)
        elif self._focus_mode == "lyrics":
            self._btn_focus_cover.set_active(True)
        else:
            self._btn_focus_lyrics.set_active(True)

    def _on_search_changed(self, entry: Gtk.SearchEntry) -> None:
        self._search_text = entry.get_text()
        self._refresh_views()

    def _on_list_activate(self, _lv: Gtk.ListView, pos: int, store: Gio.ListStore) -> None:
        item: Optional[TrackItem] = store.get_item(pos)
        if item is None:
            return
        if store is self._queue_store:
            track = self._queue.pop(pos)
            self._play_track(track)
        else:
            self._play_track(item.track)

    def _on_filter_folder(self, _row, folder: str) -> None:
        self._folder_filter = folder
        self._nav_buttons["library"].set_active(True)
        self._refresh_views()

    def _clear_folder_filter(self) -> None:
        self._folder_filter = None
        self._refresh_views()

    def _on_remove_folder(self, _btn, folder: str) -> None:
        if folder in self.config.folders:
            self.config.folders.remove(folder)
            self.config.save()
            prune_tracks_outside_folders(self.config.folders)
            if self._folder_filter == folder:
                self._folder_filter = None
            self._set_library(load_cached_tracks())
            self._show_toast(f"Removed {Path(folder).name or folder}")

    def _on_quick_add_folder(self, _btn, folder: str) -> None:
        if folder not in self.config.folders:
            self.config.folders.append(folder)
            self.config.save()
            self._rebuild_folders_page()
            self._show_toast(f"Scanning {Path(folder).name or folder}…")
            self._start_scan(force=False)

    def _on_sort_action(self, _act, param: GLib.Variant) -> None:
        key = param.get_string()
        if self.config.sort_by == key:
            self.config.sort_desc = not self.config.sort_desc
        else:
            self.config.sort_by = key
            self.config.sort_desc = key == "date_added"
        self.config.save()
        self._refresh_views()

    def _on_theme_action(self, _act, param: GLib.Variant) -> None:
        self.config.theme = param.get_string()
        self.config.save()
        self._apply_theme()

    # ── File Dialogs & Drag-and-Drop ─────────────────────────────────────────

    def _pick_folder_dialog(self) -> None:
        dlg = Gtk.FileDialog()
        dlg.set_title("Add Music Folder")

        def on_done(d: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                folder = d.select_folder_finish(res)
            except GLib.Error:
                return
            path = folder.get_path()
            if path and path not in self.config.folders:
                self.config.folders.append(path)
                self.config.save()
                self._rebuild_folders_page()
                self._show_toast(f"Added {Path(path).name or path}")
                self._start_scan(force=False)

        dlg.select_folder(self, None, on_done)

    def _pick_files_dialog(self) -> None:
        dlg = Gtk.FileDialog()
        dlg.set_title("Open Audio Files")
        ff = Gtk.FileFilter()
        ff.set_name("Audio Files")
        for ext in sorted(AUDIO_EXTENSIONS):
            ff.add_pattern(f"*{ext}")
            ff.add_pattern(f"*{ext.upper()}")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(ff)
        dlg.set_filters(filters)

        def on_done(d: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                files = d.open_multiple_finish(res)
            except GLib.Error:
                return
            added: List[Track] = []
            for i in range(files.get_n_items()):
                gfile = files.get_item(i)
                p = gfile.get_path()
                if p:
                    t = upsert_single_track(p)
                    if t:
                        added.append(t)
            if added:
                existing_map = {t.path: t for t in self._all_tracks}
                for t in added:
                    existing_map[t.path] = t
                self._set_library(list(existing_map.values()))
                self._play_track(added[0])

        dlg.open_multiple(self, None, on_done)

    def _pick_lrc_dialog(self) -> None:
        if not self._current_track:
            return
        dlg = Gtk.FileDialog()
        dlg.set_title("Attach Lyrics (.lrc)")
        ff = Gtk.FileFilter()
        ff.set_name("Lyrics Files (*.lrc, *.txt)")
        ff.add_pattern("*.lrc")
        ff.add_pattern("*.txt")
        filters = Gio.ListStore.new(Gtk.FileFilter)
        filters.append(ff)
        dlg.set_filters(filters)

        def on_done(d: Gtk.FileDialog, res: Gio.AsyncResult) -> None:
            try:
                f = d.open_finish(res)
            except GLib.Error:
                return
            p = f.get_path()
            if p and os.path.isfile(p):
                try:
                    self._lyrics = parse_lrc(Path(p).read_text(encoding="utf-8", errors="replace"), p)
                    self._render_lyrics()
                except OSError as exc:
                    self._show_toast(str(exc))

        dlg.open(self, None, on_done)

    def _wire_drag_drop(self) -> None:
        drop = Gtk.DropTarget.new(Gio.File, Gdk.DragAction.COPY)
        drop.connect("drop", self._on_file_dropped)
        self.add_controller(drop)

    def _on_file_dropped(self, _target: Gtk.DropTarget, value, _x: float, _y: float) -> bool:
        if not isinstance(value, Gio.File):
            return False
        path = value.get_path()
        if not path:
            return False
        if os.path.isdir(path):
            if path not in self.config.folders:
                self.config.folders.append(path)
                self.config.save()
                self._rebuild_folders_page()
            self._show_toast(f"Scanning {Path(path).name or path}…")
            self._start_scan(force=False)
            return True
        ext = Path(path).suffix.lower()
        if ext in AUDIO_EXTENSIONS:
            t = upsert_single_track(path)
            if t:
                m = {tr.path: tr for tr in self._all_tracks}
                m[t.path] = t
                self._set_library(list(m.values()))
                self._play_track(t)
                return True
        elif ext in (".lrc", ".txt") and self._current_track:
            self._lyrics = parse_lrc(Path(path).read_text(encoding="utf-8", errors="replace"), path)
            self._render_lyrics()
            return True
        return False

    def _reveal_in_folder(self, file_path: str) -> None:
        parent = os.path.dirname(file_path)
        if os.path.isdir(parent):
            try:
                subprocess.Popen(["xdg-open", parent], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                pass

    # ── Keyboard Shortcuts & Dialogs ─────────────────────────────────────────

    def _wire_shortcuts(self) -> None:
        ctrl = Gtk.EventControllerKey()
        ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(ctrl)

    def _on_key_pressed(self, _ctrl, keyval: int, _keycode: int, state: Gdk.ModifierType) -> bool:
        is_ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK)
        is_shift = bool(state & Gdk.ModifierType.SHIFT_MASK)

        if is_ctrl:
            if keyval in (Gdk.KEY_f, Gdk.KEY_F):
                self._search_toggle.set_active(True)
                self._search_entry.grab_focus()
                return True
            if keyval in (Gdk.KEY_o, Gdk.KEY_O):
                if is_shift:
                    self._pick_folder_dialog()
                else:
                    self._pick_files_dialog()
                return True
            if keyval in (Gdk.KEY_r, Gdk.KEY_R):
                self._start_scan(force=True)
                return True
            if keyval in (Gdk.KEY_m, Gdk.KEY_M):
                self.toggle_miniplayer()
                return True
            if keyval in (Gdk.KEY_q, Gdk.KEY_Q):
                self.close()
                return True
            if keyval == Gdk.KEY_Left:
                self.player.seek(max(0.0, self.player.get_position() - 5.0))
                return True
            if keyval == Gdk.KEY_Right:
                self.player.seek(self.player.get_position() + 5.0)
                return True
            return False

        # Skip single-key shortcuts when typing in search
        focused = self.get_focus()
        if isinstance(focused, Gtk.Editable):
            if keyval == Gdk.KEY_Escape:
                self._search_toggle.set_active(False)
                return True
            return False

        if keyval == Gdk.KEY_Escape and self._is_miniplayer:
            self.set_miniplayer(False)
            return True
        if keyval == Gdk.KEY_space:
            self._on_play_pause_clicked()
            return True
        if keyval in (Gdk.KEY_n, Gdk.KEY_N):
            self._play_next()
            return True
        if keyval in (Gdk.KEY_p, Gdk.KEY_P):
            self._play_previous()
            return True
        if keyval in (Gdk.KEY_s, Gdk.KEY_S):
            self._shuffle_btn.set_active(not self._shuffle_btn.get_active())
            return True
        if keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self._cycle_repeat()
            return True
        if keyval in (Gdk.KEY_m, Gdk.KEY_M):
            self._toggle_mute()
            return True
        if keyval in (Gdk.KEY_l, Gdk.KEY_L):
            self._toggle_lyrics_quick()
            return True
        if keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self._toggle_current_favorite()
            return True
        return False

    def _show_shortcuts_dialog(self) -> None:
        dlg = Adw.Dialog()
        dlg.set_title("Keyboard Shortcuts")
        dlg.set_content_width(420)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        tv = Adw.ToolbarView()
        tv.add_top_bar(Adw.HeaderBar())
        tv.set_content(box)

        grp = Adw.PreferencesGroup()
        grp.set_margin_top(16)
        grp.set_margin_bottom(20)
        grp.set_margin_start(16)
        grp.set_margin_end(16)
        shortcuts = [
            ("Play / Pause", "Space"),
            ("Next / Previous Track", "N  /  P"),
            ("Seek Back / Forward 5s", "Ctrl + Left / Right"),
            ("Shuffle", "S"),
            ("Cycle Repeat", "R"),
            ("Mute / Unmute", "M"),
            ("Toggle Favorite", "F"),
            ("Toggle Lyrics", "L"),
            ("Toggle Miniplayer", "Ctrl + M"),
            ("Search Library", "Ctrl + F"),
            ("Open Audio Files", "Ctrl + O"),
            ("Add Music Folder", "Ctrl + Shift + O"),
            ("Rescan Library", "Ctrl + R"),
        ]
        for label, keys in shortcuts:
            row = Adw.ActionRow()
            row.set_title(label)
            k = Gtk.Label(label=keys)
            k.set_opacity(0.6)
            row.add_suffix(k)
            grp.add(row)
        box.append(grp)
        dlg.set_child(tv)
        dlg.present(self)

    def _show_about_dialog(self) -> None:
        about = Adw.AboutDialog()
        about.set_application_name(__app_name__)
        about.set_version(__version__)
        about.set_comments("A calm, minimalist music player for all your local audio files with synced .lrc lyrics.")
        about.set_application_icon("audio-x-generic")
        about.present(self)

    def _show_toast(self, message: str) -> bool:
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self._toast_overlay.add_toast(toast)
        return False

    def _on_close_request(self, *_args) -> bool:
        self.scanner.cancel()
        self._cancel_lyric_scroll()
        if self._vol_save_id:
            GLib.source_remove(self._vol_save_id)
            self._vol_save_id = 0
        if self._is_miniplayer or self._auto_mini:
            nw, nh = self._normal_size
            self.config.window_width = max(720, nw)
            self.config.window_height = max(500, nh)
            self.config.window_maximized = self._normal_maximized
        else:
            w, h = self.get_width(), self.get_height()
            if w > 520 and h > 260:
                self.config.window_width = max(720, w)
                self.config.window_height = max(500, h)
            self.config.window_maximized = self.is_maximized()
        self.config.save()
        if self._progress_timer:
            GLib.source_remove(self._progress_timer)
            self._progress_timer = 0
        self.player.shutdown()
        return False
