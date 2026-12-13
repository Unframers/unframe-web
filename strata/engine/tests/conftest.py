import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import synth  # noqa: E402

# (filename, codec args, bpm, key, mode, artist)
LIBRARY = [
    ("Basement Pressure.flac", ["-c:a", "flac"], 124, "A", "minor", "Kessler"),
    ("Night Drive.wav", ["-c:a", "pcm_s16le"], 126, "F", "minor", "Orlov"),
    ("Low Orbit.aiff", ["-c:a", "pcm_s16be", "-write_id3v2", "1"], 122, "D", "minor", "Kessler"),
    ("Sodium.mp3", ["-c:a", "libmp3lame", "-b:a", "192k"], 128, "G", "minor", "Vance"),
    ("Hollow Point.m4a", ["-c:a", "aac", "-b:a", "192k"], 130, "C", "minor", "Orlov"),
    ("Glass Room.m4a", ["-c:a", "alac"], 125, "E", "minor", "Hale"),
    ("Rising Damp.flac", ["-c:a", "flac"], 127, "Bb", "minor", "Vance"),
    ("Daybreak.flac", ["-c:a", "flac"], 123, "C", "major", "Hale"),
]


@pytest.fixture(scope="session")
def library_dir(tmp_path_factory) -> Path:
    root = tmp_path_factory.mktemp("music")
    (root / "sub" / "deeper").mkdir(parents=True)
    for i, (name, codec, bpm, key, mode, artist) in enumerate(LIBRARY):
        y = synth.track(bpm=bpm, seconds=45, key=key, mode=mode, seed=i, offbeat_hats=i % 3 != 0)
        folder = root if i < 4 else root / "sub" / "deeper"
        tags = {"title": Path(name).stem, "artist": artist, "genre": "Techno" if i % 2 else "House",
                "TBPM" if name.endswith(".mp3") else "bpm": str(bpm)}
        synth.write(folder / name, y, codec, tags)
    (root / "notes.txt").write_text("not audio")
    (root / "._Basement Pressure.flac").write_bytes(b"\x00" * 100)  # macOS resource fork: must be skipped
    return root
