"""Tempo, beat phase and pulse descriptors from an onset-strength envelope.

Method (see docs/ANALYSIS_METHODS.md §Tempo):
1. Spectral-flux onset envelope (librosa, log-mel, 256-sample hop @ 22.05 kHz).
2. Global autocorrelation of the mean-removed envelope.
3. Comb score over a 0.01 BPM grid: Σ_k ac(k·L(bpm)) for k = 1..4, linearly
   interpolated at fractional lags.
4. Fold into the configured one-octave range (default 86–172 BPM) to resolve
   the half/double-time ambiguity that dominates four-on-the-floor music.
5. Refine with a long comb (k = 1..64 beats ≈ 16 bars) ±1.5 % around the
   coarse estimate at 0.002 BPM resolution; long-range periodicity is what
   gives DJ-grade precision on electronic music with a fixed grid.
6. Confidence = 1 − (best competing non-octave peak / best peak).
"""

from __future__ import annotations

import numpy as np


def autocorr(x: np.ndarray, max_lag: int) -> np.ndarray:
    x = x - x.mean()
    n = 1 << int(np.ceil(np.log2(2 * len(x))))
    f = np.fft.rfft(x, n)
    ac = np.fft.irfft(f * np.conj(f), n)[: max_lag + 1]
    return ac / ac[0] if ac[0] > 0 else ac


def _interp(ac: np.ndarray, lags: np.ndarray) -> np.ndarray:
    return np.interp(lags, np.arange(len(ac)), ac, right=0.0)


def comb_scores(ac: np.ndarray, bpms: np.ndarray, fps: float, ks: np.ndarray) -> np.ndarray:
    lags = (60.0 * fps / bpms)[:, None] * ks[None, :]
    return _interp(ac, lags).mean(axis=1)


def _fold(bpm: float, lo: float) -> float:
    hi = 2 * lo
    while bpm < lo:
        bpm *= 2
    while bpm >= hi:
        bpm /= 2
    return bpm


def _related(a: float, b: float, tol: float = 0.03) -> bool:
    for r in (1.0, 2.0, 0.5, 1.5, 2 / 3, 3.0, 1 / 3, 4.0, 0.25):
        if abs(a / (b * r) - 1) < tol:
            return True
    return False


def estimate_tempo(env: np.ndarray, fps: float, fold_min: float = 86.0) -> dict:
    if env.size < fps * 8 or not np.any(env > 0):
        return {"bpm": None, "bpm_raw": None, "confidence": 0.0, "reason": "insufficient rhythmic content"}

    max_lag = int(min(len(env) - 1, 64 * 60 * fps / 60.0 + 8))  # 64 beats at 60 BPM
    ac = autocorr(env.astype(np.float64), max_lag)

    grid = np.arange(60.0, 200.0, 0.01)
    s = comb_scores(ac, grid, fps, np.arange(1, 5, dtype=np.float64))
    best_i = int(np.argmax(s))
    best_raw, best_s = float(grid[best_i]), float(s[best_i])

    # competing peak that is not octave/triplet related
    order = np.argsort(s)[::-1]
    competitor = 0.0
    for i in order[:4000]:
        if not _related(float(grid[i]), best_raw):
            competitor = float(s[i])
            break
    confidence = float(np.clip(1.0 - max(competitor, 0.0) / best_s, 0.0, 1.0)) if best_s > 0 else 0.0

    coarse = _fold(best_raw, fold_min)
    fine_grid = np.arange(coarse * 0.985, coarse * 1.015, 0.002)
    n_beats = int(max(4, min(64, (len(ac) - 2) * coarse / (60 * fps))))
    fs = comb_scores(ac, fine_grid, fps, np.arange(1, n_beats + 1, dtype=np.float64))
    refined = float(fine_grid[int(np.argmax(fs))])

    snapped = round(refined)
    bpm = float(snapped) if abs(refined - snapped) < 0.08 else round(refined, 2)
    return {"bpm": bpm, "bpm_raw": round(refined, 3), "confidence": round(confidence, 3)}


def beat_phase(env: np.ndarray, fps: float, bpm: float) -> dict:
    """Phase of the beat grid and on/off-beat emphasis."""
    period = 60.0 * fps / bpm
    t = np.arange(len(env), dtype=np.float64)
    phases = np.arange(0.0, period, 0.25)
    k = np.arange(0, int((len(env) - period) / period))
    if k.size < 4:
        return {"beat_offset_s": None, "offbeat_ratio": None, "sixteenth_ratio": None}
    idx = k[None, :] * period + phases[:, None]
    scores = np.interp(idx, t, env).mean(axis=1)
    phi = float(phases[int(np.argmax(scores))])
    on = np.interp(k * period + phi, t, env).mean()
    off = np.interp(k * period + phi + period / 2, t, env).mean()
    six = np.interp(np.concatenate([k * period + phi + period / 4, k * period + phi + 3 * period / 4]), t, env).mean()
    on = max(on, 1e-9)
    return {
        "beat_offset_s": round(phi / fps, 4),
        "offbeat_ratio": round(float(off / on), 4),
        "sixteenth_ratio": round(float(six / on), 4),
    }


def tempo_stability(env: np.ndarray, fps: float, bpm: float, win_s: float = 30.0, hop_s: float = 15.0) -> float | None:
    """Fraction of active 30 s windows whose local tempo agrees (±1 %, octave-folded) with ``bpm``."""
    win, hop = int(win_s * fps), int(hop_s * fps)
    if len(env) < win:
        return None
    level = np.median(env)
    agree = total = 0
    grid = np.arange(bpm * 0.92, bpm * 1.08, 0.02)
    ks = np.arange(1, 9, dtype=np.float64)
    for start in range(0, len(env) - win + 1, hop):
        seg = env[start : start + win]
        if seg.mean() < 0.5 * level:  # breakdown / silence: no rhythmic evidence either way
            continue
        ac = autocorr(seg.astype(np.float64), int(9 * 60 * fps / grid.min()) + 2)
        local = float(grid[int(np.argmax(comb_scores(ac, grid, fps, ks)))])
        total += 1
        agree += abs(local / bpm - 1) < 0.01
    return round(agree / total, 3) if total else None


def pulse_clarity(env: np.ndarray, fps: float, bpm: float) -> float:
    """Normalised autocorrelation at the beat lag (0..1): how unambiguous the pulse is."""
    lag = 60.0 * fps / bpm
    ac = autocorr(env.astype(np.float64), int(lag * 2) + 2)
    return float(np.clip(np.interp(lag, np.arange(len(ac)), ac), 0.0, 1.0))
