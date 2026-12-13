import numpy as np
import pyloudnorm
import pytest
import synth

from strata_engine.analysis import key as K
from strata_engine.analysis import loudness
from strata_engine.analysis.pipeline import FEATURE_NAMES, analyze_audio


@pytest.mark.parametrize("bpm", [118.0, 124.0, 128.5, 133.0, 140.0])
def test_tempo_exact_on_grid_music(bpm):
    r = analyze_audio(synth.track(bpm=bpm, seconds=50, seed=1), 44100)
    assert r["bpm"] == pytest.approx(bpm, abs=0.05)
    assert r["bpm_confidence"] > 0.3
    assert r["bpm_stability"] == 1.0


def test_tempo_octave_folding_half_time():
    # Kick only every other beat at 124 → periodicity of 62 BPM must fold into range.
    y = synth.track(bpm=62, seconds=50, offbeat_hats=False, harmony=False)
    r = analyze_audio(y, 44100)
    assert r["bpm"] in (124.0,)


@pytest.mark.parametrize("tonic,mode", [("A", "minor"), ("F", "minor"), ("D", "major"), ("Eb", "minor"), ("B", "major")])
def test_key_on_synthetic_progressions(tonic, mode):
    r = analyze_audio(synth.track(bpm=125, seconds=50, key=tonic, mode=mode), 44100)
    assert (r["key_tonic"], r["key_mode"]) == (tonic, mode)
    assert r["key_confidence"] > 0.5


def test_no_key_claimed_for_drums_only():
    r = analyze_audio(synth.track(bpm=125, seconds=40, harmony=False), 44100)
    assert r["key_confidence"] < 0.5


def test_loudness_matches_reference_implementation():
    rng = np.random.default_rng(0)
    y = synth.track(bpm=126, seconds=30) * 0.5
    y[:, 1] *= 0.7  # unequal channels
    y = y + rng.standard_normal(y.shape).astype(np.float32) * 0.01
    ours = loudness.measure(y, 44100)["lufs_integrated"]
    ref = pyloudnorm.Meter(44100).integrated_loudness(y.astype(np.float64))
    assert ours == pytest.approx(ref, abs=0.1)


def test_loudness_known_sine():
    # A 997 Hz full-scale sine in both channels reads -0.0 LKFS per channel sum convention ≈ +2.3? Use ref.
    t = np.arange(44100 * 10) / 44100
    s = (0.5 * np.sin(2 * np.pi * 997 * t)).astype(np.float32)
    y = np.stack([s, s], axis=1)
    ours = loudness.measure(y, 44100)
    ref = pyloudnorm.Meter(44100).integrated_loudness(y.astype(np.float64))
    assert ours["lufs_integrated"] == pytest.approx(ref, abs=0.05)
    assert ours["sample_peak_dbfs"] == pytest.approx(-6.02, abs=0.05)
    assert ours["true_peak_dbtp"] >= ours["sample_peak_dbfs"]


def test_camelot_mapping_and_parsing():
    assert K.camelot(9, "minor") == "8A"   # A minor
    assert K.camelot(0, "major") == "8B"   # C major
    assert K.camelot(8, "minor") == "1A"   # Ab minor
    assert K.camelot(11, "major") == "1B"  # B major
    assert K.parse_key("Am") == (9, "minor")
    assert K.parse_key("F# minor") == (6, "minor")
    assert K.parse_key("Bbmaj") == (10, "major")
    assert K.parse_key("8A") == (9, "minor")
    assert K.parse_key("12B") == (4, "major")
    assert K.parse_key("H") is None


def test_feature_vector_and_profile_shape():
    r = analyze_audio(synth.track(bpm=126, seconds=40), 44100)
    vec = np.frombuffer(r["feature_vector"], dtype="<f4")
    assert vec.shape == (len(FEATURE_NAMES),) and np.isfinite(vec).all()
    prof = r["profile"]
    assert prof["vocal"]["value"] is None and prof["vocal"]["confidence"] == 0.0
    for dim, p in prof.items():
        if p["value"] is not None:
            assert 0.0 <= p["value"] <= 1.0
            assert 0.0 < p["confidence"] <= 0.6, "heuristic estimates must not claim high confidence"
            assert p["explanation"]["inputs"], dim
    wf = r["waveform"]
    peaks = np.frombuffer(wf["peaks"], dtype=np.int8)
    assert len(peaks) // 2 == pytest.approx(40 * wf["points_per_s"], rel=0.02)


def test_silence_is_handled_without_fabrication():
    y = np.zeros((44100 * 20, 2), dtype=np.float32)
    r = analyze_audio(y, 44100)
    assert r["bpm"] is None
    assert r["lufs_integrated"] is None
    assert r["key_tonic"] is None or r["key_confidence"] == 0.0
