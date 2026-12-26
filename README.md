# Sonor

A minimalist native Linux music player crafted in an **obsidian black & navy blue glassmorphism** dark theme, built with Python 3, GTK 4, Libadwaita, GStreamer, and automatic `libVLC` fallback.

## Features
- **All internal audio formats**: MP3, FLAC, OGG, Opus, WAV, M4A, AAC, ALAC, WMA, WavPack, APE, AIFF, MKA, WebM/WebA, AMR, 3GP, MPC, TTA, DSF, and more.
- **Dual playback engine**: GStreamer `playbin3` primary (PipeWire/PulseAudio native with accurate seek) and automatic headless `libVLC` fallback for extra codecs.
- **Deep black & navy blue glassmorphism**: Forced dark theme with frosted translucent panels, specular navy borders, and butter-smooth `cubic-bezier` hover transitions.
- **Nyx-style fluid music wave**: GPU-accelerated GTK 4 `Gsk.PathBuilder` 3-layer overlapping liquid wave driven by real-time GStreamer `spectrum` FFT analysis (full panel, bottom bar, and miniplayer).
- **Synced `.lrc` lyrics with music-synced glow**: Automatically matches `.lrc` files (including `_private` and `(MP3_320K)` naming), auto-scrolls with VSync ease-out, supports click-to-seek, and pulses the active lyric glow in sync with the song's energy.
- **Minimalist Miniplayer**: Toggle with the header button, **`Ctrl+M`**, or by shrinking the window narrow (`< 520px`) via native `Adw.Breakpoint`.
- **Smooth scrolling & fast library**: VSync-locked inertial wheel scrolling across Library, Favorites, Folders, Queue, and Lyrics; lazy row menus; background recursive scanner with SQLite cache; pure-Python ID3/FLAC/OGG/MP4/WAV metadata & cover art reader; drag-and-drop.
- **Zero extra Python dependencies**: Uses only Python 3 stdlib and preinstalled system GTK 4 / Libadwaita / GStreamer / `libVLC` libraries.

## Stack
- Python 3 + PyGObject (`gi`)
- GTK 4 & Libadwaita (`Adw`)
- `Gsk.PathBuilder` / `Gtk.Snapshot` (GPU rendering)
- GStreamer `1.0` (`playbin3` + `spectrum`) & `libVLC` (`ctypes` fallback)
- SQLite + JSON local persistence

## Run & Install
```bash
./run.sh
```

To add Sonor to your Linux application launcher and `~/.local/bin/sonor`:
```bash
./install.sh
```

## Keyboard Shortcuts
| Action | Shortcut |
|---|---|
| Play / Pause | `Space` |
| Next / Previous | `N` / `P` |
| Seek Back / Forward 5s | `Ctrl + Left` / `Ctrl + Right` |
| Toggle Miniplayer | `Ctrl + M` |
| Toggle Lyrics | `L` |
| Toggle Favorite | `F` |
| Shuffle | `S` |
| Cycle Repeat | `R` |
| Mute / Unmute | `M` |
| Search Library | `Ctrl + F` |
| Open Files / Add Folder | `Ctrl + O` / `Ctrl + Shift + O` |
| Rescan Library | `Ctrl + R` |
