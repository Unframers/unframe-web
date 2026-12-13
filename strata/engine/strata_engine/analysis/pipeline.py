"""Per-track analysis pipeline. Runs inside worker processes; pure function of the file."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import numpy as np

from ..decode import decode
from . import key as key_mod
from . import loudness, profile, tempo

ANALYZER_VERSION = "0.1.0"
FEATURE_SCHEMA = "hc-v1"
SR = 22050
HOP = 512          # spectral frames: 43.07 /s
ONSET_HOP = 256    # onset envelope: 86.13 /s
N_FFT = 2048

FEATURE_NAMES: list[str] = (
    [f"mfcc_mean_{i}" for i in range(13)]
    + [f"mfcc_std_{i}" for i in range(13)]
    + [f"contrast_{i}" for i in range(7)]
    + ["band_sub", "band_bass", "band_lowmid", "band_highmid", "band_high"]
    + ["log_centroid", "log_rolloff", "log_flatness", "log_bandwidth"]
    + ["percussive_ratio", "onset_rate", "offbeat_ratio", "sixteenth_ratio", "pulse_clarity", "repetition"]
    + ["lufs", "lra"]
)


def _lazy_librosa():
    import librosa  # imported in workers only; slow import (numba)

    return librosa


def _bands(power: np.ndarray, freqs: np.ndarray) -> dict[str, float]:
    edges = {"band_sub": (0, 60), "band_bass": (60, 250), "band_lowmid": (250, 2000),
             "band_highmid": (2000, 6000), "band_high": (6000, 1e9)}
    total = power.sum() + 1e-12
    return {k: round(float(power[(freqs >= lo) & (freqs < hi)].sum() / total), 5) for k, (lo, hi) in edges.items()}


def _segments_below(st: np.ndarray, threshold: float, min_len: int) -> list[list[float]]:
    out, start = [], None
    for i, v in enumerate(np.append(st, np.inf)):
        if v < threshold and start is None:
            start = i
        elif v >= threshold and start is not None:
            if i - start >= min_len:
                out.append([float(start), float(i)])
            start = None
    return out


def analyze_audio(stereo: np.ndarray, sr_in: int, fold_min_bpm: float = 86.0) -> dict[str, Any]:
    librosa = _lazy_librosa()
    t0 = time.perf_counter()
    duration = stereo.shape[0] / sr_in

    # ---- loudness on the full-band stereo signal --------------------------
    loud = loudness.measure(stereo, sr_in)
    st_loud = loud.pop("short_term")  # 1 s hop, 3 s window

    mono = librosa.resample(stereo.mean(axis=1), orig_sr=sr_in, target_sr=SR, res_type="soxr_hq").astype(np.float32)

    # ---- tempo & rhythm ----------------------------------------------------
    fps = SR / ONSET_HOP
    env = librosa.onset.onset_strength(y=mono, sr=SR, hop_length=ONSET_HOP)
    env_low = librosa.onset.onset_strength(y=mono, sr=SR, hop_length=ONSET_HOP, n_mels=16, fmax=200.0)
    t = tempo.estimate_tempo(env, fps, fold_min=fold_min_bpm)
    rhythm: dict[str, Any] = {}
    if t["bpm"]:
        rhythm.update(tempo.beat_phase(env, fps, t["bpm"]))
        rhythm["pulse_clarity"] = round(tempo.pulse_clarity(env, fps, t["bpm"]), 4)
        rhythm["low_pulse_clarity"] = round(tempo.pulse_clarity(env_low, fps, t["bpm"]), 4)
        stability = tempo.tempo_stability(env, fps, t["bpm"])
    else:
        stability = None
    onsets = librosa.onset.onset_detect(onset_envelope=env, sr=SR, hop_length=ONSET_HOP, units="time")
    rhythm["onset_rate"] = round(len(onsets) / duration, 3)

    # ---- spectral ------------------------------------------------------------
    D = librosa.stft(mono, n_fft=N_FFT, hop_length=HOP)
    S = np.abs(D)
    P = S**2
    freqs = librosa.fft_frequencies(sr=SR, n_fft=N_FFT)
    frame_energy = P.sum(axis=0)
    active = frame_energy > (np.percentile(frame_energy, 95) * 1e-3)
    if not active.any():
        active[:] = True

    def med(x):
        return float(np.median(np.asarray(x).ravel()[active]))

    spectral = {
        "centroid_hz": round(med(librosa.feature.spectral_centroid(S=S, sr=SR)), 2),
        "rolloff_hz": round(med(librosa.feature.spectral_rolloff(S=S, sr=SR, roll_percent=0.85)), 2),
        "flatness": round(med(librosa.feature.spectral_flatness(S=S)), 6),
        "bandwidth_hz": round(med(librosa.feature.spectral_bandwidth(S=S, sr=SR)), 2),
        **_bands(P[:, active].sum(axis=1), freqs),
    }
    contrast = librosa.feature.spectral_contrast(S=S, sr=SR)[:, active].mean(axis=1)
    mel = librosa.feature.melspectrogram(S=P, sr=SR, n_mels=64)
    mfcc = librosa.feature.mfcc(S=librosa.power_to_db(mel), n_mfcc=13)
    spectral["contrast"] = [round(float(c), 3) for c in contrast]

    # ---- harmonic / percussive split, key ---------------------------------
    # margin=3: strict separation. Kick drums have tonal tails (pitch-swept sines,
    # 40-140 Hz) that a soft split leaks into the harmonic part and into chroma.
    H, Pc = librosa.decompose.hpss(D, margin=3.0)
    eh, ep = float((np.abs(H) ** 2).sum()), float((np.abs(Pc) ** 2).sum())
    rhythm["percussive_ratio"] = round(ep / (eh + ep + 1e-12), 4)
    y_h = librosa.istft(H, hop_length=HOP, length=len(mono))
    # Chroma from E2 (82 Hz) upward: below that, kick fundamentals dominate pitch content.
    chroma = librosa.feature.chroma_cqt(y=y_h, sr=SR, hop_length=HOP * 4,
                                        fmin=librosa.note_to_hz("E2"), n_octaves=6)
    rms_h = librosa.feature.rms(y=y_h, hop_length=HOP * 4)[0][: chroma.shape[1]]
    k = key_mod.estimate_key(chroma[:, : len(rms_h)], weights=rms_h)

    # ---- structure -----------------------------------------------------------
    structure: dict[str, Any] = {}
    st_valid = st_loud[st_loud > -70] if st_loud.size else st_loud
    if st_valid.size:
        med_st = float(np.median(st_valid))
        loud_idx = np.where(st_loud >= med_st - 4.0)[0]
        structure["intro_s"] = float(loud_idx[0]) if loud_idx.size else None
        structure["outro_s"] = float(loud_idx[-1] + 3) if loud_idx.size else None
        structure["breakdowns"] = _segments_below(st_loud, med_st - 6.0, 8)
        step = 4  # store energy curve at 4 s resolution
        curve = st_loud[: len(st_loud) - len(st_loud) % step].reshape(-1, step).mean(axis=1) if len(st_loud) >= step else st_loud
        structure["energy_curve"] = [round(float(max(v, -70.0)), 2) for v in curve]
        structure["energy_curve_step_s"] = step
    if t["bpm"]:
        bar_frames = 4 * 60.0 / t["bpm"] * SR / HOP
        n_bars = int(mfcc.shape[1] // bar_frames)
        if n_bars >= 8:
            chroma_s = librosa.feature.chroma_stft(S=np.abs(H) ** 2, sr=SR)
            idx = (np.arange(n_bars + 1) * bar_frames).astype(int)
            bars = np.stack([np.concatenate([mfcc[:, a:b].mean(axis=1), chroma_s[:, a:b].mean(axis=1) * 10])
                             for a, b in zip(idx[:-1], idx[1:])])
            z = (bars - bars.mean(axis=0)) / (bars.std(axis=0) + 1e-9)
            zn = z / (np.linalg.norm(z, axis=1, keepdims=True) + 1e-9)
            sims = [float(np.mean(np.sum(zn[:-lag] * zn[lag:], axis=1))) for lag in (1, 2, 4) if n_bars > lag]
            structure["repetition"] = round(float(np.clip((np.mean(sims) + 1) / 2, 0, 1)), 4)
            cb = np.stack([chroma_s[:, a:b].mean(axis=1) for a, b in zip(idx[:-1], idx[1:])])
            cb = cb / (np.linalg.norm(cb, axis=1, keepdims=True) + 1e-9)
            structure["harmonic_change"] = round(float(np.mean(1 - np.sum(cb[1:] * cb[:-1], axis=1))), 4)

    # ---- waveform ------------------------------------------------------------
    pps = SR / HOP
    n_pts = S.shape[1]
    frames = librosa.util.frame(np.pad(mono, (0, HOP * (n_pts + 1) - len(mono))), frame_length=HOP, hop_length=HOP)[:, :n_pts]
    peak_scale = max(float(np.max(np.abs(mono))), 1e-9)
    mins = np.clip(np.round(frames.min(axis=0) / peak_scale * 127), -127, 127).astype(np.int8)
    maxs = np.clip(np.round(frames.max(axis=0) / peak_scale * 127), -127, 127).astype(np.int8)
    peaks = np.empty(n_pts * 2, dtype=np.int8)
    peaks[0::2], peaks[1::2] = mins, maxs
    band_rms = np.stack([np.sqrt(P[(freqs >= lo) & (freqs < hi)].sum(axis=0))
                         for lo, hi in ((0, 250), (250, 4000), (4000, 1e9))])
    band_rms = band_rms / (band_rms.max(axis=1, keepdims=True) + 1e-12)
    bands = np.clip(np.round(band_rms.T.ravel() * 255), 0, 255).astype(np.uint8)

    result: dict[str, Any] = {
        "analyzer_version": ANALYZER_VERSION,
        "decoded_duration_s": round(duration, 3),
        "bpm": t["bpm"],
        "bpm_raw": t.get("bpm_raw"),
        "bpm_confidence": t["confidence"],
        "bpm_stability": stability,
        "beat_offset_s": rhythm.pop("beat_offset_s", None),
        "key_tonic": k["key_tonic"],
        "key_mode": k["key_mode"],
        "key_camelot": k["key_camelot"],
        "key_confidence": k["key_confidence"],
        "key_runner_up": k["key_runner_up"],
        **loud,
        "spectral": {**spectral, "chroma_profile": k.get("chroma_profile")},
        "rhythm": rhythm,
        "structure": structure,
    }

    vec = (
        list(mfcc[:, active].mean(axis=1)) + list(mfcc[:, active].std(axis=1)) + list(contrast)
        + [np.log(spectral[b] + 1e-4) for b in ("band_sub", "band_bass", "band_lowmid", "band_highmid", "band_high")]
        + [np.log(spectral["centroid_hz"] + 1), np.log(spectral["rolloff_hz"] + 1),
           np.log(spectral["flatness"] + 1e-6), np.log(spectral["bandwidth_hz"] + 1)]
        + [rhythm.get("percussive_ratio") or 0.0, rhythm.get("onset_rate") or 0.0, rhythm.get("offbeat_ratio") or 0.0,
           rhythm.get("sixteenth_ratio") or 0.0, rhythm.get("pulse_clarity") or 0.0, structure.get("repetition") or 0.0]
        + [loud["lufs_integrated"] if loud["lufs_integrated"] is not None else -70.0, loud["loudness_range_lu"]]
    )
    assert len(vec) == len(FEATURE_NAMES)
    result["feature_vector"] = np.asarray(vec, dtype="<f4").tobytes()
    result["feature_schema"] = FEATURE_SCHEMA
    result["profile"] = profile.estimate(result)
    result["waveform"] = {"points_per_s": pps, "peaks": peaks.tobytes(), "bands": bands.tobytes()}
    result["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
    return result


def analyze_file(path: str | Path, fold_min_bpm: float = 86.0) -> dict[str, Any]:
    t0 = time.perf_counter()
    dec = decode(path, sr=44100)
    res = analyze_audio(dec.stereo, dec.sr, fold_min_bpm=fold_min_bpm)
    res["elapsed_ms"] = int((time.perf_counter() - t0) * 1000)
    return res
