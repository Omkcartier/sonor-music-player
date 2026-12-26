"""Configuration, paths, supported formats, and persistent state."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import List, Dict, Optional

AUDIO_EXTENSIONS = frozenset({
    ".mp3", ".flac", ".ogg", ".oga", ".opus", ".wav",
    ".m4a", ".aac", ".wma", ".alac", ".wv", ".ape",
    ".aiff", ".aif", ".mka", ".weba", ".webm", ".amr",
    ".3gp", ".mpc", ".tta", ".spx", ".dsf", ".dff",
    ".mp2", ".mp1", ".ac3", ".m4b", ".m4p",
})

LYRIC_EXTENSIONS = frozenset({".lrc", ".txt"})

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "sonor"
DATA_DIR = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "sonor"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "sonor"
COVER_CACHE_DIR = CACHE_DIR / "covers"
CONFIG_FILE = CONFIG_DIR / "config.json"
DB_FILE = DATA_DIR / "library.db"


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, DATA_DIR, CACHE_DIR, COVER_CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)


def default_music_folders() -> List[str]:
    """Return sensible default local music directories that exist."""
    candidates = [
        Path.home() / "Music",
    ]
    # Include XDG Music dir if customized
    xdg_music = os.environ.get("XDG_MUSIC_DIR")
    if xdg_music:
        candidates.insert(0, Path(xdg_music))

    found: List[str] = []
    seen = set()
    for p in candidates:
        try:
            rp = str(p.expanduser().resolve())
        except OSError:
            continue
        if p.is_dir() and rp not in seen:
            seen.add(rp)
            found.append(rp)
    if not found:
        found.append(str(Path.home() / "Music"))
    return found


def discover_extra_folders() -> List[str]:
    """Suggest other folders on this machine that might contain internal music."""
    home = Path.home()
    candidates = [
        home / "Downloads",
        home / "Videos",
        home / "Documents",
        home / "Desktop",
        home / "WindowsFiles",
        Path("/mnt"),
        Path("/media"),
    ]
    found: List[str] = []
    seen = set()
    for c in candidates:
        try:
            if not c.exists():
                continue
            rp = str(c.resolve())
        except OSError:
            continue
        if rp not in seen:
            seen.add(rp)
            found.append(str(c))
    return found


@dataclass
class AppConfig:
    folders: List[str] = field(default_factory=default_music_folders)
    favorites: List[str] = field(default_factory=list)
    play_counts: Dict[str, int] = field(default_factory=dict)
    volume: float = 0.8
    muted: bool = False
    shuffle: bool = False
    repeat: str = "off"  # "off", "all", "one"
    theme: str = "dark"  # "system", "light", "dark"
    sort_by: str = "title"  # "title", "artist", "album", "date_added", "duration"
    sort_desc: bool = False
    last_track: Optional[str] = None
    last_position: float = 0.0
    show_lyrics: bool = False
    window_width: int = 1040
    window_height: int = 700
    window_maximized: bool = False

    def save(self) -> None:
        ensure_dirs()
        tmp = CONFIG_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        tmp.replace(CONFIG_FILE)

    @classmethod
    def load(cls) -> "AppConfig":
        ensure_dirs()
        if not CONFIG_FILE.is_file():
            cfg = cls()
            cfg.save()
            return cfg
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        known = {f for f in cls.__dataclass_fields__}
        filtered = {k: v for k, v in raw.items() if k in known}
        cfg = cls(**filtered)
        if not cfg.folders:
            cfg.folders = default_music_folders()
        if cfg.repeat not in ("off", "all", "one"):
            cfg.repeat = "off"
        if cfg.theme not in ("system", "light", "dark"):
            cfg.theme = "system"
        cfg.volume = max(0.0, min(1.0, float(cfg.volume)))
        return cfg
