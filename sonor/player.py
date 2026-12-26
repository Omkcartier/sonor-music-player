"""Dual-engine audio playback backend: GStreamer primary + libVLC fallback.

Using GStreamer playbin3 gives native PipeWire/PulseAudio output with accurate
seeking and minimal overhead. If a file uses a codec without a GStreamer plugin
(for example AAC/M4A/WMA/ALAC on minimal installs), playback transparently
falls back to libVLC (if available) so every internal audio format plays.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import re
import time
from pathlib import Path
from typing import Callable, List, Optional

import gi

gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst

Gst.init(None)

# Audio-only flag on playbin/playbin3 (disables video window for .webm/.mp4/.3gp)
_GST_PLAY_FLAG_AUDIO = 0x00000002
_GST_PLAY_FLAG_SOFT_VOLUME = 0x00000010
_SPEC_MAG_RE = re.compile(r"magnitude=\(float\)\{([^}]+)\}")


class _LibVLCBackend:
    """Minimal headless audio-only ctypes wrapper around libvlc.so.5."""

    def __init__(self) -> None:
        self.available = False
        self._lib = None
        self._instance = None
        self._player = None
        self._media = None
        self._volume = 0.8
        self._muted = False
        self._ended_notified = False

        lib_path = ctypes.util.find_library("vlc")
        if not lib_path:
            return
        try:
            lib = ctypes.CDLL(lib_path)
            lib.libvlc_new.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
            lib.libvlc_new.restype = ctypes.c_void_p

            lib.libvlc_media_new_path.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            lib.libvlc_media_new_path.restype = ctypes.c_void_p
            lib.libvlc_media_release.argtypes = [ctypes.c_void_p]

            lib.libvlc_media_player_new.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_new.restype = ctypes.c_void_p
            lib.libvlc_media_player_set_media.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            lib.libvlc_media_player_play.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_play.restype = ctypes.c_int
            lib.libvlc_media_player_pause.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_stop.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_is_playing.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_is_playing.restype = ctypes.c_int
            lib.libvlc_media_player_get_state.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_get_state.restype = ctypes.c_int
            lib.libvlc_media_player_get_time.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_get_time.restype = ctypes.c_int64
            lib.libvlc_media_player_set_time.argtypes = [ctypes.c_void_p, ctypes.c_int64]
            lib.libvlc_media_player_get_length.argtypes = [ctypes.c_void_p]
            lib.libvlc_media_player_get_length.restype = ctypes.c_int64
            lib.libvlc_audio_set_volume.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.libvlc_audio_set_volume.restype = ctypes.c_int
            lib.libvlc_audio_set_mute.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.libvlc_media_player_release.argtypes = [ctypes.c_void_p]
            lib.libvlc_release.argtypes = [ctypes.c_void_p]

            args = (ctypes.c_char_p * 3)(b"--no-video", b"--quiet", b"--no-video-title-show")
            inst = lib.libvlc_new(3, args)
            if not inst:
                return
            player = lib.libvlc_media_player_new(inst)
            if not player:
                lib.libvlc_release(inst)
                return

            self._lib = lib
            self._instance = inst
            self._player = player
            self.available = True
        except Exception:
            self.available = False

    def load(self, file_path: str) -> bool:
        if not self.available:
            return False
        self.stop()
        if self._media:
            self._lib.libvlc_media_release(self._media)
            self._media = None
        media = self._lib.libvlc_media_new_path(self._instance, file_path.encode("utf-8"))
        if not media:
            return False
        self._media = media
        self._lib.libvlc_media_player_set_media(self._player, media)
        self._ended_notified = False
        self.set_volume(self._volume)
        self.set_muted(self._muted)
        return True

    def play(self) -> None:
        if self.available:
            self._lib.libvlc_media_player_play(self._player)
            self.set_volume(self._volume)
            self.set_muted(self._muted)

    def pause(self) -> None:
        if self.available and self._lib.libvlc_media_player_is_playing(self._player):
            self._lib.libvlc_media_player_pause(self._player)

    def stop(self) -> None:
        if self.available:
            self._lib.libvlc_media_player_stop(self._player)

    def seek(self, seconds: float) -> None:
        if self.available:
            self._lib.libvlc_media_player_set_time(self._player, max(0, int(seconds * 1000)))

    def get_position(self) -> float:
        if not self.available:
            return 0.0
        ms = self._lib.libvlc_media_player_get_time(self._player)
        return max(0.0, ms / 1000.0) if ms >= 0 else 0.0

    def get_duration(self) -> float:
        if not self.available:
            return 0.0
        ms = self._lib.libvlc_media_player_get_length(self._player)
        return max(0.0, ms / 1000.0) if ms > 0 else 0.0

    def set_volume(self, vol: float) -> None:
        self._volume = max(0.0, min(1.0, vol))
        if self.available:
            self._lib.libvlc_audio_set_volume(self._player, int(self._volume * 100))

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        if self.available:
            self._lib.libvlc_audio_set_mute(self._player, 1 if muted else 0)

    def poll_state(self) -> str:
        """Return one of 'playing', 'paused', 'ended', 'error', 'idle'."""
        if not self.available:
            return "idle"
        st = self._lib.libvlc_media_player_get_state(self._player)
        # libvlc_state_t: 0 NothingSpecial, 1 Opening, 2 Buffering, 3 Playing, 4 Paused, 5 Stopped, 6 Ended, 7 Error
        if st in (1, 2, 3):
            return "playing"
        if st == 4:
            return "paused"
        if st == 6:
            return "ended"
        if st == 7:
            return "error"
        return "idle"

    def shutdown(self) -> None:
        if self.available:
            self.stop()
            if self._media:
                self._lib.libvlc_media_release(self._media)
                self._media = None
            if self._player:
                self._lib.libvlc_media_player_release(self._player)
                self._player = None
            if self._instance:
                self._lib.libvlc_release(self._instance)
                self._instance = None
            self.available = False


class AudioPlayer:
    """Unified playback engine wrapping GStreamer playbin3 with libVLC fallback."""

    def __init__(self) -> None:
        self.on_eos: Optional[Callable[[], None]] = None
        self.on_error: Optional[Callable[[str], None]] = None
        self.on_duration: Optional[Callable[[float], None]] = None
        self.on_state_changed: Optional[Callable[[bool], None]] = None
        self.on_spectrum: Optional[Callable[[List[float], float, float], None]] = None

        self._current_path: Optional[str] = None
        self._current_uri: Optional[str] = None
        self._load_gen: int = 0
        self._seek_guard_until: float = 0.0
        self._seek_guard_pos: float = 0.0
        self._using_vlc: bool = False
        self._is_playing: bool = False
        self._volume: float = 0.8
        self._muted: bool = False
        self._pending_seek: Optional[float] = None
        self._vlc: Optional[_LibVLCBackend] = None
        self._vlc_eos_fired: bool = False
        self._vlc_err_fired: bool = False
        self._last_duration: float = 0.0

        # Build GStreamer playbin3 (fallback to playbin if unavailable)
        self._gst = Gst.ElementFactory.make("playbin3", "sonor-player") or Gst.ElementFactory.make("playbin", "sonor-player")
        if self._gst is not None:
            self._gst.set_property("flags", _GST_PLAY_FLAG_AUDIO | _GST_PLAY_FLAG_SOFT_VOLUME)
            # Attach real-time FFT spectrum analyzer for audio-reactive wave & lyric glow
            try:
                spec_bin = Gst.parse_bin_from_description(
                    "audioconvert ! spectrum name=sonor-spec bands=32 threshold=-72 "
                    "interval=35000000 post-messages=true message-magnitude=true",
                    True,
                )
                if spec_bin is not None:
                    self._gst.set_property("audio-filter", spec_bin)
            except Exception:
                pass
            bus = self._gst.get_bus()
            bus.add_signal_watch()
            bus.connect("message", self._on_gst_message)
            self._apply_gst_volume()

        # Poll libVLC state lightly only when active
        self._vlc_timer_id = GLib.timeout_add(250, self._poll_vlc)

    def _ensure_vlc(self) -> _LibVLCBackend:
        if self._vlc is None:
            self._vlc = _LibVLCBackend()
        return self._vlc

    def _apply_gst_volume(self) -> None:
        if self._gst is None:
            return
        # Gentle perceptual volume curve
        effective = 0.0 if self._muted else (self._volume ** 1.5)
        self._gst.set_property("volume", effective)
        self._gst.set_property("mute", self._muted)

    def _set_playing(self, playing: bool) -> None:
        if self._is_playing != playing:
            self._is_playing = playing
            if self.on_state_changed:
                self.on_state_changed(playing)

    @property
    def engine_name(self) -> str:
        return "VLC" if self._using_vlc else "GStreamer"

    @property
    def is_playing(self) -> bool:
        return self._is_playing

    @property
    def current_path(self) -> Optional[str]:
        return self._current_path

    def load(self, file_path: str, autoplay: bool = True, start_at: float = 0.0) -> None:
        if not file_path or not os.path.isfile(file_path):
            if self.on_error:
                self.on_error(f"File not found: {file_path}")
            return

        self._load_gen += 1
        self._current_path = file_path
        self._current_uri = Path(file_path).resolve().as_uri()
        self._last_duration = 0.0
        self._pending_seek = start_at if start_at > 0.5 else None
        self._seek_guard_until = 0.0
        self._vlc_eos_fired = False
        self._vlc_err_fired = False

        # Always stop both engines cleanly first
        if self._gst is not None:
            self._gst.set_state(Gst.State.NULL)
        if self._vlc is not None and self._vlc.available:
            self._vlc.stop()

        # Prefer GStreamer first; fall back to libVLC on codec error
        if self._gst is not None:
            self._using_vlc = False
            self._gst.set_property("uri", self._current_uri)
            self._apply_gst_volume()
            target = Gst.State.PLAYING if autoplay else Gst.State.PAUSED
            self._gst.set_state(target)
            self._set_playing(autoplay)
        else:
            self._start_vlc_fallback(file_path, autoplay=autoplay, start_at=start_at)

    def _start_vlc_fallback(self, file_path: str, autoplay: bool = True, start_at: float = 0.0) -> bool:
        vlc = self._ensure_vlc()
        if not vlc.available:
            self._set_playing(False)
            if self.on_error:
                self.on_error("Unsupported audio format and libVLC is unavailable.")
            return False
        self._using_vlc = True
        self._vlc_eos_fired = False
        self._vlc_err_fired = False
        if not vlc.load(file_path):
            self._set_playing(False)
            if self.on_error:
                self.on_error(f"Could not open: {os.path.basename(file_path)}")
            return False
        vlc.set_volume(self._volume)
        vlc.set_muted(self._muted)
        if autoplay:
            vlc.play()
            if start_at > 0.5:
                self._pending_seek = start_at
            self._set_playing(True)
        else:
            self._set_playing(False)
        return True

    def play(self) -> None:
        if not self._current_path:
            return
        if self._using_vlc:
            if self._vlc and self._vlc.available:
                self._vlc.play()
                self._set_playing(True)
        elif self._gst is not None:
            self._gst.set_state(Gst.State.PLAYING)
            self._set_playing(True)

    def pause(self) -> None:
        if self._using_vlc:
            if self._vlc and self._vlc.available:
                self._vlc.pause()
            self._set_playing(False)
        elif self._gst is not None:
            self._gst.set_state(Gst.State.PAUSED)
            self._set_playing(False)

    def toggle_play_pause(self) -> None:
        if self._is_playing:
            self.pause()
        else:
            self.play()

    def stop(self) -> None:
        if self._gst is not None:
            self._gst.set_state(Gst.State.NULL)
        if self._vlc is not None and self._vlc.available:
            self._vlc.stop()
        self._set_playing(False)

    def seek(self, seconds: float) -> None:
        target = max(0.0, seconds)
        self._seek_guard_pos = target
        self._seek_guard_until = time.monotonic() + 0.5
        if self._using_vlc:
            if self._vlc and self._vlc.available:
                self._vlc.seek(target)
        elif self._gst is not None:
            _res, cur_state, _pending = self._gst.get_state(0)
            if cur_state not in (Gst.State.PAUSED, Gst.State.PLAYING):
                self._pending_seek = target
                return
            ns = int(target * Gst.SECOND)
            ok = self._gst.seek_simple(
                Gst.Format.TIME,
                Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                ns,
            )
            if not ok:
                # Fallback if ACCURATE isn't supported by a rare demuxer
                self._gst.seek_simple(
                    Gst.Format.TIME,
                    Gst.SeekFlags.FLUSH | Gst.SeekFlags.KEY_UNIT,
                    ns,
                )

    def get_position(self) -> float:
        if not self._current_path:
            return 0.0
        if time.monotonic() < self._seek_guard_until:
            return self._seek_guard_pos
        if self._using_vlc:
            return self._vlc.get_position() if self._vlc else 0.0
        if self._gst is not None:
            ok, pos = self._gst.query_position(Gst.Format.TIME)
            if ok and pos >= 0:
                return pos / float(Gst.SECOND)
        return 0.0

    def get_duration(self) -> float:
        if not self._current_path:
            return 0.0
        if self._using_vlc:
            dur = self._vlc.get_duration() if self._vlc else 0.0
        elif self._gst is not None:
            ok, d = self._gst.query_duration(Gst.Format.TIME)
            dur = (d / float(Gst.SECOND)) if (ok and d > 0) else 0.0
        else:
            dur = 0.0
        if dur > 0 and abs(dur - self._last_duration) > 0.25:
            self._last_duration = dur
            if self.on_duration:
                self.on_duration(dur)
        return dur or self._last_duration

    def set_volume(self, volume: float) -> None:
        self._volume = max(0.0, min(1.0, volume))
        self._apply_gst_volume()
        if self._vlc is not None and self._vlc.available:
            self._vlc.set_volume(self._volume)

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        self._apply_gst_volume()
        if self._vlc is not None and self._vlc.available:
            self._vlc.set_muted(self._muted)

    def _poll_vlc(self) -> bool:
        if self._using_vlc and self._vlc and self._vlc.available and self._current_path:
            st = self._vlc.poll_state()
            if st == "playing":
                if self._pending_seek is not None:
                    seek_to = self._pending_seek
                    self._pending_seek = None
                    self._vlc.seek(seek_to)
                self.get_duration()
            elif st == "ended" and not self._vlc_eos_fired:
                self._vlc_eos_fired = True
                self._set_playing(False)
                if self.on_eos:
                    self.on_eos()
            elif st == "error" and not self._vlc_err_fired:
                self._vlc_err_fired = True
                self._set_playing(False)
                if self.on_error:
                    self.on_error(f"Could not play: {os.path.basename(self._current_path)}")
        return True

    def _on_gst_message(self, _bus: Gst.Bus, message: Gst.Message) -> None:
        if self._using_vlc or self._gst is None:
            return
        # Guard against stale messages arriving right after switching tracks
        try:
            active_uri = self._gst.get_property("current-uri") or self._gst.get_property("uri")
        except Exception:
            active_uri = self._current_uri
        if self._current_uri and active_uri and active_uri != self._current_uri:
            return
        mtype = message.type
        if mtype == Gst.MessageType.ELEMENT and self.on_spectrum is not None:
            st = message.get_structure()
            if st is not None and st.get_name() == "spectrum":
                m = _SPEC_MAG_RE.search(st.to_string())
                if m:
                    try:
                        raw = [float(x) for x in m.group(1).split(",")]
                        # Normalize -72 dB .. -14 dB into 0..1 with gentle high-freq tilt
                        bands: List[float] = []
                        n = len(raw)
                        for idx, db in enumerate(raw):
                            tilt = 1.0 + 0.35 * (idx / max(1, n - 1))
                            norm = max(0.0, min(1.0, ((db + 72.0) / 58.0) * tilt))
                            # Slight power curve makes beats pop clearly
                            bands.append(norm ** 1.18)
                        bass = sum(bands[:4]) / max(1, min(4, n))
                        energy = sum(bands[: min(20, n)]) / max(1, min(20, n))
                        self.on_spectrum(bands, bass, energy)
                    except ValueError:
                        pass
            return
        if mtype == Gst.MessageType.EOS:
            self._set_playing(False)
            if self.on_eos:
                self.on_eos()
        elif mtype == Gst.MessageType.DURATION_CHANGED:
            self.get_duration()
        elif mtype == Gst.MessageType.STATE_CHANGED and message.src == self._gst:
            _old, new, _pending = message.parse_state_changed()
            if new in (Gst.State.PLAYING, Gst.State.PAUSED):
                self.get_duration()
                if self._pending_seek is not None:
                    seek_to = self._pending_seek
                    self._pending_seek = None
                    self.seek(seek_to)
        elif mtype == Gst.MessageType.ERROR:
            err, _debug = message.parse_error()
            # Automatically fall back to libVLC for unsupported codecs/demuxers
            if self._current_path and os.path.isfile(self._current_path):
                self._gst.set_state(Gst.State.NULL)
                if self._start_vlc_fallback(
                    self._current_path,
                    autoplay=self._is_playing,
                    start_at=self._pending_seek or 0.0,
                ):
                    return
            self._set_playing(False)
            if self.on_error:
                self.on_error(err.message)

    def shutdown(self) -> None:
        if self._vlc_timer_id:
            GLib.source_remove(self._vlc_timer_id)
            self._vlc_timer_id = 0
        if self._gst is not None:
            self._gst.set_state(Gst.State.NULL)
        if self._vlc is not None:
            self._vlc.shutdown()
