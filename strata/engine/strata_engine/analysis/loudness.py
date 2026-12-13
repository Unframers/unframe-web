"""Loudness per ITU-R BS.1770-4 / EBU R128 and EBU Tech 3342 (LRA).

K-weighting coefficients are computed for any sample rate with the bilinear
design used by libebur128. Verified against pyloudnorm in tests.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.signal import lfilter, resample_poly


def _k_weighting(sr: int) -> list[tuple[np.ndarray, np.ndarray]]:
    # Stage 1: high-shelf (head effects)
    f0, G, Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
    K = math.tan(math.pi * f0 / sr)
    Vh = 10 ** (G / 20)
    Vb = Vh**0.4996667741545416
    a0 = 1 + K / Q + K * K
    b1 = np.array([(Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0])
    a1 = np.array([1.0, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0])
    # Stage 2: RLB high-pass
    f0, Q = 38.13547087602444, 0.5003270373238773
    K = math.tan(math.pi * f0 / sr)
    d = 1 + K / Q + K * K
    b2 = np.array([1.0, -2.0, 1.0])
    a2 = np.array([1.0, 2 * (K * K - 1) / d, (1 - K / Q + K * K) / d])
    return [(b1, a1), (b2, a2)]


def _k_filter(stereo: np.ndarray, sr: int) -> np.ndarray:
    y = stereo.astype(np.float64)
    for b, a in _k_weighting(sr):
        y = lfilter(b, a, y, axis=0)
    return y


def _block_power(kw: np.ndarray, sr: int, block_s: float, hop_s: float) -> np.ndarray:
    """Mean-square per block, summed over channels (L/R weight 1.0)."""
    n = int(round(block_s * sr))
    hop = int(round(hop_s * sr))
    if kw.shape[0] < n:
        return np.empty(0)
    sq = (kw**2).sum(axis=1)
    cs = np.concatenate([[0.0], np.cumsum(sq)])
    starts = np.arange(0, kw.shape[0] - n + 1, hop)
    return (cs[starts + n] - cs[starts]) / n


def _lufs(p: np.ndarray | float) -> np.ndarray | float:
    return -0.691 + 10 * np.log10(np.maximum(p, 1e-20))


def integrated_loudness(kw: np.ndarray, sr: int) -> float:
    z = _block_power(kw, sr, 0.4, 0.1)
    if z.size == 0:
        return float("-inf")
    abs_gated = z[_lufs(z) > -70.0]
    if abs_gated.size == 0:
        return float("-inf")
    rel_thresh = _lufs(abs_gated.mean()) - 10.0
    gated = abs_gated[_lufs(abs_gated) > rel_thresh]
    return float(_lufs(gated.mean())) if gated.size else float("-inf")


def short_term_loudness(kw: np.ndarray, sr: int, hop_s: float = 1.0) -> np.ndarray:
    """3 s sliding-window loudness (LUFS) at ``hop_s`` resolution."""
    return np.asarray(_lufs(_block_power(kw, sr, 3.0, hop_s)))


def loudness_range(st: np.ndarray) -> float:
    """EBU Tech 3342 LRA from short-term loudness values."""
    st = st[st > -70.0]
    if st.size < 2:
        return 0.0
    rel = _lufs(np.mean(10 ** ((st + 0.691) / 10))) - 20.0
    st = st[st > rel]
    if st.size < 2:
        return 0.0
    lo, hi = np.percentile(st, [10, 95])
    return float(hi - lo)


def true_peak_dbtp(stereo: np.ndarray, chunk: int = 1 << 18) -> float:
    """4x oversampled peak (BS.1770-4 Annex 2 approximation), processed in chunks."""
    peak = 0.0
    pad = 64
    n = stereo.shape[0]
    for start in range(0, n, chunk):
        a, b = max(0, start - pad), min(n, start + chunk + pad)
        up = resample_poly(stereo[a:b], 4, 1, axis=0)
        peak = max(peak, float(np.max(np.abs(up))))
    return 20 * math.log10(max(peak, 1e-12))


def measure(stereo: np.ndarray, sr: int) -> dict:
    kw = _k_filter(stereo, sr)
    lufs = integrated_loudness(kw, sr)
    st = short_term_loudness(kw, sr, hop_s=1.0)
    lra = loudness_range(st)
    sample_peak = float(np.max(np.abs(stereo)))
    sp_db = 20 * math.log10(max(sample_peak, 1e-12))
    tp = max(true_peak_dbtp(stereo), sp_db)
    rms = float(np.sqrt(np.mean(stereo.astype(np.float64) ** 2)))
    crest = sp_db - 20 * math.log10(max(rms, 1e-12))
    return {
        "lufs_integrated": None if math.isinf(lufs) else round(lufs, 2),
        "loudness_range_lu": round(lra, 2),
        "sample_peak_dbfs": round(sp_db, 2),
        "true_peak_dbtp": round(tp, 2),
        "crest_factor_db": round(crest, 2),
        "plr_db": None if math.isinf(lufs) else round(tp - lufs, 2),
        "short_term": st,
    }
