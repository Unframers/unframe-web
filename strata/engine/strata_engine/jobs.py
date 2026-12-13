"""Background job manager: scan → analyse, with pause/resume/cancel and crash recovery.

Analysis runs in a process pool (CPU-bound DSP, GIL-free). Results are written by
the coordinating thread, so SQLite only ever sees one writer.
"""

from __future__ import annotations

import json
import multiprocessing as mp
import os
import threading
import time
import traceback
from concurrent.futures import FIRST_COMPLETED, Future, ProcessPoolExecutor, wait
from typing import Any

from .analysis.pipeline import ANALYZER_VERSION
from .db import Database
from .scanner import scan_roots
from .store import store_analysis


def _work(path: str, fold_min: float) -> tuple[bool, Any]:
    try:
        from .analysis.pipeline import analyze_file

        return True, analyze_file(path, fold_min_bpm=fold_min)
    except Exception as e:  # report, never crash the pool
        return False, f"{type(e).__name__}: {e}"


def _worker_init() -> None:
    # One BLAS/numba thread per worker process: parallelism comes from the pool.
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMBA_NUM_THREADS"):
        os.environ[var] = "1"


def default_workers() -> int:
    return max(1, min(6, (os.cpu_count() or 2) - 1))


class JobManager:
    def __init__(self, db: Database, workers: int | None = None):
        self.db = db
        self.workers = workers or default_workers()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._pause = threading.Event()
        self._cancel = threading.Event()
        self._state: dict[str, Any] = {"job": None, "current": None}
        self._version = 0
        self._cond = threading.Condition()
        self.recover()

    # -- state broadcast (SSE) ---------------------------------------------------
    def _emit(self, **changes: Any) -> None:
        with self._cond:
            self._state.update(changes)
            self._version += 1
            self._cond.notify_all()

    def snapshot(self) -> tuple[int, dict[str, Any]]:
        with self._cond:
            return self._version, json.loads(json.dumps(self._state))

    def wait_change(self, version: int, timeout: float) -> tuple[int, dict[str, Any]]:
        with self._cond:
            self._cond.wait_for(lambda: self._version != version, timeout=timeout)
        return self.snapshot()

    # -- lifecycle ---------------------------------------------------------------
    def recover(self) -> None:
        """Reset interrupted work after a crash or forced quit."""
        self.db.execute("UPDATE tracks SET analysis_status='pending' WHERE analysis_status IN ('queued','running')")
        self.db.execute("UPDATE jobs SET status='cancelled', finished_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'), "
                        "error='interrupted (engine restarted)' WHERE status IN ('running','paused')")

    @property
    def busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, scan: bool = True, analyze: bool = True, track_ids: list[int] | None = None) -> int:
        with self._lock:
            if self.busy:
                raise RuntimeError("A job is already running")
            self._pause.clear()
            self._cancel.clear()
            kind = "scan" if scan else "analyze"
            cur = self.db.execute("INSERT INTO jobs(kind, status, params_json) VALUES (?, 'running', ?)",
                                  (kind, json.dumps({"analyze": analyze, "track_ids": track_ids})))
            job_id = int(cur.lastrowid)
            self._thread = threading.Thread(target=self._run, args=(job_id, scan, analyze, track_ids),
                                            name=f"job-{job_id}", daemon=True)
            self._thread.start()
            return job_id

    def pause(self) -> None:
        if self.busy:
            self._pause.set()
            self._set_status("paused")

    def resume(self) -> None:
        if self.busy:
            self._pause.clear()
            self._set_status("running")

    def cancel(self) -> None:
        self._cancel.set()
        self._pause.clear()

    def join(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def _set_status(self, status: str) -> None:
        job = self._state.get("job")
        if job:
            self.db.execute("UPDATE jobs SET status=? WHERE id=?", (status, job["id"]))
            self._emit(job={**job, "status": status})

    # -- work ----------------------------------------------------------------------
    def _run(self, job_id: int, scan: bool, analyze: bool, track_ids: list[int] | None) -> None:
        job = {"id": job_id, "phase": "scan" if scan else "analyze", "status": "running",
               "total": 0, "done": 0, "failed": 0, "started": time.time()}
        self._emit(job=job, current=None)
        try:
            if scan:
                def prog(done: int, total: int, path: str) -> None:
                    job.update(total=total, done=done)
                    self._emit(job=dict(job), current=path)

                stats = scan_roots(self.db, progress=prog, should_stop=self._cancel.is_set)
                job["scan"] = {k: v for k, v in stats.__dict__.items() if k != "errors"}
                for path, msg in stats.errors[:500]:
                    self.db.execute("INSERT INTO job_errors(job_id, path, message) VALUES (?,?,?)", (job_id, path, msg))
            if analyze and not self._cancel.is_set():
                self._analyze(job_id, job, track_ids)
            final = "cancelled" if self._cancel.is_set() else "done"
        except Exception as e:  # pragma: no cover - defensive
            traceback.print_exc()
            final = "failed"
            self.db.execute("UPDATE jobs SET error=? WHERE id=?", (str(e), job_id))
        self.db.execute("UPDATE tracks SET analysis_status='pending' WHERE analysis_status IN ('queued','running')")
        self.db.execute("UPDATE jobs SET status=?, total=?, done=?, failed=?, "
                        "finished_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?",
                        (final, job["total"], job["done"], job["failed"], job_id))
        job["status"] = final
        self._emit(job=dict(job), current=None)

    def _analyze(self, job_id: int, job: dict[str, Any], track_ids: list[int] | None) -> None:
        if track_ids:
            marks = ",".join("?" * len(track_ids))
            self.db.execute(f"UPDATE tracks SET analysis_status='pending' WHERE id IN ({marks})", track_ids)
        # stale analyser output is re-queued, user overrides are untouched
        self.db.execute("UPDATE tracks SET analysis_status='pending' WHERE analysis_status='done' AND id IN "
                        "(SELECT track_id FROM analysis WHERE analyzer_version != ?)", (ANALYZER_VERSION,))
        todo = self.db.query("SELECT id, path FROM tracks WHERE analysis_status IN ('pending') AND missing=0 ORDER BY id")
        if track_ids:
            wanted = set(track_ids)
            todo = [t for t in todo if t["id"] in wanted]
        job.update(phase="analyze", total=len(todo), done=0, failed=0)
        self._emit(job=dict(job))
        if not todo:
            return
        ids = [t["id"] for t in todo]
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            self.db.execute(f"UPDATE tracks SET analysis_status='queued' WHERE id IN ({','.join('?' * len(chunk))})", chunk)

        fold_min = float(self.db.get_setting("tempo_fold_min", 86.0))
        ctx = mp.get_context("spawn")
        pending = list(reversed(todo))
        inflight: dict[Future, dict[str, Any]] = {}
        with ProcessPoolExecutor(max_workers=self.workers, mp_context=ctx, initializer=_worker_init) as pool:
            while pending or inflight:
                if self._cancel.is_set():
                    for f in inflight:
                        f.cancel()
                    break
                while pending and len(inflight) < self.workers * 2 and not self._pause.is_set():
                    t = pending.pop()
                    self.db.execute("UPDATE tracks SET analysis_status='running' WHERE id=?", (t["id"],))
                    inflight[pool.submit(_work, t["path"], fold_min)] = t
                if not inflight:
                    time.sleep(0.1)  # paused with nothing in flight
                    continue
                done, _ = wait(list(inflight), timeout=0.25, return_when=FIRST_COMPLETED)
                for f in done:
                    t = inflight.pop(f)
                    try:
                        ok, payload = f.result()
                    except Exception as e:  # worker died (e.g. OOM)
                        ok, payload = False, f"worker crashed: {e}"
                    if ok:
                        try:
                            store_analysis(self.db, t["id"], payload)
                        except Exception as e:
                            ok, payload = False, f"store failed: {e}"
                    if not ok:
                        job["failed"] += 1
                        self.db.execute("UPDATE tracks SET analysis_status='error', analysis_error=? WHERE id=?",
                                        (str(payload)[:500], t["id"]))
                        self.db.execute("INSERT INTO job_errors(job_id, track_id, path, message) VALUES (?,?,?,?)",
                                        (job_id, t["id"], t["path"], str(payload)[:500]))
                    job["done"] += 1
                    self._emit(job=dict(job), current=t["path"])
