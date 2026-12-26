"""Synced (.lrc) and plain-text lyrics parser and smart matcher."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

_TS_RE = re.compile(r"\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]")
_OFFSET_RE = re.compile(r"\[offset:\s*([+-]?\d+)\s*\]", re.IGNORECASE)
_META_TAG_RE = re.compile(r"^\[[a-zA-Z]{2,}:.*\]$")
_NORM_RE = re.compile(r"[^a-z0-9]+")

# Cached normalized index: dir_str -> list of (normalized_stem, Path)
_LRC_INDEX_CACHE: Dict[str, List[Tuple[str, Path]]] = {}


def invalidate_lyrics_cache() -> None:
    """Clear cached .lrc directory indices (call after rescanning folders)."""
    _LRC_INDEX_CACHE.clear()


def _get_lrc_index(directory: Path) -> List[Tuple[str, Path]]:
    key = str(directory)
    cached = _LRC_INDEX_CACHE.get(key)
    if cached is not None:
        return cached
    items: List[Tuple[str, Path]] = []
    try:
        for p in directory.iterdir():
            if p.suffix.lower() == ".lrc" and p.is_file():
                nl = _normalize(p.stem)
                if nl:
                    items.append((nl, p))
    except OSError:
        items = []
    _LRC_INDEX_CACHE[key] = items
    return items


@dataclass
class LyricLine:
    time: float  # seconds, -1.0 if unsynced
    text: str


@dataclass
class LyricsData:
    lines: List[LyricLine]
    synced: bool
    source_path: Optional[str] = None

    def active_index(self, position: float) -> int:
        """Return index of the active synced line for the given playback time."""
        if not self.synced or not self.lines:
            return -1
        lo, hi = 0, len(self.lines) - 1
        ans = -1
        while lo <= hi:
            mid = (lo + hi) // 2
            if self.lines[mid].time <= position + 0.08:
                ans = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return ans


def _normalize(text: str) -> str:
    t = text.lower()
    t = re.sub(r"\(\s*(?:mp3[_\s-]?\d+k?|official\s+(?:audio|video|lyric\s*video|lyrics|mv))\s*\)", "", t)
    t = re.sub(r"_private$", "", t)
    t = re.sub(r"^vlc-record-\d{4}-\d{2}-\d{2}-\d{2}h\d{2}m\d{2}s-", "", t)
    return _NORM_RE.sub("", t)


def parse_lrc(text: str, source_path: Optional[str] = None) -> LyricsData:
    offset = 0.0
    m_off = _OFFSET_RE.search(text)
    if m_off:
        offset = int(m_off.group(1)) / 1000.0

    synced_lines: List[LyricLine] = []
    plain_lines: List[LyricLine] = []

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        matches = list(_TS_RE.finditer(line))
        if matches:
            content = _TS_RE.sub("", line).strip()
            for m in matches:
                mins = int(m.group(1))
                secs = int(m.group(2))
                frac_raw = m.group(3)
                if frac_raw is None:
                    frac = 0.0
                elif len(frac_raw) == 1:
                    frac = int(frac_raw) / 10.0
                elif len(frac_raw) == 2:
                    frac = int(frac_raw) / 100.0
                else:
                    frac = int(frac_raw) / 1000.0
                ts = max(0.0, mins * 60.0 + secs + frac + offset)
                synced_lines.append(LyricLine(time=ts, text=content or "·"))
        elif not _META_TAG_RE.match(line):
            plain_lines.append(LyricLine(time=-1.0, text=line))

    if synced_lines:
        synced_lines.sort(key=lambda l: l.time)
        return LyricsData(lines=synced_lines, synced=True, source_path=source_path)
    return LyricsData(lines=plain_lines, synced=False, source_path=source_path)


def find_lyrics(audio_path: str, title: str = "", artist: str = "", search_dirs: Optional[List[str]] = None) -> Optional[LyricsData]:
    """Find a matching .lrc file alongside the track or in music folders."""
    ap = Path(audio_path)
    stem = ap.stem
    candidate_dirs: List[Path] = [ap.parent]
    music_dir = Path.home() / "Music"
    if music_dir.is_dir() and music_dir not in candidate_dirs:
        candidate_dirs.append(music_dir)
    if search_dirs:
        for d in search_dirs:
            dp = Path(d)
            if dp.is_dir() and dp not in candidate_dirs:
                candidate_dirs.append(dp)

    # 1. Exact stem & common suffixes in the same folder first
    direct_names = [
        f"{stem}.lrc",
        f"{stem}_private.lrc",
        f"{stem}(MP3_320K).lrc",
        f"{stem}(MP3_320K)_private.lrc",
        f"{stem}.txt",
    ]
    for d in candidate_dirs[:2]:
        for name in direct_names:
            p = d / name
            if p.is_file():
                try:
                    return parse_lrc(p.read_text(encoding="utf-8", errors="replace"), str(p))
                except OSError:
                    pass

    # 2. Normalized fuzzy match across .lrc files (handles downloaded names)
    targets = [t for t in (_normalize(stem), _normalize(title), _normalize(f"{artist}{title}")) if len(t) >= 3]
    if not targets:
        return None

    best: Optional[Tuple[int, Path]] = None
    for d in candidate_dirs:
        for nl, p in _get_lrc_index(d):
            score = 0
            for t in targets:
                if nl == t:
                    score = max(score, 100)
                elif len(t) >= 5 and (t in nl or nl in t):
                    ratio = min(len(t), len(nl)) / max(len(t), len(nl))
                    if ratio >= 0.55:
                        score = max(score, int(ratio * 85))
            if score >= 65 and (best is None or score > best[0]):
                best = (score, p)

    if best:
        p = best[1]
        try:
            return parse_lrc(p.read_text(encoding="utf-8", errors="replace"), str(p))
        except OSError:
            pass
    return None
