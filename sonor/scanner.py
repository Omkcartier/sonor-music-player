"""SQLite-cached recursive local music scanner."""

from __future__ import annotations

import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .config import AUDIO_EXTENSIONS, DB_FILE, ensure_dirs
from .metadata import extract_metadata


@dataclass
class Track:
    path: str
    title: str
    artist: str
    album: str
    duration: float
    track_number: int
    year: str
    genre: str
    bitrate: int
    sample_rate: int
    format: str
    cover_path: Optional[str]
    folder: str
    mtime: float
    size: int
    date_added: float


def _open_db() -> sqlite3.Connection:
    ensure_dirs()
    conn = sqlite3.connect(str(DB_FILE))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tracks (
            path TEXT PRIMARY KEY,
            title TEXT,
            artist TEXT,
            album TEXT,
            duration REAL,
            track_number INTEGER,
            year TEXT,
            genre TEXT,
            bitrate INTEGER,
            sample_rate INTEGER,
            format TEXT,
            cover_path TEXT,
            folder TEXT,
            mtime REAL,
            size INTEGER,
            date_added REAL
        )
        """
    )
    conn.commit()
    return conn


def load_cached_tracks() -> List[Track]:
    conn = _open_db()
    try:
        # Clean stray UTF-16 BOM characters cached by earlier scans
        conn.execute(
            """
            UPDATE tracks
            SET title = TRIM(REPLACE(title, char(65279), '')),
                artist = TRIM(REPLACE(artist, char(65279), '')),
                album = TRIM(REPLACE(album, char(65279), ''))
            WHERE instr(title, char(65279)) > 0
               OR instr(artist, char(65279)) > 0
               OR instr(album, char(65279)) > 0
            """
        )
        conn.commit()
        rows = conn.execute(
            """
            SELECT path, title, artist, album, duration, track_number,
                   year, genre, bitrate, sample_rate, format, cover_path,
                   folder, mtime, size, date_added
            FROM tracks
            """
        ).fetchall()
    finally:
        conn.close()
    return [Track(*r) for r in rows]


def prune_tracks_outside_folders(folders: List[str]) -> None:
    """Remove cached tracks that no longer fall under any active music folder."""
    real_roots = []
    for f in folders:
        try:
            rp = os.path.realpath(f)
            if not rp.endswith(os.sep):
                rp += os.sep
            real_roots.append(rp)
        except OSError:
            continue
    conn = _open_db()
    try:
        rows = conn.execute("SELECT path FROM tracks").fetchall()
        for (p,) in rows:
            if not any(p.startswith(r) for r in real_roots):
                conn.execute("DELETE FROM tracks WHERE path = ?", (p,))
        conn.commit()
    finally:
        conn.close()


def upsert_single_track(path: str) -> Optional[Track]:
    p = Path(path)
    if not p.is_file():
        return None
    try:
        st = p.stat()
    except OSError:
        return None
    meta = extract_metadata(path)
    now = time.time()
    track = Track(
        path=str(p.resolve()),
        title=meta.title,
        artist=meta.artist,
        album=meta.album,
        duration=meta.duration,
        track_number=meta.track_number,
        year=meta.year,
        genre=meta.genre,
        bitrate=meta.bitrate,
        sample_rate=meta.sample_rate,
        format=meta.format,
        cover_path=meta.cover_path,
        folder=str(p.resolve().parent),
        mtime=st.st_mtime,
        size=st.st_size,
        date_added=now,
    )
    conn = _open_db()
    try:
        conn.execute(
            """
            INSERT OR REPLACE INTO tracks (
                path, title, artist, album, duration, track_number,
                year, genre, bitrate, sample_rate, format, cover_path,
                folder, mtime, size, date_added
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                track.path, track.title, track.artist, track.album,
                track.duration, track.track_number, track.year, track.genre,
                track.bitrate, track.sample_rate, track.format, track.cover_path,
                track.folder, track.mtime, track.size, track.date_added,
            ),
        )
        conn.commit()
    finally:
        conn.close()
    return track


def update_track_duration(path: str, duration: float) -> None:
    if duration <= 0:
        return
    conn = _open_db()
    try:
        conn.execute("UPDATE tracks SET duration = ? WHERE path = ?", (duration, path))
        conn.commit()
    finally:
        conn.close()


class LibraryScanner:
    """Scans configured directories in a background thread with incremental caching."""

    def __init__(self) -> None:
        self._cancel = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def cancel(self) -> None:
        self._cancel.set()

    def scan_async(
        self,
        folders: List[str],
        force_rescan: bool = False,
        on_progress: Optional[Callable[[int, int, str], None]] = None,
        on_done: Optional[Callable[[List[Track]], None]] = None,
    ) -> None:
        if self.is_running():
            self.cancel()
        self._cancel = threading.Event()
        cancel_ev = self._cancel

        def worker() -> None:
            conn = _open_db()
            existing: Dict[str, Tuple[float, int]] = {}
            if not force_rescan:
                for row in conn.execute("SELECT path, mtime, size FROM tracks"):
                    existing[row[0]] = (row[1], row[2])

            discovered: List[Tuple[str, float, int, str]] = []
            seen_paths = set()
            skip_dirs = {".git", ".cache", "node_modules", "__pycache__", ".Trash-1000", "proc", "sys", "dev"}

            for folder in folders:
                if cancel_ev.is_set():
                    break
                if not os.path.isdir(folder):
                    continue
                for root, dirs, files in os.walk(folder, followlinks=False):
                    if cancel_ev.is_set():
                        break
                    dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
                    for fname in files:
                        ext = os.path.splitext(fname)[1].lower()
                        if ext not in AUDIO_EXTENSIONS:
                            continue
                        full = os.path.join(root, fname)
                        try:
                            rp = os.path.realpath(full)
                            if rp in seen_paths:
                                continue
                            st = os.stat(rp)
                            if st.st_size < 1024:
                                continue
                        except OSError:
                            continue
                        seen_paths.add(rp)
                        discovered.append((rp, st.st_mtime, st.st_size, os.path.dirname(rp)))

            total = len(discovered)
            now = time.time()
            changed = 0

            for idx, (rp, mtime, size, parent) in enumerate(discovered, start=1):
                if cancel_ev.is_set():
                    break
                prev = existing.get(rp)
                if prev is not None and abs(prev[0] - mtime) < 0.01 and prev[1] == size:
                    continue
                meta = extract_metadata(rp)
                conn.execute(
                    """
                    INSERT OR REPLACE INTO tracks (
                        path, title, artist, album, duration, track_number,
                        year, genre, bitrate, sample_rate, format, cover_path,
                        folder, mtime, size, date_added
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rp, meta.title, meta.artist, meta.album,
                        meta.duration, meta.track_number, meta.year, meta.genre,
                        meta.bitrate, meta.sample_rate, meta.format, meta.cover_path,
                        parent, mtime, size, now,
                    ),
                )
                changed += 1
                if changed % 25 == 0:
                    conn.commit()
                if on_progress and (idx % 10 == 0 or idx == total):
                    on_progress(idx, total, meta.title)

            if not cancel_ev.is_set():
                # Remove entries whose files no longer exist (keep ones outside current folders only if still present)
                rows = conn.execute("SELECT path FROM tracks").fetchall()
                for (p,) in rows:
                    if p not in seen_paths and not os.path.isfile(p):
                        conn.execute("DELETE FROM tracks WHERE path = ?", (p,))
                conn.commit()

            all_rows = conn.execute(
                """
                SELECT path, title, artist, album, duration, track_number,
                       year, genre, bitrate, sample_rate, format, cover_path,
                       folder, mtime, size, date_added
                FROM tracks
                """
            ).fetchall()
            conn.close()

            if on_done and not cancel_ev.is_set():
                on_done([Track(*r) for r in all_rows])

        self._thread = threading.Thread(target=worker, daemon=True)
        self._thread.start()
