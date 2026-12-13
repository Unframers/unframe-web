"""Heuristic perceptual profile, v0.

THESE ARE ESTIMATES, NOT MEASUREMENTS. Each dimension is a documented linear
combination of measured descriptors, clipped to 0..1. The ranges below are
initial engineering choices, *not* fitted to listener ratings. They exist so the
DJ has a starting point to correct; corrections are stored as overrides and are
the intended calibration data for profile v1 (see docs/ROADMAP.md, M4).

Confidence values are deliberately modest and fixed per dimension, scaled down
further when an input it depends on (tempo, key) itself has low confidence.
Dimensions that cannot be estimated from available features return value=None.
"""

from __future__ import annotations

import math
from typing import Any

SOURCE = "heuristic-v0"
DIMENSIONS = ["energy", "drive", "darkness", "emotion", "groove", "percussion", "hypnosis", "vocal"]


def lin(x: float | None, lo: float, hi: float) -> float | None:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return max(0.0, min(1.0, (x - lo) / (hi - lo)))


def _combine(parts: list[tuple[str, float | None, float]]) -> tuple[float | None, list[dict[str, Any]]]:
    """Weighted mean over available parts; returns value and explanation."""
    avail = [(n, v, w) for n, v, w in parts if v is not None]
    if not avail:
        return None, []
    wsum = sum(w for _, _, w in avail)
    value = sum(v * w for _, v, w in avail) / wsum
    expl = [{"input": n, "normalised": round(v, 3), "weight": round(w / wsum, 3)} for n, v, w in avail]
    return round(value, 3), expl


def estimate(a: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """``a``: flat dict of measured features (see pipeline.analyze_audio)."""
    sp, rh, st = a["spectral"], a["rhythm"], a["structure"]
    bpm_conf = a.get("bpm_confidence") or 0.0
    key_conf = a.get("key_confidence") or 0.0
    hf = (sp.get("band_highmid") or 0) + (sp.get("band_high") or 0)
    log_centroid = math.log(sp["centroid_hz"]) if sp.get("centroid_hz") else None
    is_minor = None if a.get("key_mode") is None else (1.0 if a["key_mode"] == "minor" else 0.0)

    out: dict[str, dict[str, Any]] = {}

    def put(dim: str, parts, conf: float, note: str):
        v, expl = _combine(parts)
        out[dim] = {
            "value": v,
            "confidence": round(conf if v is not None else 0.0, 3),
            "source": SOURCE,
            "explanation": {"method": note, "inputs": expl},
        }

    put("energy", [
        ("integrated loudness (LUFS, -16..-6)", lin(a.get("lufs_integrated"), -16, -6), 0.4),
        ("onset rate (/s, 1..6)", lin(rh.get("onset_rate"), 1, 6), 0.3),
        ("high-frequency energy share (0.02..0.25)", lin(hf, 0.02, 0.25), 0.3),
    ], 0.5, "loudness, event density and brightness")

    put("drive", [
        ("tempo (BPM, 115..140)", lin(a.get("bpm"), 115, 140), 0.35),
        ("kick pulse clarity (0..1)", rh.get("low_pulse_clarity"), 0.35),
        ("overall pulse clarity (0..1)", rh.get("pulse_clarity"), 0.3),
    ], 0.45 * (0.5 + 0.5 * bpm_conf), "tempo and strength of the low-frequency pulse")

    put("darkness", [
        ("inverse spectral centroid (800..3500 Hz, log)",
         None if log_centroid is None else 1 - lin(log_centroid, math.log(800), math.log(3500)), 0.5),
        ("inverse high-frequency share", None if hf is None else 1 - lin(hf, 0.02, 0.25), 0.3),
        ("minor mode (weighted by key confidence)", None if is_minor is None else 0.5 + (is_minor - 0.5) * key_conf, 0.2),
    ], 0.4, "timbral darkness; weakly informed by mode")

    put("emotion", [
        ("major mode (weighted by key confidence)", None if is_minor is None else 0.5 + ((1 - is_minor) - 0.5) * key_conf, 0.5),
        ("brightness (spectral centroid)", None if log_centroid is None else lin(log_centroid, math.log(800), math.log(3500)), 0.5),
    ], 0.2, "0 = melancholic/tense, 1 = euphoric/uplifting. Weak proxy: no affect model in v0")

    put("groove", [
        ("off-beat emphasis (0.3..1.0)", lin(rh.get("offbeat_ratio"), 0.3, 1.0), 0.5),
        ("16th-note activity (0.2..0.8)", lin(rh.get("sixteenth_ratio"), 0.2, 0.8), 0.5),
    ], 0.3 * (0.5 + 0.5 * bpm_conf), "syncopation relative to the detected beat grid")

    put("percussion", [
        ("percussive energy share (HPSS, 0.2..0.8)", lin(rh.get("percussive_ratio"), 0.2, 0.8), 1.0),
    ], 0.55, "share of energy in the percussive component")

    put("hypnosis", [
        ("bar-to-bar repetition (0..1)", st.get("repetition"), 0.5),
        ("harmonic stasis (inverse chroma change)", None if st.get("harmonic_change") is None else 1 - lin(st["harmonic_change"], 0.05, 0.35), 0.3),
        ("narrow loudness range (LRA 3..12 LU, inverted)", None if a.get("loudness_range_lu") is None else 1 - lin(a["loudness_range_lu"], 3, 12), 0.2),
    ], 0.35, "repetition and lack of change over time")

    out["vocal"] = {
        "value": None,
        "confidence": 0.0,
        "source": SOURCE,
        "explanation": {
            "method": "not estimated",
            "reason": "Vocal intensity requires a vocal-detection model (roadmap M3). "
                      "Set it manually; your value is used by the composer.",
            "inputs": [],
        },
    }
    return out
