"""Local HTTP API for the STRATA UI. Bound to 127.0.0.1 with a per-launch bearer token."""

from __future__ import annotations

import asyncio
import json
import secrets
import subprocess
import tempfile
from pathlib import Path
from typing import Any

import anyio
from fastapi import Body, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse

from . import __version__, compat, composer, export, store
from .analysis.pipeline import ANALYZER_VERSION, FEATURE_NAMES
from .analysis.profile import DIMENSIONS
from .db import Database
from .decode import ffmpeg_path
from .jobs import JobManager
from .similarity import SimilarityIndex

SETTINGS_DEFAULTS: dict[str, Any] = {
    "compat_weights": dict(compat.DEFAULT_WEIGHTS),
    "max_pitch_pct": compat.DEFAULT_MAX_PITCH_PCT,
    "tempo_fold_min": 86.0,
    "composer_objective": dict(composer.DEFAULT_OBJECTIVE),
    "auto_analyze": True,
    "play_ratio": 0.7,
}

TAURI_ORIGINS = ["tauri://localhost", "http://tauri.localhost", "https://tauri.localhost"]
DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173", "http://127.0.0.1:4173"]


def _prune_cache(folder: Path, keep: int) -> None:
    files = sorted(folder.glob("*.flac"), key=lambda f: f.stat().st_mtime, reverse=True)
    for f in files[keep:]:
        f.unlink(missing_ok=True)


def create_app(db: Database, token: str, jobs: JobManager | None = None, dev: bool = False,
               port_ref: dict[str, int] | None = None) -> FastAPI:
    app = FastAPI(title="STRATA engine", version=__version__, docs_url="/api/docs" if dev else None, redoc_url=None)
    jobs = jobs or JobManager(db)
    index = SimilarityIndex(db)
    port_ref = port_ref if port_ref is not None else {}
    app.state.db, app.state.jobs, app.state.index = db, jobs, index

    app.add_middleware(
        CORSMiddleware,
        allow_origins=TAURI_ORIGINS + (DEV_ORIGINS if dev else []),
        allow_methods=["*"], allow_headers=["*"], expose_headers=["Content-Disposition"],
    )

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        host = (request.headers.get("host") or "").split(":")[0]
        if host not in ("127.0.0.1", "localhost", "testserver"):
            return JSONResponse({"detail": "forbidden host"}, status_code=403)
        if request.url.path.startswith("/api/") and request.url.path not in ("/api/health",):
            auth = request.headers.get("authorization", "")
            supplied = auth[7:] if auth.lower().startswith("bearer ") else request.query_params.get("token", "")
            if not secrets.compare_digest(supplied, token):
                return JSONResponse({"detail": "unauthorised"}, status_code=401)
        return await call_next(request)

    def settings() -> dict[str, Any]:
        return {k: db.get_setting(k, v) for k, v in SETTINGS_DEFAULTS.items()}

    def get_track_or_404(track_id: int) -> dict[str, Any]:
        t = store.track_detail(db, track_id)
        if not t:
            raise HTTPException(404, "track not found")
        return t

    # ---- meta ------------------------------------------------------------------------
    @app.get("/api/health")
    def health():
        return {"ok": True, "version": __version__, "analyzer": ANALYZER_VERSION}

    @app.get("/api/stats")
    def stats():
        c = db.one("""SELECT COUNT(*) AS tracks,
                      SUM(analysis_status='done') AS analysed, SUM(analysis_status='error') AS errors,
                      SUM(analysis_status IN ('pending','queued','running')) AS pending,
                      SUM(missing) AS missing, SUM(duration_s) AS total_duration_s FROM tracks""")
        rows = store.list_tracks(db, "t.missing=0 AND t.analysis_status='done'")
        bpm_hist: dict[int, int] = {}
        keys: dict[str, int] = {}
        energy_hist = [0] * 10
        genres: dict[str, int] = {}
        for t in rows:
            if t["bpm"]:
                b = int(t["bpm"]["value"] // 2 * 2)
                bpm_hist[b] = bpm_hist.get(b, 0) + 1
            if t["key"]:
                keys[t["key"]["camelot"]] = keys.get(t["key"]["camelot"], 0) + 1
            e = (t["profile"].get("energy") or {}).get("value")
            if e is not None:
                energy_hist[min(9, int(e * 10))] += 1
            if t["genre"]:
                genres[t["genre"]] = genres.get(t["genre"], 0) + 1
        return {
            **{k: (v or 0) for k, v in c.items()},
            "roots": db.scalar("SELECT COUNT(*) FROM library_roots"),
            "sets": db.scalar("SELECT COUNT(*) FROM sets"),
            "overrides": db.scalar("SELECT COUNT(DISTINCT track_id) FROM overrides"),
            "bpm_histogram": sorted(([k, v] for k, v in bpm_hist.items())),
            "key_distribution": keys,
            "energy_histogram": energy_hist,
            "top_genres": sorted(genres.items(), key=lambda kv: -kv[1])[:10],
            "recent_jobs": db.query("SELECT * FROM jobs ORDER BY id DESC LIMIT 5"),
        }

    # ---- library roots ---------------------------------------------------------------
    @app.get("/api/roots")
    def roots():
        return db.query("SELECT r.*, (SELECT COUNT(*) FROM tracks t WHERE t.root_id=r.id) AS track_count "
                        "FROM library_roots r ORDER BY path")

    @app.post("/api/roots")
    def add_root(body: dict = Body(...)):
        p = Path(str(body.get("path", ""))).expanduser()
        if not p.is_absolute() or not p.is_dir():
            raise HTTPException(400, "Path must be an existing absolute folder")
        p = p.resolve()
        for r in db.query("SELECT path FROM library_roots"):
            rp = Path(r["path"])
            if p == rp or rp in p.parents:
                raise HTTPException(409, f"Already covered by library folder {rp}")
        cur = db.execute("INSERT INTO library_roots(path) VALUES (?)", (str(p),))
        return {"id": cur.lastrowid, "path": str(p)}

    @app.delete("/api/roots/{root_id}")
    def remove_root(root_id: int, purge: bool = False):
        """Removes the folder from STRATA. Files are never touched. purge=true also forgets its tracks."""
        r = db.one("SELECT * FROM library_roots WHERE id=?", (root_id,))
        if not r:
            raise HTTPException(404)
        if purge:
            db.execute("DELETE FROM tracks WHERE root_id=?", (root_id,))
        db.execute("DELETE FROM library_roots WHERE id=?", (root_id,))
        return {"ok": True}

    # ---- jobs ------------------------------------------------------------------------
    @app.post("/api/jobs/scan")
    def start_scan(body: dict = Body(default={})):
        try:
            jid = jobs.start(scan=True, analyze=bool(body.get("analyze", settings()["auto_analyze"])))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        return {"job_id": jid}

    @app.post("/api/jobs/analyze")
    def start_analyze(body: dict = Body(default={})):
        try:
            jid = jobs.start(scan=False, analyze=True, track_ids=body.get("track_ids"))
        except RuntimeError as e:
            raise HTTPException(409, str(e))
        return {"job_id": jid}

    @app.post("/api/jobs/{action}")
    def job_action(action: str):
        if action == "pause":
            jobs.pause()
        elif action == "resume":
            jobs.resume()
        elif action == "cancel":
            jobs.cancel()
        else:
            raise HTTPException(404)
        return jobs.snapshot()[1]

    @app.get("/api/jobs/current")
    def job_current():
        return {**jobs.snapshot()[1], "busy": jobs.busy}

    @app.get("/api/jobs/{job_id}/errors")
    def job_errors(job_id: int):
        return db.query("SELECT * FROM job_errors WHERE job_id=? ORDER BY id LIMIT 1000", (job_id,))

    @app.get("/api/events")
    async def events(request: Request):
        async def gen():
            version, state = jobs.snapshot()
            yield f"data: {json.dumps({**state, 'busy': jobs.busy})}\n\n"
            while not await request.is_disconnected():
                new_version, state = await anyio.to_thread.run_sync(jobs.wait_change, version, 10.0)
                if new_version == version:
                    yield ": keepalive\n\n"
                    continue
                version = new_version
                yield f"data: {json.dumps({**state, 'busy': jobs.busy})}\n\n"
                await asyncio.sleep(0.1)  # coalesce bursts: ≤10 updates/s
        return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    # ---- tracks ------------------------------------------------------------------------
    EFFECTIVE_BPM = ("COALESCE(CAST((SELECT value_json FROM overrides o WHERE o.track_id=t.id AND o.field='bpm') AS REAL), a.bpm)")
    SORTS = {
        "artist": "t.artist COLLATE NOCASE {d}, t.title COLLATE NOCASE",
        "title": "t.title COLLATE NOCASE {d}",
        "bpm": EFFECTIVE_BPM + " {d}",
        "key": "CAST(a.key_camelot AS INTEGER) {d}, a.key_camelot {d}",
        "energy": "(SELECT COALESCE(CAST((SELECT value_json FROM overrides o WHERE o.track_id=t.id AND o.field='profile.energy') AS REAL), p.value) FROM profiles p WHERE p.track_id=t.id AND p.dimension='energy') {d}",
        "duration": "t.duration_s {d}",
        "added": "t.id {d}",
        "lufs": "a.lufs_integrated {d}",
    }

    def track_filter(q: str | None, status: str | None, bpm_min: float | None, bpm_max: float | None,
                     camelot: str | None, include_missing: bool) -> tuple[str, list[Any]]:
        where, params = [], []
        if not include_missing:
            where.append("t.missing=0")
        if q:
            for term in q.split():
                where.append("(t.title LIKE ? OR t.artist LIKE ? OR t.album LIKE ? OR t.genre LIKE ? OR t.label LIKE ?)")
                params += [f"%{term}%"] * 5
        if status:
            where.append("t.analysis_status=?")
            params.append(status)
        if bpm_min is not None:
            where.append(f"{EFFECTIVE_BPM} >= ?")
            params.append(bpm_min)
        if bpm_max is not None:
            where.append(f"{EFFECTIVE_BPM} <= ?")
            params.append(bpm_max)
        if camelot:
            where.append("COALESCE(json_extract((SELECT value_json FROM overrides o WHERE o.track_id=t.id AND o.field='key'), '$.camelot'), a.key_camelot)=?")
            params.append(camelot.upper())
        return " AND ".join(where), params

    @app.get("/api/tracks")
    def tracks(q: str | None = None, status: str | None = None, bpm_min: float | None = None,
               bpm_max: float | None = None, camelot: str | None = None, sort: str = "artist",
               dir: str = "asc", limit: int = Query(500, le=5000), offset: int = 0, include_missing: bool = False):
        where, params = track_filter(q, status, bpm_min, bpm_max, camelot, include_missing)
        order = SORTS.get(sort, SORTS["artist"]).format(d="DESC" if dir == "desc" else "ASC")
        total = db.scalar(f"SELECT COUNT(*) FROM tracks t LEFT JOIN analysis a ON a.track_id=t.id {('WHERE ' + where) if where else ''}", params)
        return {"total": total, "items": store.list_tracks(db, where, tuple(params), order, limit, offset)}

    @app.get("/api/tracks/{track_id}")
    def track(track_id: int):
        return get_track_or_404(track_id)

    @app.patch("/api/tracks/{track_id}/overrides")
    def patch_overrides(track_id: int, body: dict = Body(...)):
        get_track_or_404(track_id)
        try:
            store.set_overrides(db, track_id, body)
        except (ValueError, TypeError) as e:
            raise HTTPException(422, str(e))
        return get_track_or_404(track_id)

    @app.get("/api/tracks/{track_id}/waveform")
    def waveform(track_id: int):
        w = db.one("SELECT * FROM waveforms WHERE track_id=?", (track_id,))
        if not w:
            raise HTTPException(404, "not analysed yet")
        import numpy as np

        peaks = np.frombuffer(w["peaks"], dtype=np.int8).astype(np.float32) / 127.0
        bands = np.frombuffer(w["bands"], dtype=np.uint8).reshape(-1, 3)
        return {"points_per_s": w["points_per_s"],
                "peaks": [round(float(x), 3) for x in peaks],
                "bands": bands.T.tolist()}

    preview_dir = Path(db.path).parent / "preview-cache" if db.path != ":memory:" else Path(tempfile.gettempdir()) / "strata-preview"

    @app.get("/api/tracks/{track_id}/audio")
    def audio(track_id: int, transcode: bool = False):
        t = db.one("SELECT t.path, t.format, r.path AS root, r.enabled FROM tracks t "
                   "LEFT JOIN library_roots r ON r.id=t.root_id WHERE t.id=?", (track_id,))
        if not t or not t["root"] or not t["enabled"]:
            raise HTTPException(404)
        p = Path(t["path"])
        if Path(t["root"]) not in p.parents or not p.is_file():
            raise HTTPException(404)
        if transcode:
            # Web engines differ in codec support (Chromium/WebView2 cannot play ALAC or AIFF).
            # Transcode once to a cached FLAC preview; the original file is only read.
            preview_dir.mkdir(parents=True, exist_ok=True)
            st = p.stat()
            out = preview_dir / f"{track_id}-{st.st_size}-{st.st_mtime_ns}.flac"
            if not out.exists():
                tmp = out.with_suffix(".part.flac")
                r = subprocess.run([ffmpeg_path(), "-nostdin", "-v", "error", "-y", "-i", str(p), "-vn", "-c:a", "flac",
                                    "-compression_level", "0", str(tmp)], capture_output=True, timeout=300)
                if r.returncode != 0:
                    tmp.unlink(missing_ok=True)
                    raise HTTPException(500, "transcode failed")
                tmp.replace(out)
                _prune_cache(preview_dir, keep=40)
            return FileResponse(out, media_type="audio/flac")
        media = {"flac": "audio/flac", "wav": "audio/wav", "aiff": "audio/aiff", "mp3": "audio/mpeg",
                 "aac": "audio/mp4", "alac": "audio/mp4"}.get(t["format"], "application/octet-stream")
        return FileResponse(p, media_type=media)

    @app.get("/api/tracks/{track_id}/similar")
    def similar(track_id: int, limit: int = Query(25, le=200)):
        base = get_track_or_404(track_id)
        nb = index.neighbours(track_id, limit)
        if not nb:
            return {"items": [], "method": "handcrafted-features-v0"}
        ids = [i for i, _ in nb]
        by_id = {t["id"]: t for t in store.list_tracks(db, f"t.id IN ({','.join('?' * len(ids))})", tuple(ids))}
        s = settings()
        items = []
        for tid, sim in nb:
            t = by_id.get(tid)
            if t:
                items.append({"track": t, "similarity": round(sim, 4),
                              "compat": compat.score(base, t, sim, s["compat_weights"], s["max_pitch_pct"])})
        return {"items": items, "method": "handcrafted-features-v0", "features": FEATURE_NAMES}

    @app.get("/api/compat")
    def compat_pair(a: int, b: int):
        ta, tb = get_track_or_404(a), get_track_or_404(b)
        s = settings()
        sim = index.similarity(a, b)
        return {"a": ta, "b": tb, "similarity": sim,
                "a_to_b": compat.score(ta, tb, sim, s["compat_weights"], s["max_pitch_pct"]),
                "b_to_a": compat.score(tb, ta, sim, s["compat_weights"], s["max_pitch_pct"])}

    # ---- settings ----------------------------------------------------------------------
    @app.get("/api/settings")
    def get_settings():
        return settings()

    @app.put("/api/settings")
    def put_settings(body: dict = Body(...)):
        for k, v in body.items():
            if k not in SETTINGS_DEFAULTS:
                raise HTTPException(422, f"unknown setting {k}")
            if isinstance(SETTINGS_DEFAULTS[k], dict):
                if not isinstance(v, dict) or set(v) - set(SETTINGS_DEFAULTS[k]):
                    raise HTTPException(422, f"invalid {k}")
                if any(not isinstance(x, (int, float)) or x < 0 for x in v.values()):
                    raise HTTPException(422, f"{k} values must be non-negative numbers")
                v = {**SETTINGS_DEFAULTS[k], **v}
            db.set_setting(k, v)
        return settings()

    # ---- composer ----------------------------------------------------------------------
    def load_pool(pool: dict[str, Any]) -> list[dict[str, Any]]:
        where = ["t.missing=0", "t.analysis_status='done'"]
        params: list[Any] = []
        if pool.get("track_ids"):
            ids = [int(i) for i in pool["track_ids"]]
            where.append(f"t.id IN ({','.join('?' * len(ids))})")
            params += ids
        if pool.get("genres"):
            g = [str(x) for x in pool["genres"]]
            where.append(f"t.genre IN ({','.join('?' * len(g))})")
            params += g
        tracks = store.list_tracks(db, " AND ".join(where), tuple(params))
        lo, hi = pool.get("bpm_min"), pool.get("bpm_max")
        if lo or hi:
            tracks = [t for t in tracks if t["bpm"] and (not lo or t["bpm"]["value"] >= lo) and (not hi or t["bpm"]["value"] <= hi)]
        excl = set(pool.get("exclude_ids") or [])
        return [t for t in tracks if t["id"] not in excl]

    def compose_params(body: dict[str, Any]) -> composer.ComposeParams:
        s = settings()
        d = {"weights": s["compat_weights"], "objective": s["composer_objective"],
             "max_pitch_pct": s["max_pitch_pct"], "play_ratio": s["play_ratio"], **(body.get("params") or {})}
        try:
            return composer.ComposeParams.from_dict(d)
        except (ValueError, TypeError) as e:
            raise HTTPException(422, str(e))

    def with_tracks(result: dict[str, Any], pool: list[dict[str, Any]]) -> dict[str, Any]:
        by_id = {t["id"]: t for t in pool}
        for it in result["items"]:
            it["track"] = by_id[it["track_id"]]
        result["pool_size"] = len(pool)
        return result

    @app.post("/api/composer/generate")
    def generate(body: dict = Body(...)):
        p = compose_params(body)
        pool = load_pool(body.get("pool") or {})
        locked_ids = {lk["track_id"] for lk in p.locked}
        if locked_ids - {t["id"] for t in pool}:
            pool += store.list_tracks(db, f"t.id IN ({','.join('?' * len(locked_ids))})", tuple(locked_ids))
            pool = list({t["id"]: t for t in pool}.values())
        if len(pool) < 2:
            raise HTTPException(422, "Need at least two analysed tracks in the pool")
        sim = index.matrix_for([t["id"] for t in pool])
        try:
            return with_tracks(composer.compose(pool, sim, p), pool)
        except ValueError as e:
            raise HTTPException(422, str(e))

    @app.post("/api/composer/regenerate")
    def regenerate(body: dict = Body(...)):
        p = compose_params(body)
        current = [int(i) for i in body.get("current") or []]
        pool = load_pool(body.get("pool") or {})
        have = {t["id"] for t in pool}
        extra = [i for i in current if i not in have]
        if extra:
            pool += store.list_tracks(db, f"t.id IN ({','.join('?' * len(extra))})", tuple(extra))
        sim = index.matrix_for([t["id"] for t in pool])
        try:
            res = composer.regenerate_section(pool, sim, p, current, int(body["start"]), int(body["end"]))
        except (ValueError, KeyError) as e:
            raise HTTPException(422, str(e))
        return with_tracks(res, pool)

    @app.post("/api/composer/evaluate")
    def evaluate(body: dict = Body(...)):
        """Score an arbitrary (e.g. manually reordered) sequence."""
        ids = [int(i) for i in body.get("track_ids") or []]
        tracks_ = store.list_tracks(db, f"t.id IN ({','.join('?' * len(ids))})", tuple(ids)) if ids else []
        by_id = {t["id"]: t for t in tracks_}
        s = settings()
        out = []
        for pos, tid in enumerate(ids):
            t = by_id.get(tid)
            if not t:
                raise HTTPException(404, f"track {tid} not found")
            item: dict[str, Any] = {"position": pos, "track_id": tid, "track": t}
            if pos > 0:
                prev = by_id[ids[pos - 1]]
                item["transition"] = compat.score(prev, t, index.similarity(prev["id"], tid), s["compat_weights"], s["max_pitch_pct"])
            out.append(item)
        return {"items": out}

    # ---- saved sets ----------------------------------------------------------------------
    def save_items(set_id: int, items: list[dict[str, Any]]) -> None:
        with db.tx() as c:
            c.execute("DELETE FROM set_items WHERE set_id=?", (set_id,))
            for pos, it in enumerate(items):
                c.execute("INSERT INTO set_items(set_id, position, track_id, locked, note) VALUES (?,?,?,?,?)",
                          (set_id, pos, int(it["track_id"]), int(bool(it.get("locked"))), str(it.get("note") or "")[:500]))
            c.execute("UPDATE sets SET updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (set_id,))

    def set_detail(set_id: int) -> dict[str, Any]:
        s = db.one("SELECT * FROM sets WHERE id=?", (set_id,))
        if not s:
            raise HTTPException(404, "set not found")
        s["params"] = json.loads(s.pop("params_json"))
        rows = db.query("SELECT * FROM set_items WHERE set_id=? ORDER BY position", (set_id,))
        ev = evaluate({"track_ids": [r["track_id"] for r in rows]})["items"] if rows else []
        for r, e in zip(rows, ev):
            e["locked"], e["note"] = bool(r["locked"]), r["note"]
        s["items"] = ev
        return s

    @app.get("/api/sets")
    def list_sets():
        return db.query("""SELECT s.id, s.name, s.notes, s.created_at, s.updated_at,
                           COUNT(i.track_id) AS track_count, COALESCE(SUM(t.duration_s),0) AS total_duration_s
                           FROM sets s LEFT JOIN set_items i ON i.set_id=s.id LEFT JOIN tracks t ON t.id=i.track_id
                           GROUP BY s.id ORDER BY s.updated_at DESC""")

    @app.post("/api/sets")
    def create_set(body: dict = Body(...)):
        name = str(body.get("name") or "").strip() or "Untitled set"
        cur = db.execute("INSERT INTO sets(name, notes, params_json) VALUES (?,?,?)",
                         (name[:200], str(body.get("notes") or ""), json.dumps(body.get("params") or {})))
        save_items(int(cur.lastrowid), body.get("items") or [])
        return set_detail(int(cur.lastrowid))

    @app.get("/api/sets/{set_id}")
    def get_set(set_id: int):
        return set_detail(set_id)

    @app.put("/api/sets/{set_id}")
    def update_set(set_id: int, body: dict = Body(...)):
        set_detail(set_id)
        if "name" in body or "notes" in body or "params" in body:
            cur = db.one("SELECT * FROM sets WHERE id=?", (set_id,))
            db.execute("UPDATE sets SET name=?, notes=?, params_json=? WHERE id=?",
                       (str(body.get("name", cur["name"]))[:200], str(body.get("notes", cur["notes"])),
                        json.dumps(body.get("params", json.loads(cur["params_json"]))), set_id))
        if "items" in body:
            save_items(set_id, body["items"])
        return set_detail(set_id)

    @app.delete("/api/sets/{set_id}")
    def delete_set(set_id: int):
        db.execute("DELETE FROM sets WHERE id=?", (set_id,))
        return {"ok": True}

    @app.get("/api/sets/{set_id}/export")
    def export_set(set_id: int, format: str = "m3u8"):
        s = set_detail(set_id)
        safe = "".join(ch if ch.isalnum() or ch in " -_" else "_" for ch in s["name"]).strip() or "set"
        if format == "m3u8":
            body = export.to_m3u8(s["name"], [it["track"] for it in s["items"]])
            return Response(body, media_type="audio/x-mpegurl; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{safe}.m3u8"'})
        if format == "csv":
            body = export.to_csv(s["items"])
            return Response("﻿" + body, media_type="text/csv; charset=utf-8",
                            headers={"Content-Disposition": f'attachment; filename="{safe}.csv"'})
        raise HTTPException(422, "format must be m3u8 or csv")

    @app.get("/", include_in_schema=False)
    def root():
        return PlainTextResponse("STRATA engine")

    app.state.dimensions = DIMENSIONS
    return app
