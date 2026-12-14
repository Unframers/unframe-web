"""Audio decoding via an external FFmpeg executable.

FFmpeg is invoked as a separate process (never linked), which keeps its LGPL
obligations simple: ship an LGPL-only build next to the engine and its licence.
The original file is opened read-only by FFmpeg; nothing is ever written to it.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np


class DecodeError(RuntimeError):
    pass


def ffmpeg_path() -> str:
    env = os.environ.get("STRATA_FFMPEG")
    if env and Path(env).exists():
        return env
    # Bundled layout: <engine dir>/bin/ffmpeg[.exe]
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    for cand in (base / "bin" / exe, Path(sys.executable).parent / "bin" / exe):
        if cand.exists():
            return str(cand)
    found = shutil.which("ffmpeg")
    if not found and sys.platform == "darwin":
        # Apps started from Finder get launchd's minimal PATH, which lacks Homebrew/MacPorts.
        for cand in ("/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/opt/local/bin/ffmpeg"):
            if Path(cand).exists():
                found = cand
                break
    if not found:
        raise DecodeError("FFmpeg not found. Set STRATA_FFMPEG or install ffmpeg.")
    return found


@dataclass
class Decoded:
    stereo: np.ndarray  # float32, shape (n, 2)
    sr: int

    @property
    def duration_s(self) -> float:
        return self.stereo.shape[0] / self.sr

    def mono(self) -> np.ndarray:
        return self.stereo.mean(axis=1).astype(np.float32)


def decode(path: str | Path, sr: int = 44100, max_seconds: float | None = None) -> Decoded:
    """Decode any FFmpeg-readable file to float32 stereo at ``sr``.

    Mono sources are duplicated to two channels; >2 channels are downmixed by FFmpeg.
    """
    cmd = [ffmpeg_path(), "-nostdin", "-v", "error", "-i", str(path), "-vn", "-sn", "-dn"]
    if max_seconds:
        cmd += ["-t", f"{max_seconds:.3f}"]
    cmd += ["-ac", "2", "-ar", str(sr), "-f", "f32le", "-acodec", "pcm_f32le", "pipe:1"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=600, check=False)
    except subprocess.TimeoutExpired as e:
        raise DecodeError("FFmpeg timed out") from e
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise DecodeError(msg[-1] if msg else f"FFmpeg exited with {proc.returncode}")
    data = np.frombuffer(proc.stdout, dtype="<f4")
    if data.size < 2 * sr:  # under one second of audio
        raise DecodeError("Decoded audio is shorter than 1 second")
    data = data[: data.size - data.size % 2].reshape(-1, 2)
    if not np.isfinite(data).all():
        data = np.nan_to_num(data, nan=0.0, posinf=0.0, neginf=0.0)
    return Decoded(stereo=np.ascontiguousarray(data, dtype=np.float32), sr=sr)
