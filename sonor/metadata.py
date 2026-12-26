"""Zero-dependency pure-Python audio metadata and cover art extractor.

Supports:
  - MP3 (ID3v2.2 / v2.3 / v2.4, ID3v1 fallback, APIC/PIC cover art, duration estimate)
  - FLAC (STREAMINFO exact duration, VORBIS_COMMENT, PICTURE cover art)
  - OGG Vorbis / Opus (Vorbis comment header, approximate/exact granule duration)
  - MP4 / M4A / ALAC (moov/udta/meta/ilst tags, mvhd duration, covr cover art)
  - WAV (RIFF fmt/data exact duration)
  - Clean filename parsing fallback for untagged files
"""

from __future__ import annotations

import base64
import hashlib
import os
import re
import struct
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from .config import COVER_CACHE_DIR, ensure_dirs

# Clean common clutter from downloaded / recorded audio filenames
_NOISE_PATTERNS = [
    re.compile(r"^vlc-record-\d{4}-\d{2}-\d{2}-\d{2}h\d{2}m\d{2}s-", re.IGNORECASE),
    re.compile(r"\(\s*(?:mp3[_\s-]?\d+k?|320kbps|128kbps|flac|hq|hd|audio|video)\s*\)", re.IGNORECASE),
    re.compile(r"\(\s*official\s+(?:music\s+)?(?:video|audio|lyric\s*video|lyrics|visualizer|mv)\s*\)", re.IGNORECASE),
    re.compile(r"\[\s*official\s+(?:music\s+)?(?:video|audio|lyric\s*video|lyrics|visualizer|mv)\s*\]", re.IGNORECASE),
    re.compile(r"_private$", re.IGNORECASE),
    re.compile(r"\s*-\s*$"),
]


@dataclass
class TrackMetadata:
    title: str
    artist: str = "Unknown Artist"
    album: str = "Unknown Album"
    duration: float = 0.0
    track_number: int = 0
    year: str = ""
    genre: str = ""
    bitrate: int = 0
    sample_rate: int = 0
    format: str = ""
    cover_path: Optional[str] = None


def clean_stem(stem: str) -> str:
    s = stem.strip()
    for pat in _NOISE_PATTERNS:
        s = pat.sub("", s)
    s = s.replace("_", " ")
    s = re.sub(r"\s{2,}", " ", s).strip(" -_")
    return s or stem


def guess_from_filename(path: Path) -> Tuple[str, str]:
    """Return (title, artist) guessed from filename."""
    cleaned = clean_stem(path.stem)
    if " - " in cleaned:
        parts = cleaned.split(" - ", 1)
        left, right = parts[0].strip(), parts[1].strip()
        # If left looks like a track number (e.g. "01 - Song Name")
        if re.fullmatch(r"\d{1,3}", left):
            return right or cleaned, "Unknown Artist"
        return right or cleaned, left or "Unknown Artist"
    return cleaned, "Unknown Artist"


def _save_cover(data: bytes, ext: str = ".jpg") -> Optional[str]:
    if not data or len(data) < 64:
        return None
    ensure_dirs()
    digest = hashlib.sha1(data).hexdigest()[:20]
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        ext = ".png"
    elif data[:3] == b"\xff\xd8\xff":
        ext = ".jpg"
    elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        ext = ".webp"
    out = COVER_CACHE_DIR / f"{digest}{ext}"
    if not out.is_file():
        try:
            out.write_bytes(data)
        except OSError:
            return None
    return str(out)


def _clean_tag_text(text: str) -> str:
    """Strip UTF-16 BOM markers, NULs, and stray outer whitespace."""
    if not text:
        return ""
    text = text.replace("\ufeff", "").replace("\x00", "")
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r"\s{2,}", " ", text).strip()
    return text


def _decode_id3_text(raw: bytes, enc: int) -> str:
    if not raw:
        return ""
    try:
        if enc == 0:
            return _clean_tag_text(raw.split(b"\x00", 1)[0].decode("latin-1", errors="replace"))
        if enc == 1:
            part = raw
            if part.startswith(b"\xff\xfe") or part.startswith(b"\xfe\xff"):
                text = part.decode("utf-16", errors="replace")
            else:
                text = part.decode("utf-16-le", errors="replace")
            return _clean_tag_text(text.split("\x00", 1)[0])
        if enc == 2:
            return _clean_tag_text(raw.decode("utf-16-be", errors="replace").split("\x00", 1)[0])
        if enc == 3:
            return _clean_tag_text(raw.decode("utf-8", errors="replace").split("\x00", 1)[0])
    except Exception:
        pass
    return _clean_tag_text(raw.decode("utf-8", errors="replace"))


def _syncsafe_to_int(b: bytes) -> int:
    return ((b[0] & 0x7F) << 21) | ((b[1] & 0x7F) << 14) | ((b[2] & 0x7F) << 7) | (b[3] & 0x7F)


def _parse_apic(data: bytes, v22: bool = False) -> Optional[bytes]:
    if len(data) < 8:
        return None
    enc = data[0]
    pos = 1
    if v22:
        pos += 3  # image format (e.g. JPG/PNG)
    else:
        nul = data.find(b"\x00", pos)
        if nul == -1:
            return None
        pos = nul + 1
    if pos >= len(data):
        return None
    pos += 1  # picture type
    # Skip description (null-terminated)
    if enc in (1, 2):
        while pos + 1 < len(data):
            if data[pos] == 0 and data[pos + 1] == 0:
                pos += 2
                break
            pos += 2
    else:
        nul = data.find(b"\x00", pos)
        if nul == -1:
            return None
        pos = nul + 1
    img = data[pos:]
    return img if len(img) >= 64 else None


def _parse_mp3_duration(f, audio_start: int, file_size: int) -> Tuple[float, int, int]:
    """Estimate MP3 duration, bitrate (kbps), sample rate from Xing/VBRI or first frame."""
    f.seek(audio_start)
    buf = f.read(min(65536, max(0, file_size - audio_start)))
    if len(buf) < 4:
        return 0.0, 0, 0

    bitrates_v1_l3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
    bitrates_v2_l3 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0]
    srate_table = {
        3: [44100, 48000, 32000],  # MPEG1
        2: [22050, 24000, 16000],  # MPEG2
        0: [11025, 12000, 8000],   # MPEG2.5
    }

    audio_bytes = max(0, file_size - audio_start)
    i = 0
    while i < len(buf) - 4:
        if buf[i] == 0xFF and (buf[i + 1] & 0xE0) == 0xE0:
            b1, b2, b3 = buf[i + 1], buf[i + 2], buf[i + 3]
            ver = (b1 >> 3) & 0x03
            layer = (b1 >> 1) & 0x03
            br_idx = (b2 >> 4) & 0x0F
            sr_idx = (b2 >> 2) & 0x03
            mode = (b3 >> 6) & 0x03
            if ver != 1 and layer == 1 and 0 < br_idx < 15 and sr_idx < 3:
                sr = srate_table[ver][sr_idx]
                br = (bitrates_v1_l3 if ver == 3 else bitrates_v2_l3)[br_idx]
                samples_per_frame = 1152 if ver == 3 else 576
                # Check Xing/Info VBR header
                if ver == 3:
                    side_info = 17 if mode == 3 else 32
                else:
                    side_info = 9 if mode == 3 else 17
                xp = i + 4 + side_info
                if xp + 12 <= len(buf) and buf[xp:xp + 4] in (b"Xing", b"Info"):
                    flags = struct.unpack(">I", buf[xp + 4:xp + 8])[0]
                    if flags & 0x01:
                        frames = struct.unpack(">I", buf[xp + 8:xp + 12])[0]
                        if frames > 0 and sr > 0:
                            dur = frames * samples_per_frame / sr
                            avg_br = int((audio_bytes * 8) / dur / 1000) if dur > 0 else br
                            return dur, avg_br, sr
                # Check VBRI header
                vp = i + 36
                if vp + 18 <= len(buf) and buf[vp:vp + 4] == b"VBRI":
                    frames = struct.unpack(">I", buf[vp + 14:vp + 18])[0]
                    if frames > 0 and sr > 0:
                        dur = frames * samples_per_frame / sr
                        avg_br = int((audio_bytes * 8) / dur / 1000) if dur > 0 else br
                        return dur, avg_br, sr
                # CBR fallback
                if br > 0:
                    dur = (audio_bytes * 8) / (br * 1000.0)
                    return dur, br, sr
        i += 1
    return 0.0, 0, 0


def _parse_mp3(path: Path, meta: TrackMetadata) -> None:
    file_size = path.stat().st_size
    audio_start = 0
    with open(path, "rb") as f:
        header = f.read(10)
        if len(header) == 10 and header[:3] == b"ID3":
            ver_major = header[3]
            flags = header[5]
            tag_size = _syncsafe_to_int(header[6:10])
            audio_start = 10 + tag_size
            tag_data = f.read(min(tag_size, 12 * 1024 * 1024))
            pos = 0
            # Skip extended header if present
            if (flags & 0x40) and len(tag_data) >= 4:
                ext_size = _syncsafe_to_int(tag_data[:4]) if ver_major == 4 else struct.unpack(">I", tag_data[:4])[0]
                pos = ext_size if ver_major == 4 else (4 + ext_size)

            cover_bytes: Optional[bytes] = None
            while pos < len(tag_data):
                if ver_major == 2:
                    if pos + 6 > len(tag_data):
                        break
                    fid = tag_data[pos:pos + 3].decode("latin-1", errors="ignore")
                    fsize = (tag_data[pos + 3] << 16) | (tag_data[pos + 4] << 8) | tag_data[pos + 5]
                    pos += 6
                else:
                    if pos + 10 > len(tag_data):
                        break
                    fid = tag_data[pos:pos + 4].decode("latin-1", errors="ignore")
                    raw_size = tag_data[pos + 4:pos + 8]
                    fsize = _syncsafe_to_int(raw_size) if ver_major == 4 else struct.unpack(">I", raw_size)[0]
                    pos += 10
                if not fid.strip("\x00") or fsize <= 0 or pos + fsize > len(tag_data):
                    break
                payload = tag_data[pos:pos + fsize]
                pos += fsize

                if fid in ("TIT2", "TT2"):
                    val = _decode_id3_text(payload[1:], payload[0])
                    if val:
                        meta.title = val
                elif fid in ("TPE1", "TP1"):
                    val = _decode_id3_text(payload[1:], payload[0])
                    if val:
                        meta.artist = val
                elif fid in ("TPE2", "TP2") and meta.artist == "Unknown Artist":
                    val = _decode_id3_text(payload[1:], payload[0])
                    if val:
                        meta.artist = val
                elif fid in ("TALB", "TAL"):
                    val = _decode_id3_text(payload[1:], payload[0])
                    if val:
                        meta.album = val
                elif fid in ("TRCK", "TRK"):
                    val = _decode_id3_text(payload[1:], payload[0])
                    m = re.match(r"(\d+)", val)
                    if m:
                        meta.track_number = int(m.group(1))
                elif fid in ("TDRC", "TYER", "TYE"):
                    val = _decode_id3_text(payload[1:], payload[0])
                    if val:
                        meta.year = val[:4]
                elif fid in ("TCON", "TCO"):
                    val = _decode_id3_text(payload[1:], payload[0])
                    if val:
                        meta.genre = re.sub(r"^\(\d+\)", "", val).strip()
                elif fid == "TLEN":
                    val = _decode_id3_text(payload[1:], payload[0])
                    if val.isdigit():
                        meta.duration = int(val) / 1000.0
                elif fid in ("APIC", "PIC") and cover_bytes is None:
                    cover_bytes = _parse_apic(payload, v22=(fid == "PIC"))

            if cover_bytes:
                meta.cover_path = _save_cover(cover_bytes)

        # ID3v1 fallback if title/artist still missing
        if (meta.artist == "Unknown Artist" or meta.album == "Unknown Album") and file_size >= 128:
            f.seek(file_size - 128)
            tail = f.read(128)
            if tail[:3] == b"TAG":
                t_title = tail[3:33].decode("latin-1", errors="ignore").strip("\x00 ")
                t_artist = tail[33:63].decode("latin-1", errors="ignore").strip("\x00 ")
                t_album = tail[63:93].decode("latin-1", errors="ignore").strip("\x00 ")
                t_year = tail[93:97].decode("latin-1", errors="ignore").strip("\x00 ")
                if t_title and meta.title == clean_stem(path.stem):
                    meta.title = t_title
                if t_artist and meta.artist == "Unknown Artist":
                    meta.artist = t_artist
                if t_album and meta.album == "Unknown Album":
                    meta.album = t_album
                if t_year and not meta.year:
                    meta.year = t_year

        dur, br, sr = _parse_mp3_duration(f, audio_start, file_size)
        if meta.duration <= 0 and dur > 0:
            meta.duration = dur
        meta.bitrate = br
        meta.sample_rate = sr


def _parse_vorbis_comments(data: bytes) -> Dict[str, str]:
    comments: Dict[str, str] = {}
    if len(data) < 8:
        return comments
    pos = 0
    vendor_len = struct.unpack("<I", data[pos:pos + 4])[0]
    pos += 4 + vendor_len
    if pos + 4 > len(data):
        return comments
    count = struct.unpack("<I", data[pos:pos + 4])[0]
    pos += 4
    for _ in range(min(count, 200)):
        if pos + 4 > len(data):
            break
        slen = struct.unpack("<I", data[pos:pos + 4])[0]
        pos += 4
        if pos + slen > len(data):
            break
        item = data[pos:pos + slen].decode("utf-8", errors="replace")
        pos += slen
        if "=" in item:
            k, v = item.split("=", 1)
            kl = k.lower().strip()
            if kl not in comments:
                comments[kl] = v.strip()
    return comments


def _parse_flac_picture(data: bytes) -> Optional[bytes]:
    if len(data) < 32:
        return None
    pos = 4  # picture type
    mime_len = struct.unpack(">I", data[pos:pos + 4])[0]
    pos += 4 + mime_len
    if pos + 4 > len(data):
        return None
    desc_len = struct.unpack(">I", data[pos:pos + 4])[0]
    pos += 4 + desc_len + 16  # skip width, height, depth, colors
    if pos + 4 > len(data):
        return None
    img_len = struct.unpack(">I", data[pos:pos + 4])[0]
    pos += 4
    if pos + img_len > len(data):
        return None
    return data[pos:pos + img_len]


def _apply_vorbis_comments(meta: TrackMetadata, comments: Dict[str, str]) -> None:
    if comments.get("title"):
        v = _clean_tag_text(comments["title"])
        if v:
            meta.title = v
    if comments.get("artist"):
        v = _clean_tag_text(comments["artist"])
        if v:
            meta.artist = v
    elif comments.get("albumartist"):
        v = _clean_tag_text(comments["albumartist"])
        if v:
            meta.artist = v
    if comments.get("album"):
        v = _clean_tag_text(comments["album"])
        if v:
            meta.album = v
    if comments.get("genre"):
        v = _clean_tag_text(comments["genre"])
        if v:
            meta.genre = v
    if comments.get("date") or comments.get("year"):
        meta.year = _clean_tag_text(comments.get("date") or comments.get("year", ""))[:4]
    if comments.get("tracknumber"):
        m = re.match(r"(\d+)", comments["tracknumber"])
        if m:
            meta.track_number = int(m.group(1))
    pic_b64 = comments.get("metadata_block_picture")
    if pic_b64 and not meta.cover_path:
        try:
            pic = _parse_flac_picture(base64.b64decode(pic_b64))
            if pic:
                meta.cover_path = _save_cover(pic)
        except Exception:
            pass


def _parse_flac(path: Path, meta: TrackMetadata) -> None:
    with open(path, "rb") as f:
        if f.read(4) != b"fLaC":
            return
        while True:
            hdr = f.read(4)
            if len(hdr) < 4:
                break
            is_last = bool(hdr[0] & 0x80)
            btype = hdr[0] & 0x7F
            blen = (hdr[1] << 16) | (hdr[2] << 8) | hdr[3]
            if blen > 16 * 1024 * 1024:
                break
            data = f.read(blen)
            if len(data) < blen:
                break
            if btype == 0 and len(data) >= 18:  # STREAMINFO
                sr = (data[10] << 12) | (data[11] << 4) | (data[12] >> 4)
                total_samples = ((data[13] & 0x0F) << 32) | struct.unpack(">I", data[14:18])[0]
                meta.sample_rate = sr
                if sr > 0 and total_samples > 0:
                    meta.duration = total_samples / sr
                    fsize = path.stat().st_size
                    meta.bitrate = int((fsize * 8) / meta.duration / 1000)
            elif btype == 4:  # VORBIS_COMMENT
                _apply_vorbis_comments(meta, _parse_vorbis_comments(data))
            elif btype == 6 and not meta.cover_path:  # PICTURE
                img = _parse_flac_picture(data)
                if img:
                    meta.cover_path = _save_cover(img)
            if is_last:
                break


def _parse_ogg(path: Path, meta: TrackMetadata) -> None:
    file_size = path.stat().st_size
    sample_rate = 0
    with open(path, "rb") as f:
        head = f.read(min(65536, file_size))
        # Parse Vorbis/Opus identification + comments from first pages
        pos = 0
        pages_read = 0
        while pos + 27 <= len(head) and pages_read < 6:
            if head[pos:pos + 4] != b"OggS":
                idx = head.find(b"OggS", pos + 1)
                if idx == -1:
                    break
                pos = idx
            n_segs = head[pos + 26]
            if pos + 27 + n_segs > len(head):
                break
            seg_table = head[pos + 27:pos + 27 + n_segs]
            body_len = sum(seg_table)
            body_start = pos + 27 + n_segs
            body = head[body_start:body_start + body_len]
            if body.startswith(b"\x01vorbis") and len(body) >= 16:
                sample_rate = struct.unpack("<I", body[12:16])[0]
                meta.sample_rate = sample_rate
                br_nom = struct.unpack("<I", body[20:24])[0] if len(body) >= 24 else 0
                if br_nom:
                    meta.bitrate = br_nom // 1000
            elif body.startswith(b"OpusHead") and len(body) >= 16:
                sample_rate = 48000
                meta.sample_rate = 48000
            elif body.startswith(b"\x03vorbis"):
                _apply_vorbis_comments(meta, _parse_vorbis_comments(body[7:]))
            elif body.startswith(b"OpusTags"):
                _apply_vorbis_comments(meta, _parse_vorbis_comments(body[8:]))
            pos = body_start + body_len
            pages_read += 1

        # Read last OggS page for granule position -> exact duration
        if sample_rate > 0 and file_size > 27:
            tail_len = min(65536, file_size)
            f.seek(file_size - tail_len)
            tail = f.read(tail_len)
            idx = tail.rfind(b"OggS")
            if idx != -1 and idx + 14 <= len(tail):
                granule = struct.unpack("<q", tail[idx + 6:idx + 14])[0]
                if granule > 0:
                    meta.duration = granule / float(sample_rate)


def _iter_mp4_atoms(data: bytes, start: int = 0, end: Optional[int] = None):
    if end is None:
        end = len(data)
    pos = start
    while pos + 8 <= end:
        size = struct.unpack(">I", data[pos:pos + 4])[0]
        atype = data[pos + 4:pos + 8]
        hdr = 8
        if size == 1 and pos + 16 <= end:
            size = struct.unpack(">Q", data[pos + 8:pos + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - pos
        if size < hdr or pos + size > end:
            break
        yield atype, pos + hdr, pos + size
        pos += size


def _parse_mp4_ilst_text(data: bytes, start: int, end: int) -> str:
    for atype, s, e in _iter_mp4_atoms(data, start, end):
        if atype == b"data" and e - s > 8:
            return _clean_tag_text(data[s + 8:e].decode("utf-8", errors="replace"))
    return ""


def _parse_mp4(path: Path, meta: TrackMetadata) -> None:
    file_size = path.stat().st_size
    with open(path, "rb") as f:
        # Walk top-level atoms to locate moov without reading huge mdat
        pos = 0
        moov_data: Optional[bytes] = None
        while pos + 8 <= file_size:
            f.seek(pos)
            hdr = f.read(16)
            if len(hdr) < 8:
                break
            size = struct.unpack(">I", hdr[:4])[0]
            atype = hdr[4:8]
            hlen = 8
            if size == 1 and len(hdr) >= 16:
                size = struct.unpack(">Q", hdr[8:16])[0]
                hlen = 16
            elif size == 0:
                size = file_size - pos
            if size < hlen:
                break
            if atype == b"moov":
                if size <= 24 * 1024 * 1024:
                    f.seek(pos + hlen)
                    moov_data = f.read(size - hlen)
                break
            pos += size

    if not moov_data:
        return

    def walk(start: int, end: int):
        for atype, s, e in _iter_mp4_atoms(moov_data, start, end):
            if atype == b"mvhd" and e - s >= 24:
                ver = moov_data[s]
                if ver == 1 and e - s >= 32:
                    timescale = struct.unpack(">I", moov_data[s + 20:s + 24])[0]
                    dur = struct.unpack(">Q", moov_data[s + 24:s + 32])[0]
                else:
                    timescale = struct.unpack(">I", moov_data[s + 12:s + 16])[0]
                    dur = struct.unpack(">I", moov_data[s + 16:s + 20])[0]
                if timescale > 0 and dur > 0:
                    meta.duration = dur / float(timescale)
            elif atype in (b"udta", b"trak", b"mdia"):
                walk(s, e)
            elif atype == b"meta" and e - s > 4:
                walk(s + 4, e)
            elif atype == b"ilst":
                for itype, is_, ie in _iter_mp4_atoms(moov_data, s, e):
                    if itype == b"\xa9nam":
                        v = _parse_mp4_ilst_text(moov_data, is_, ie)
                        if v:
                            meta.title = v
                    elif itype in (b"\xa9ART", b"aART"):
                        v = _parse_mp4_ilst_text(moov_data, is_, ie)
                        if v and (itype == b"\xa9ART" or meta.artist == "Unknown Artist"):
                            meta.artist = v
                    elif itype == b"\xa9alb":
                        v = _parse_mp4_ilst_text(moov_data, is_, ie)
                        if v:
                            meta.album = v
                    elif itype == b"\xa9day":
                        v = _parse_mp4_ilst_text(moov_data, is_, ie)
                        if v:
                            meta.year = v[:4]
                    elif itype == b"\xa9gen":
                        v = _parse_mp4_ilst_text(moov_data, is_, ie)
                        if v:
                            meta.genre = v
                    elif itype == b"trkn":
                        for dtype, ds, de in _iter_mp4_atoms(moov_data, is_, ie):
                            if dtype == b"data" and de - ds >= 12:
                                meta.track_number = struct.unpack(">H", moov_data[ds + 10:ds + 12])[0]
                    elif itype == b"covr" and not meta.cover_path:
                        for dtype, ds, de in _iter_mp4_atoms(moov_data, is_, ie):
                            if dtype == b"data" and de - ds > 8:
                                meta.cover_path = _save_cover(moov_data[ds + 8:de])

    walk(0, len(moov_data))
    if meta.duration > 0 and meta.bitrate == 0:
        meta.bitrate = int((file_size * 8) / meta.duration / 1000)


def _parse_wav(path: Path, meta: TrackMetadata) -> None:
    with open(path, "rb") as f:
        hdr = f.read(12)
        if len(hdr) < 12 or hdr[:4] != b"RIFF" or hdr[8:12] != b"WAVE":
            return
        byte_rate = 0
        data_size = 0
        while True:
            ch = f.read(8)
            if len(ch) < 8:
                break
            cid = ch[:4]
            csize = struct.unpack("<I", ch[4:8])[0]
            if cid == b"fmt " and csize >= 16:
                fmt = f.read(csize)
                meta.sample_rate = struct.unpack("<I", fmt[4:8])[0]
                byte_rate = struct.unpack("<I", fmt[8:12])[0]
                meta.bitrate = (byte_rate * 8) // 1000
            elif cid == b"data":
                data_size = csize
                break
            else:
                f.seek(csize + (csize & 1), os.SEEK_CUR)
        if byte_rate > 0 and data_size > 0:
            meta.duration = data_size / float(byte_rate)


def extract_metadata(file_path: str) -> TrackMetadata:
    """Extract metadata from any supported audio file safely."""
    path = Path(file_path)
    ext = path.suffix.lower()
    guessed_title, guessed_artist = guess_from_filename(path)
    folder_name = path.parent.name or "Unknown Album"
    meta = TrackMetadata(
        title=guessed_title,
        artist=guessed_artist,
        album=folder_name if folder_name.lower() not in ("music", "downloads", "audio") else "Unknown Album",
        format=ext.lstrip(".").upper(),
    )
    try:
        if ext in (".mp3", ".mp2", ".mp1"):
            _parse_mp3(path, meta)
        elif ext == ".flac":
            _parse_flac(path, meta)
        elif ext in (".ogg", ".oga", ".opus", ".spx"):
            _parse_ogg(path, meta)
        elif ext in (".m4a", ".m4b", ".m4p", ".mp4", ".alac", ".aac"):
            _parse_mp4(path, meta)
        elif ext in (".wav",):
            _parse_wav(path, meta)
    except Exception:
        # Never crash library scan on a corrupt or weird file
        pass
    return meta
