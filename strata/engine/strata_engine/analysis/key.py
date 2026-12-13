"""Global key estimation by template matching on a harmonic chromagram.

Profiles: Krumhansl–Kessler (1982) probe-tone ratings and Temperley (1999)
revised profiles. The correlation used is the mean of the two Pearson
correlations, which is more robust than either alone on sparse, bass-heavy
electronic material. Known limitation: relative major/minor confusion, and
atonal/percussive tracks have no meaningful key — reported via low confidence.
"""

from __future__ import annotations

import re

import numpy as np

PITCHES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]

KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
TEMPERLEY_MAJOR = np.array([5.0, 2.0, 3.5, 2.0, 4.5, 4.0, 2.0, 4.5, 2.0, 3.5, 1.5, 4.0])
TEMPERLEY_MINOR = np.array([5.0, 2.0, 3.5, 4.5, 2.0, 4.0, 2.0, 4.5, 3.5, 2.0, 1.5, 4.0])


def camelot(pc: int, mode: str) -> str:
    if mode == "minor":
        return f"{(7 * pc + 4) % 12 + 1}A"
    return f"{(7 * pc + 7) % 12 + 1}B"


def camelot_to_key(code: str) -> tuple[int, str] | None:
    m = re.fullmatch(r"\s*(\d{1,2})\s*([ABab])\s*", code)
    if not m:
        return None
    n, letter = int(m.group(1)), m.group(2).upper()
    if not 1 <= n <= 12:
        return None
    mode = "minor" if letter == "A" else "major"
    for pc in range(12):
        if camelot(pc, mode) == f"{n}{letter}":
            return pc, mode
    return None


_NAME_RE = re.compile(r"^\s*([A-Ga-g])\s*([#b♯♭]?)\s*(m|min|minor|maj|major|M)?\s*$")
_BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def parse_key(text: str | None) -> tuple[int, str] | None:
    """Parse 'Am', 'A minor', 'F#', 'Bbmaj', '8A' into (pitch class, mode)."""
    if not text:
        return None
    cam = camelot_to_key(text)
    if cam:
        return cam
    m = _NAME_RE.match(text)
    if not m:
        return None
    pc = _BASE[m.group(1).upper()]
    acc = m.group(2)
    if acc in ("#", "♯"):
        pc += 1
    elif acc in ("b", "♭"):
        pc -= 1
    q = m.group(3) or ""
    mode = "minor" if q in ("m", "min", "minor") else "major"
    return pc % 12, mode


def key_name(pc: int, mode: str) -> str:
    return f"{PITCHES[pc]} {mode}"


def _corr_all(chroma_vec: np.ndarray, major: np.ndarray, minor: np.ndarray) -> np.ndarray:
    """Pearson correlation with the 24 rotated profiles. Index = mode*12 + tonic."""
    out = np.empty(24)
    x = chroma_vec - chroma_vec.mean()
    for mode_i, prof in enumerate((major, minor)):
        for pc in range(12):
            p = np.roll(prof, pc)
            p = p - p.mean()
            out[mode_i * 12 + pc] = float(np.dot(x, p) / (np.linalg.norm(x) * np.linalg.norm(p) + 1e-12))
    return out


def estimate_key(chroma: np.ndarray, weights: np.ndarray | None = None) -> dict:
    """``chroma``: (12, frames). ``weights``: per-frame energy weights."""
    if chroma.size == 0:
        return {"key_tonic": None, "key_mode": None, "key_camelot": None, "key_confidence": 0.0, "key_runner_up": None}
    if weights is None:
        weights = np.ones(chroma.shape[1])
    w = np.asarray(weights, dtype=np.float64)
    w = w / (w.sum() + 1e-12)
    vec = chroma @ w
    if vec.max() <= 0 or np.allclose(vec, vec.mean()):
        return {"key_tonic": None, "key_mode": None, "key_camelot": None, "key_confidence": 0.0, "key_runner_up": None}
    r = (_corr_all(vec, KK_MAJOR, KK_MINOR) + _corr_all(vec, TEMPERLEY_MAJOR, TEMPERLEY_MINOR)) / 2
    order = np.argsort(r)[::-1]
    b, s = int(order[0]), int(order[1])
    mode = "major" if b < 12 else "minor"
    pc = b % 12
    r1, r2 = float(r[b]), float(r[s])
    # margin term: separation from the runner-up; fit term: absolute template fit.
    confidence = float(np.clip((r1 - r2) / 0.15, 0, 1) * np.clip((r1 - 0.3) / 0.5, 0, 1))
    return {
        "key_tonic": PITCHES[pc],
        "key_mode": mode,
        "key_camelot": camelot(pc, mode),
        "key_confidence": round(confidence, 3),
        "key_runner_up": key_name(s % 12, "major" if s < 12 else "minor"),
        "key_correlation": round(r1, 4),
        "chroma_profile": [round(float(v), 4) for v in vec / (vec.max() + 1e-12)],
    }
