"""Generate a small SYNTHETIC demo library for development, UI work and E2E tests.

    python tools/make_demo_library.py /path/to/output

The files are clearly synthetic (sine chords + synthesized drums) with invented
artist names. They exist so the full workflow can be exercised without
distributing copyrighted music. Never use them to judge analysis accuracy on
real records (see docs/ANALYSIS_METHODS.md, validation status).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
import synth  # noqa: E402

SPECS = [
    ("Subterrane", "Mira Kessler", 124, "A", "minor", "Techno"), ("Night Index", "Orlov", 126, "F", "minor", "Techno"),
    ("Low Orbit", "Mira Kessler", 122, "D", "minor", "Deep House"), ("Sodium Lights", "Vance", 128, "G", "minor", "Tech House"),
    ("Hollow Point", "Orlov", 130, "C", "minor", "Techno"), ("Glass Room", "Hale", 125, "E", "minor", "Progressive House"),
    ("Rising Damp", "Vance", 127, "Bb", "minor", "Tech House"), ("Daybreak", "Hale", 123, "C", "major", "Deep House"),
    ("Ferrous", "Nadia Rem", 132, "F#", "minor", "Techno"), ("Polar Drift", "Nadia Rem", 121, "Ab", "major", "Progressive House"),
    ("Concrete Choir", "Tomasz Lind", 126, "B", "minor", "Techno"), ("Warm Static", "Tomasz Lind", 120, "Eb", "major", "Deep House"),
    ("Vector Bloom", "Ines Aro", 124, "G", "major", "Progressive House"), ("Undertow", "Ines Aro", 128, "D", "minor", "Tech House"),
    ("Signal Loss", "Kerr", 134, "A", "minor", "Techno"), ("Late Platform", "Kerr", 122, "F", "major", "Deep House"),
]


def main() -> None:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "demo-music")
    out.mkdir(parents=True, exist_ok=True)
    codecs = [(["-c:a", "flac"], ".flac"), (["-c:a", "libmp3lame", "-b:a", "256k"], ".mp3"), (["-c:a", "alac"], ".m4a")]
    for i, (title, artist, bpm, key, mode, genre) in enumerate(SPECS):
        y = synth.track(bpm=bpm, seconds=96, key=key, mode=mode, seed=i, offbeat_hats=i % 3 != 0, harmony=i % 5 != 4)
        args, ext = codecs[i % 3]
        synth.write(out / f"{artist} - {title}{ext}", y, args, {"title": title, "artist": artist, "genre": genre})
    print(f"Wrote {len(SPECS)} synthetic tracks to {out}")


if __name__ == "__main__":
    main()
