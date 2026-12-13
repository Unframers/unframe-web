"""Read-only metadata extraction (tinytag, MIT licensed).

Files are opened read-only. Tag values are normalised but never written back.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from tinytag import TinyTag

# extension -> container format family. m4a is resolved to aac|alac by codec sniffing.
EXTENSIONS: dict[str, str] = {
    ".flac": "flac",
    ".wav": "wav",
    ".wave": "wav",
    ".aif": "aiff",
    ".aiff": "aiff",
    ".aifc": "aiff",
    ".mp3": "mp3",
    ".m4a": "m4a",
    ".mp4": "m4a",
    ".aac": "aac",
    ".alac": "alac",
}

HASH_CHUNK = 256 * 1024


def is_supported(path: Path) -> bool:
    return path.suffix.lower() in EXTENSIONS and not path.name.startswith("._")


def content_hash(path: Path, size: int | None = None) -> str:
    """Fast identity hash: blake2b(size || first 256 KiB || last 256 KiB).

    Not a cryptographic integrity check of the whole file; it identifies the same
    audio file after a move/rename at the cost of two small reads.
    """
    size = os.path.getsize(path) if size is None else size
    h = hashlib.blake2b(digest_size=16)
    h.update(size.to_bytes(8, "little"))
    with open(path, "rb") as f:
        h.update(f.read(HASH_CHUNK))
        if size > 2 * HASH_CHUNK:
            f.seek(size - HASH_CHUNK)
            h.update(f.read(HASH_CHUNK))
    return h.hexdigest()


def _sniff_mp4_codec(path: Path) -> str | None:
    """Find the audio sample entry fourcc in the 'stsd' atom (moov may be at either end)."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        blobs = [f.read(1 << 20)]
        if size > 1 << 20:
            f.seek(max(0, size - (1 << 20)))
            blobs.append(f.read(1 << 20))
    for blob in blobs:
        i = blob.find(b"stsd")
        if i >= 0:
            window = blob[i : i + 64]
            if b"alac" in window:
                return "alac"
            if b"mp4a" in window:
                return "aac"
    return None


def _aiff_text_chunks(path: Path) -> dict[str, str]:
    """Native AIFF text chunks (NAME, AUTH, ANNO, (c) ), used when no ID3 chunk exists."""
    out: dict[str, str] = {}
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[:4] != b"FORM" or head[8:12] not in (b"AIFF", b"AIFC"):
            return out
        for _ in range(64):  # bounded walk
            hdr = f.read(8)
            if len(hdr) < 8:
                break
            cid, size = hdr[:4], int.from_bytes(hdr[4:], "big")
            if cid in (b"NAME", b"AUTH", b"ANNO") and size < 4096:
                out[cid.decode()] = f.read(size).decode("latin-1", "replace").rstrip("\x00 ")
                f.seek(size % 2, 1)
            else:
                f.seek(size + size % 2, 1)
    return out


def _first(v: Any) -> Any:
    if isinstance(v, list):
        return v[0] if v else None
    return v


def _clean(v: Any) -> str | None:
    v = _first(v)
    if v is None:
        return None
    s = str(v).replace("\x00", "").strip()
    return s or None


def _to_float(v: Any) -> float | None:
    s = _clean(v)
    if not s:
        return None
    try:
        f = float(s.replace(",", "."))
    except ValueError:
        return None
    return f if 30 <= f <= 300 else None


def _to_year(v: Any) -> int | None:
    s = _clean(v)
    if not s:
        return None
    m = re.match(r"(\d{4})", s)
    return int(m.group(1)) if m else None


@dataclass
class FileMetadata:
    format: str
    codec: str | None
    sample_rate: int | None
    bit_depth: int | None
    bitrate_kbps: float | None
    channels: int | None
    duration_s: float | None
    title: str | None
    artist: str | None
    album: str | None
    album_artist: str | None
    genre: str | None
    label: str | None
    year: int | None
    comment: str | None
    tag_bpm: float | None
    tag_key: str | None

    def as_row(self) -> dict[str, Any]:
        return asdict(self)


def read_metadata(path: Path) -> FileMetadata:
    fmt = EXTENSIONS[path.suffix.lower()]
    codec: str | None = {"flac": "flac", "wav": "pcm", "aiff": "pcm", "mp3": "mp3"}.get(fmt)
    if fmt == "m4a":
        codec = _sniff_mp4_codec(path)
        fmt = codec or "aac"
    elif fmt in ("aac", "alac"):
        codec = fmt

    try:
        tag = TinyTag.get(str(path), duration=True, image=False)
    except Exception:  # unreadable tags must not prevent analysis
        tag = None

    other: dict[str, Any] = dict(getattr(tag, "other", {}) or {}) if tag else {}

    def g(name: str) -> Any:
        return getattr(tag, name, None) if tag else None

    if fmt == "aiff" and not g("artist"):
        native = _aiff_text_chunks(path)
        other.setdefault("_aiff", native)
    native = other.pop("_aiff", {}) if fmt == "aiff" else {}
    title = _clean(g("title")) or _clean(native.get("NAME")) or path.stem
    return FileMetadata(
        format=fmt,
        codec=codec,
        sample_rate=int(g("samplerate")) if g("samplerate") else None,
        bit_depth=int(g("bitdepth")) if g("bitdepth") else None,
        bitrate_kbps=float(g("bitrate")) if g("bitrate") else None,
        channels=int(g("channels")) if g("channels") else None,
        duration_s=float(g("duration")) if g("duration") else None,
        title=title,
        artist=_clean(g("artist")) or _clean(native.get("AUTH")),
        album=_clean(g("album")),
        album_artist=_clean(g("albumartist")),
        genre=_clean(g("genre")),
        label=_clean(other.get("publisher") or other.get("label") or other.get("organization")),
        year=_to_year(g("year")),
        comment=_clean(g("comment")) or _clean(native.get("ANNO")),
        tag_bpm=_to_float(other.get("bpm")),
        tag_key=_clean(other.get("initial_key") or other.get("key")),
    )
