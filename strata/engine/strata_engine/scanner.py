"""Incremental, move-aware library scanner. Read-only with respect to audio files."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator

from .db import Database
from .metadata import content_hash, is_supported, read_metadata

SKIP_DIRS = {".Trash", ".Trashes", ".Spotlight-V100", ".fseventsd", "$RECYCLE.BIN", "System Volume Information"}


@dataclass
class ScanStats:
    seen: int = 0
    added: int = 0
    updated: int = 0
    moved: int = 0
    unchanged: int = 0
    missing: int = 0
    errors: list[tuple[str, str]] = field(default_factory=list)


def iter_audio_files(root: Path) -> Iterator[Path]:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d not in SKIP_DIRS]
        for fn in filenames:
            p = Path(dirpath) / fn
            if is_supported(p):
                yield p


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def scan_roots(
    db: Database,
    root_ids: list[int] | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> ScanStats:
    roots = db.query("SELECT id, path FROM library_roots WHERE enabled=1")
    if root_ids is not None:
        roots = [r for r in roots if r["id"] in root_ids]
    stats = ScanStats()

    files: list[tuple[int, Path]] = []
    for r in roots:
        rp = Path(r["path"])
        if not rp.is_dir():
            stats.errors.append((r["path"], "library folder is not accessible"))
            continue
        files.extend((r["id"], p) for p in iter_audio_files(rp))
    total = len(files)
    seen_paths: set[str] = set()

    for i, (root_id, p) in enumerate(files):
        if should_stop and should_stop():
            break
        sp = str(p)
        seen_paths.add(sp)
        stats.seen += 1
        if progress and (i % 25 == 0 or i == total - 1):
            progress(i + 1, total, sp)
        try:
            st = p.stat()
            existing = db.one("SELECT id, file_size, mtime_ns, missing FROM tracks WHERE path=?", (sp,))
            if existing and existing["file_size"] == st.st_size and existing["mtime_ns"] == st.st_mtime_ns:
                if existing["missing"]:
                    db.execute("UPDATE tracks SET missing=0 WHERE id=?", (existing["id"],))
                stats.unchanged += 1
                continue
            h = content_hash(p, st.st_size)
            meta = read_metadata(p).as_row()
            if existing:
                _update_track(db, existing["id"], root_id, sp, st, h, meta, reset_analysis=True)
                stats.updated += 1
                continue
            # A file with the same identity whose old path is gone → it moved.
            for cand in db.query("SELECT id, path FROM tracks WHERE content_hash=?", (h,)):
                if not Path(cand["path"]).exists():
                    _update_track(db, cand["id"], root_id, sp, st, h, meta, reset_analysis=False)
                    stats.moved += 1
                    break
            else:
                cols = ["root_id", "path", "file_size", "mtime_ns", "content_hash", *meta.keys()]
                vals = [root_id, sp, st.st_size, st.st_mtime_ns, h, *meta.values()]
                db.execute(
                    f"INSERT INTO tracks ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals
                )
                stats.added += 1
        except (OSError, ValueError) as e:
            stats.errors.append((sp, str(e)))

    if not (should_stop and should_stop()):
        for r in roots:
            prefix = r["path"].rstrip(os.sep) + os.sep
            for t in db.query("SELECT id, path FROM tracks WHERE path LIKE ? AND missing=0", (prefix + "%",)):
                if t["path"] not in seen_paths and not Path(t["path"]).exists():
                    db.execute("UPDATE tracks SET missing=1 WHERE id=?", (t["id"],))
                    stats.missing += 1
            db.execute("UPDATE library_roots SET last_scan_at=? WHERE id=?", (_now(), r["id"]))
    if progress:
        progress(total, total, "")
    return stats


def _update_track(db: Database, track_id: int, root_id: int, path: str, st: os.stat_result, h: str,
                  meta: dict, reset_analysis: bool) -> None:
    sets = ["root_id=?", "path=?", "file_size=?", "mtime_ns=?", "content_hash=?", "missing=0", "updated_at=?"]
    vals: list = [root_id, path, st.st_size, st.st_mtime_ns, h, _now()]
    for k, v in meta.items():
        sets.append(f"{k}=?")
        vals.append(v)
    if reset_analysis:
        sets.append("analysis_status='pending'")
        sets.append("analysis_error=NULL")
    db.execute(f"UPDATE tracks SET {', '.join(sets)} WHERE id=?", (*vals, track_id))
