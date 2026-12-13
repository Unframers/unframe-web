"""Persistence of analysis results and assembly of 'effective' track views.

Effective value = user override if present, otherwise measured/estimated value.
Every value in a track view carries its provenance so the UI can render the
difference between measured, estimated and user-corrected data.
"""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from .analysis import key as key_mod
from .analysis.profile import DIMENSIONS
from .db import Database

ANALYSIS_SCALARS = [
    "analyzer_version", "elapsed_ms", "decoded_duration_s", "bpm", "bpm_raw", "bpm_confidence",
    "bpm_stability", "beat_offset_s", "key_tonic", "key_mode", "key_camelot", "key_confidence",
    "key_runner_up", "lufs_integrated", "loudness_range_lu", "sample_peak_dbfs", "true_peak_dbtp",
    "crest_factor_db", "plr_db", "feature_vector", "feature_schema",
]


def store_analysis(db: Database, track_id: int, res: dict[str, Any]) -> None:
    row = {k: res.get(k) for k in ANALYSIS_SCALARS}
    row["spectral_json"] = json.dumps(res["spectral"])
    row["rhythm_json"] = json.dumps(res["rhythm"])
    row["structure_json"] = json.dumps(res["structure"])
    cols = ["track_id", *row.keys()]
    with db.tx() as c:
        c.execute(
            f"INSERT OR REPLACE INTO analysis ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
            [track_id, *row.values()],
        )
        wf = res["waveform"]
        c.execute(
            "INSERT OR REPLACE INTO waveforms(track_id, points_per_s, peaks, bands) VALUES (?,?,?,?)",
            (track_id, wf["points_per_s"], wf["peaks"], wf["bands"]),
        )
        c.execute("DELETE FROM profiles WHERE track_id=?", (track_id,))
        for dim, p in res["profile"].items():
            c.execute(
                "INSERT INTO profiles(track_id, dimension, value, confidence, source, explanation) VALUES (?,?,?,?,?,?)",
                (track_id, dim, p["value"], p["confidence"], p["source"], json.dumps(p["explanation"])),
            )
        c.execute(
            "UPDATE tracks SET analysis_status='done', analysis_error=NULL, "
            "duration_s=COALESCE(duration_s, ?) WHERE id=?",
            (res["decoded_duration_s"], track_id),
        )


# --- overrides -------------------------------------------------------------------

EDITABLE_FIELDS = {"bpm", "key", "genre", "vocal_preference_tag"} | {f"profile.{d}" for d in DIMENSIONS}


def validate_override(field: str, value: Any) -> Any:
    if field not in EDITABLE_FIELDS:
        raise ValueError(f"Field '{field}' is not editable")
    if value is None:
        return None
    if field == "bpm":
        v = float(value)
        if not 40 <= v <= 250:
            raise ValueError("BPM must be between 40 and 250")
        return round(v, 2)
    if field == "key":
        parsed = key_mod.parse_key(str(value))
        if not parsed:
            raise ValueError("Unrecognised key; use e.g. 'A minor', 'Am', 'F#', or Camelot '8A'")
        pc, mode = parsed
        return {"tonic": key_mod.PITCHES[pc], "mode": mode, "camelot": key_mod.camelot(pc, mode)}
    if field.startswith("profile."):
        v = float(value)
        if not 0 <= v <= 1:
            raise ValueError("Profile values are 0..1")
        return round(v, 3)
    return str(value)[:200]


def set_overrides(db: Database, track_id: int, changes: dict[str, Any]) -> None:
    clean = {f: validate_override(f, v) for f, v in changes.items()}
    with db.tx() as c:
        for f, v in clean.items():
            if v is None:
                c.execute("DELETE FROM overrides WHERE track_id=? AND field=?", (track_id, f))
            else:
                c.execute(
                    "INSERT INTO overrides(track_id, field, value_json) VALUES (?,?,?) "
                    "ON CONFLICT(track_id, field) DO UPDATE SET value_json=excluded.value_json, "
                    "updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')",
                    (track_id, f, json.dumps(v)),
                )


# --- views ----------------------------------------------------------------------

TRACK_LIST_SQL = """
SELECT t.id, t.path, t.title, t.artist, t.album, t.genre, t.label, t.year, t.format, t.duration_s,
       t.analysis_status, t.analysis_error, t.missing, t.tag_bpm, t.tag_key,
       a.bpm AS m_bpm, a.bpm_confidence, a.key_tonic, a.key_mode, a.key_camelot, a.key_confidence,
       a.lufs_integrated,
       (SELECT value_json FROM overrides o WHERE o.track_id=t.id AND o.field='bpm') AS o_bpm,
       (SELECT value_json FROM overrides o WHERE o.track_id=t.id AND o.field='key') AS o_key,
       (SELECT value_json FROM overrides o WHERE o.track_id=t.id AND o.field='genre') AS o_genre
FROM tracks t LEFT JOIN analysis a ON a.track_id = t.id
"""


def _profiles_for(db: Database, ids: list[int]) -> dict[int, dict[str, dict[str, Any]]]:
    out: dict[int, dict[str, dict[str, Any]]] = {i: {} for i in ids}
    if not ids:
        return out
    marks = ",".join("?" * len(ids))
    for r in db.query(f"SELECT * FROM profiles WHERE track_id IN ({marks})", ids):
        out[r["track_id"]][r["dimension"]] = {
            "estimate": r["value"], "confidence": r["confidence"], "source": r["source"],
            "explanation": json.loads(r["explanation"]),
        }
    for r in db.query(f"SELECT track_id, field, value_json FROM overrides WHERE track_id IN ({marks}) AND field LIKE 'profile.%'", ids):
        dim = r["field"].split(".", 1)[1]
        out[r["track_id"]].setdefault(dim, {"estimate": None, "confidence": 0.0, "source": None, "explanation": {}})
        out[r["track_id"]][dim]["override"] = json.loads(r["value_json"])
    for tid in ids:
        for dim in DIMENSIONS:
            p = out[tid].get(dim)
            if p is None:
                continue
            ov = p.get("override")
            p["value"] = ov if ov is not None else p["estimate"]
            p["origin"] = "user" if ov is not None else ("estimated" if p["estimate"] is not None else "unknown")
    return out


def summarize(row: dict[str, Any], profiles: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    o_bpm = json.loads(row["o_bpm"]) if row.get("o_bpm") else None
    o_key = json.loads(row["o_key"]) if row.get("o_key") else None
    o_genre = json.loads(row["o_genre"]) if row.get("o_genre") else None
    if o_key:
        key = {"tonic": o_key["tonic"], "mode": o_key["mode"], "camelot": o_key["camelot"], "origin": "user", "confidence": None}
    elif row.get("key_tonic"):
        key = {"tonic": row["key_tonic"], "mode": row["key_mode"], "camelot": row["key_camelot"],
               "origin": "measured", "confidence": row["key_confidence"]}
    else:
        key = None
    bpm = ({"value": o_bpm, "origin": "user", "confidence": None} if o_bpm is not None else
           {"value": row["m_bpm"], "origin": "measured", "confidence": row["bpm_confidence"]} if row.get("m_bpm") else None)
    return {
        "id": row["id"], "path": row["path"], "title": row["title"], "artist": row["artist"],
        "album": row["album"], "genre": o_genre or row["genre"], "label": row["label"], "year": row["year"],
        "format": row["format"], "duration_s": row["duration_s"], "missing": bool(row["missing"]),
        "analysis_status": row["analysis_status"], "analysis_error": row["analysis_error"],
        "tag_bpm": row["tag_bpm"], "tag_key": row["tag_key"],
        "bpm": bpm, "key": key, "lufs": row.get("lufs_integrated"),
        "profile": {d: {"value": p["value"], "origin": p["origin"], "confidence": p["confidence"]}
                    for d, p in (profiles or {}).items()},
    }


def list_tracks(db: Database, where: str = "", params: tuple = (), order: str = "t.artist COLLATE NOCASE, t.title COLLATE NOCASE",
                limit: int = 100000, offset: int = 0) -> list[dict[str, Any]]:
    rows = db.query(f"{TRACK_LIST_SQL} {('WHERE ' + where) if where else ''} ORDER BY {order} LIMIT ? OFFSET ?",
                    (*params, limit, offset))
    profs = _profiles_for(db, [r["id"] for r in rows])
    return [summarize(r, profs[r["id"]]) for r in rows]


def track_detail(db: Database, track_id: int) -> dict[str, Any] | None:
    rows = db.query(f"{TRACK_LIST_SQL} WHERE t.id=?", (track_id,))
    if not rows:
        return None
    profs = _profiles_for(db, [track_id])[track_id]
    out = summarize(rows[0], profs)
    out["profile"] = profs
    t = db.one("SELECT * FROM tracks WHERE id=?", (track_id,))
    out["file"] = {k: t[k] for k in ("path", "format", "codec", "sample_rate", "bit_depth", "bitrate_kbps",
                                     "channels", "file_size", "duration_s", "album_artist", "comment")}
    a = db.one("SELECT * FROM analysis WHERE track_id=?", (track_id,))
    if a:
        a.pop("feature_vector", None)
        for k in ("spectral_json", "rhythm_json", "structure_json"):
            a[k.replace("_json", "")] = json.loads(a.pop(k))
        out["analysis"] = a
    else:
        out["analysis"] = None
    out["overrides"] = {r["field"]: json.loads(r["value_json"]) for r in
                        db.query("SELECT field, value_json FROM overrides WHERE track_id=?", (track_id,))}
    return out


def feature_matrix(db: Database) -> tuple[np.ndarray, np.ndarray]:
    rows = db.query("SELECT a.track_id, a.feature_vector FROM analysis a JOIN tracks t ON t.id=a.track_id "
                    "WHERE t.missing=0 ORDER BY a.track_id")
    if not rows:
        return np.empty(0, dtype=np.int64), np.empty((0, 0), dtype=np.float32)
    ids = np.array([r["track_id"] for r in rows], dtype=np.int64)
    mat = np.stack([np.frombuffer(r["feature_vector"], dtype="<f4") for r in rows]).astype(np.float32)
    return ids, mat
