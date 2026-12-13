"""Playlist export: extended M3U (UTF-8, .m3u8) and CSV.

M3U8 uses absolute paths so DJ software (rekordbox: File → Import → Playlist;
Traktor; Serato) can resolve the files without guessing a base directory.
Import behaviour differs by vendor and version; see docs/ROADMAP.md (M5) for
the verification plan before claiming "integration".
"""

from __future__ import annotations

import csv
import io
from typing import Any

CSV_FIELDS = ["position", "artist", "title", "bpm", "bpm_origin", "key", "camelot", "key_origin", "energy",
              "duration_s", "transition_score", "genre", "path"]


def _line(s: str | None) -> str:
    return (s or "").replace("\r", " ").replace("\n", " ")


def to_m3u8(name: str, tracks: list[dict[str, Any]]) -> str:
    out = ["#EXTM3U", f"#PLAYLIST:{_line(name)}"]
    for t in tracks:
        dur = int(round(t.get("duration_s") or -1))
        label = " - ".join(x for x in (_line(t.get("artist")), _line(t.get("title"))) if x)
        out.append(f"#EXTINF:{dur},{label}")
        out.append(t["path"])
    return "\n".join(out) + "\n"


def to_csv(items: list[dict[str, Any]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
    w.writeheader()
    for pos, it in enumerate(items, 1):
        t = it["track"]
        bpm, key = t.get("bpm") or {}, t.get("key") or {}
        energy = ((t.get("profile") or {}).get("energy") or {}).get("value")
        w.writerow({
            "position": pos, "artist": t.get("artist") or "", "title": t.get("title") or "",
            "bpm": bpm.get("value") or "", "bpm_origin": bpm.get("origin") or "",
            "key": f"{key['tonic']} {key['mode']}" if key else "", "camelot": key.get("camelot") or "",
            "key_origin": key.get("origin") or "", "energy": "" if energy is None else f"{energy:.2f}",
            "duration_s": f"{t['duration_s']:.1f}" if t.get("duration_s") else "",
            "transition_score": (it.get("transition") or {}).get("score") or "",
            "genre": t.get("genre") or "", "path": t["path"],
        })
    return buf.getvalue()
