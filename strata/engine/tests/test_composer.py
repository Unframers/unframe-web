"""Composer algorithm tests on hand-built track summaries (no audio needed)."""

import numpy as np
import pytest

from strata_engine import compat
from strata_engine.composer import ComposeParams, compose, regenerate_section


def mk(i, bpm, camelot, energy, artist=None, dur=360.0, vocal=None, groove=0.5):
    prof = {"energy": {"value": energy, "origin": "estimated", "confidence": 0.5},
            "groove": {"value": groove, "origin": "estimated", "confidence": 0.3}}
    if vocal is not None:
        prof["vocal"] = {"value": vocal, "origin": "user", "confidence": None}
    return {"id": i, "title": f"T{i}", "artist": artist or f"A{i}", "duration_s": dur, "path": f"/m/{i}.flac",
            "bpm": {"value": bpm, "origin": "measured", "confidence": 0.8},
            "key": {"tonic": "A", "mode": "minor", "camelot": camelot, "origin": "measured", "confidence": 0.9},
            "profile": prof}


@pytest.fixture
def pool():
    rng = np.random.default_rng(3)
    tracks = []
    for i in range(60):
        bpm = float(rng.choice([120, 122, 124, 126, 128, 130, 132]))
        cam = f"{int(rng.integers(1, 13))}{rng.choice(['A', 'B'])}"
        tracks.append(mk(i + 1, bpm, cam, float(rng.random()), artist=f"Artist{i % 12}", vocal=float(rng.random())))
    sim = np.clip(rng.normal(0.3, 0.2, (60, 60)), -1, 1).astype(np.float32)
    sim = (sim + sim.T) / 2
    return tracks, sim


def test_duration_bpm_progression_and_uniqueness(pool):
    tracks, sim = pool
    res = compose(tracks, sim, ComposeParams(duration_min=60, bpm_start=120, bpm_end=132, curve="warmup"))
    seq = [it["track"] if "track" in it else it["track_id"] for it in res["items"]]
    assert len(seq) == len(set(seq))
    assert 0.95 * 3600 <= res["summary"]["estimated_duration_s"] + 360 * 0.7
    bpms = [next(t for t in tracks if t["id"] == it["track_id"])["bpm"]["value"] for it in res["items"]]
    first, last = np.mean(bpms[:3]), np.mean(bpms[-3:])
    assert last > first + 4, f"BPM should rise: {bpms}"


def test_energy_curve_followed(pool):
    tracks, sim = pool
    res = compose(tracks, sim, ComposeParams(duration_min=60, curve="warmup", bpm_start=126, bpm_end=126))
    e = [next(t for t in tracks if t["id"] == it["track_id"])["profile"]["energy"]["value"] for it in res["items"]]
    assert np.mean(e[-3:]) > np.mean(e[:3])


def test_locks_and_artist_gap(pool):
    tracks, sim = pool
    p = ComposeParams(duration_min=45, artist_gap=3, locked=[{"position": 0, "track_id": 7}, {"position": 4, "track_id": 42}])
    res = compose(tracks, sim, p)
    seq = [it["track_id"] for it in res["items"]]
    assert seq[0] == 7 and seq[4] == 42
    artists = [next(t for t in tracks if t["id"] == i)["artist"] for i in seq]
    for i in range(len(artists)):
        assert artists[i] not in artists[max(0, i - 3):i], f"artist repeated within gap at {i}: {artists}"


def test_vocal_preference(pool):
    tracks, sim = pool
    avoid = compose(tracks, sim, ComposeParams(duration_min=40, vocal="avoid"))
    prefer = compose(tracks, sim, ComposeParams(duration_min=40, vocal="prefer"))
    v = lambda res: np.mean([next(t for t in tracks if t["id"] == it["track_id"])["profile"]["vocal"]["value"] for it in res["items"]])  # noqa: E731
    assert v(avoid) < v(prefer)


def test_regenerate_section_keeps_context_and_changes_section(pool):
    tracks, sim = pool
    p = ComposeParams(duration_min=50, seed=1)
    seq = [it["track_id"] for it in compose(tracks, sim, p)["items"]]
    p2 = ComposeParams(duration_min=50, seed=2, locked=[{"position": 3, "track_id": seq[3]}])
    res = regenerate_section(tracks, sim, p2, seq, 2, 6)
    new = [it["track_id"] for it in res["items"]]
    assert new[:2] == seq[:2] and new[6:] == seq[6:]
    assert new[3] == seq[3], "locked track inside the section stays"
    assert set(new[2:6]) - {seq[3]} != set(seq[2:6]) - {seq[3]}, "section should offer alternatives"
    assert len(new) == len(set(new))


def test_tracks_without_bpm_are_not_placed():
    tracks = [mk(1, 124, "8A", 0.5), mk(2, 125, "8A", 0.6), mk(3, 126, "9A", 0.7)]
    tracks[1]["bpm"] = None
    res = compose(tracks, np.zeros((3, 3), np.float32), ComposeParams(duration_min=10))
    assert 2 not in [it["track_id"] for it in res["items"]]


def test_vectorised_matrix_matches_pairwise_score(pool):
    from strata_engine.composer import Pool

    tracks, sim = pool
    P = Pool(tracks[:15], sim[:15, :15], None, 6.0)
    for a in range(15):
        for b in range(15):
            if a == b:
                continue
            ref = compat.score(tracks[a], tracks[b], float(sim[a, b]))["score"] / 100
            assert P.C[a, b] == pytest.approx(ref, abs=2e-3), (a, b)


def test_key_relations():
    assert compat.key_relation("8A", "8A")[0] == 1.0
    assert compat.key_relation("8A", "9A")[0] == 0.9
    assert compat.key_relation("12A", "1A")[0] == 0.9
    assert compat.key_relation("8A", "8B")[0] == 0.85
    assert compat.key_relation("8A", "9B")[0] == 0.6
    assert compat.key_relation("8A", "10A")[0] == 0.5
    assert compat.key_relation("8A", "3A")[0] == 0.45
    assert compat.key_relation("8A", "2B")[0] == 0.1
    s, d = compat.tempo_relation(124, 62, 6)
    assert s == pytest.approx(0.85) and "half-time" in d or "double-time" in d


def test_regenerate_offers_alternatives_in_small_pool():
    """Pool barely larger than the set: previous picks are penalised, not repeated wholesale."""
    tracks = [mk(i, 120 + i % 8, f"{1 + i % 12}A", (i % 10) / 10, artist=f"A{i}") for i in range(1, 13)]
    sim = np.zeros((12, 12), np.float32)
    p = ComposeParams(duration_min=40, play_ratio=1.0, artist_gap=0)
    seq = [it["track_id"] for it in compose(tracks, sim, p)["items"]]
    assert len(seq) >= 6
    res = regenerate_section(tracks, sim, ComposeParams(duration_min=40, play_ratio=1.0, artist_gap=0, seed=5), seq, 2, 5)
    new = [it["track_id"] for it in res["items"]]
    assert new[:2] == seq[:2] and new[5:] == seq[5:]
    assert new[2:5] != seq[2:5]
