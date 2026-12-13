"""Deterministic synthetic test material with known ground truth.

Used only by tests: they verify that measured values match what was constructed
(tempo, key, loudness). Production code never uses synthetic data.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np

SR = 44100
NOTE = {"C": 0, "Db": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}


def midi_hz(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def kick(sr: int = SR) -> np.ndarray:
    t = np.arange(int(0.25 * sr)) / sr
    f = 50 + 90 * np.exp(-t * 35)
    phase = 2 * np.pi * np.cumsum(f) / sr
    return np.sin(phase) * np.exp(-t * 9)


def hat(rng: np.random.Generator, sr: int = SR) -> np.ndarray:
    n = int(0.05 * sr)
    x = rng.standard_normal(n)
    x = np.diff(x, prepend=0)  # crude high-pass
    return x * np.exp(-np.arange(n) / sr * 80) * 0.25


def tone(freqs: list[float], dur: float, sr: int = SR, amp: float = 0.12) -> np.ndarray:
    t = np.arange(int(dur * sr)) / sr
    env = np.minimum(1, t * 40) * np.minimum(1, (dur - t) * 40)
    out = np.zeros_like(t)
    for f in freqs:
        out += np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)
    return out * env * amp / max(1, len(freqs))


def track(bpm: float = 124.0, seconds: float = 64.0, key: str = "A", mode: str = "minor",
          offbeat_hats: bool = True, harmony: bool = True, seed: int = 0) -> np.ndarray:
    """Four-on-the-floor loop with an i-iv-v-i (minor) or I-IV-V-I (major) progression."""
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    y = np.zeros(n)
    beat = 60.0 / bpm
    k = kick()
    nbeats = int(seconds / beat)
    for b in range(nbeats):
        s = int(round(b * beat * SR))
        e = min(n, s + len(k))
        y[s:e] += k[: e - s] * 0.8
        if offbeat_hats:
            hs = int(round((b + 0.5) * beat * SR))
            h = hat(rng)
            he = min(n, hs + len(h))
            if hs < n:
                y[hs:he] += h[: he - hs]
    if harmony:
        root = 57 + NOTE[key] - 9  # around A3
        third = 3 if mode == "minor" else 4
        degrees = [0, 5, 7, 0]
        bar = 4 * beat
        for i in range(int(seconds / bar)):
            d = degrees[i % 4]
            r = root + d
            chord_third = third if d in (0, 5) or mode == "major" else 4  # harmonic minor V
            if mode == "minor" and d == 5:
                chord_third = 3
            freqs = [midi_hz(r), midi_hz(r + chord_third), midi_hz(r + 7), midi_hz(r - 12)]
            s = int(i * bar * SR)
            seg = tone(freqs, bar)
            e = min(n, s + len(seg))
            y[s:e] += seg[: e - s]
    y = y / np.max(np.abs(y)) * 0.9
    return np.stack([y, y], axis=1).astype(np.float32)


def write(path: Path, stereo: np.ndarray, codec_args: list[str] | None = None, tags: dict[str, str] | None = None) -> Path:
    """Encode with FFmpeg (tests only)."""
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "pipe:0"]
    for k, v in (tags or {}).items():
        cmd += ["-metadata", f"{k}={v}"]
    cmd += (codec_args or []) + [str(path)]
    subprocess.run(cmd, input=stereo.astype("<f4").tobytes(), check=True)
    return path
