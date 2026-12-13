"""Track similarity (v0): cosine similarity on library-standardised feature vectors.

Features are z-scored across the current library so that each descriptor
contributes on a comparable scale; descriptor groups are then weighted so the
26 MFCC statistics do not drown out rhythm and loudness. Brute force is fine
up to ~100k tracks (one matrix-vector product).
"""

from __future__ import annotations

import threading

import numpy as np

from .analysis.pipeline import FEATURE_NAMES
from .db import Database
from .store import feature_matrix

GROUP_WEIGHTS = {
    "mfcc_mean": 1.0, "mfcc_std": 0.6, "contrast": 0.8, "band": 1.2, "log": 0.8,
    "percussive_ratio": 1.5, "onset_rate": 1.2, "offbeat_ratio": 1.2, "sixteenth_ratio": 1.0,
    "pulse_clarity": 1.0, "repetition": 0.8, "lufs": 0.6, "lra": 0.6,
}


def _weights() -> np.ndarray:
    w = []
    for name in FEATURE_NAMES:
        for prefix, gw in GROUP_WEIGHTS.items():
            if name.startswith(prefix):
                count = sum(1 for n in FEATURE_NAMES if n.startswith(prefix))
                w.append(gw / np.sqrt(count))  # each group's total influence ~ gw
                break
        else:
            w.append(1.0)
    return np.asarray(w, dtype=np.float32)


class SimilarityIndex:
    def __init__(self, db: Database):
        self.db = db
        self._lock = threading.Lock()
        self._stamp: tuple | None = None
        self.ids = np.empty(0, dtype=np.int64)
        self.unit = np.empty((0, 0), dtype=np.float32)
        self._row: dict[int, int] = {}

    def _current_stamp(self) -> tuple:
        r = self.db.one("SELECT COUNT(*) AS n, MAX(analyzed_at) AS m FROM analysis")
        missing = self.db.scalar("SELECT COUNT(*) FROM tracks WHERE missing=1")
        return (r["n"], r["m"], missing)

    def refresh(self) -> None:
        with self._lock:
            stamp = self._current_stamp()
            if stamp == self._stamp:
                return
            ids, mat = feature_matrix(self.db)
            if len(ids) == 0:
                self.ids, self.unit, self._row = ids, mat, {}
            else:
                mu, sd = mat.mean(axis=0), mat.std(axis=0) + 1e-6
                z = (mat - mu) / sd * _weights()
                self.unit = z / (np.linalg.norm(z, axis=1, keepdims=True) + 1e-9)
                self.ids = ids
                self._row = {int(t): i for i, t in enumerate(ids)}
            self._stamp = stamp

    def similarity(self, a: int, b: int) -> float | None:
        self.refresh()
        ia, ib = self._row.get(a), self._row.get(b)
        if ia is None or ib is None:
            return None
        return float(self.unit[ia] @ self.unit[ib])

    def neighbours(self, track_id: int, limit: int = 25) -> list[tuple[int, float]]:
        self.refresh()
        i = self._row.get(track_id)
        if i is None:
            return []
        sims = self.unit @ self.unit[i]
        sims[i] = -np.inf
        top = np.argsort(sims)[::-1][:limit]
        return [(int(self.ids[j]), float(sims[j])) for j in top if np.isfinite(sims[j])]

    def matrix_for(self, track_ids: list[int]) -> np.ndarray:
        """Pairwise cosine similarity for a subset (composer pool)."""
        self.refresh()
        rows = [self._row.get(t) for t in track_ids]
        out = np.zeros((len(track_ids), len(track_ids)), dtype=np.float32)
        valid = [k for k, r in enumerate(rows) if r is not None]
        if valid:
            sub = self.unit[[rows[k] for k in valid]]
            out[np.ix_(valid, valid)] = sub @ sub.T
        return out
