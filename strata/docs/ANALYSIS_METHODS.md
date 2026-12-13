# Analysis methods (analyzer v0.1.0)

This document is the contract between the numbers STRATA shows and how they
were produced. Every measured value names its method; every estimate names
its inputs. If a method changes, `ANALYZER_VERSION` is bumped and affected
tracks are re-queued (user overrides are untouched).

Implementation: `engine/strata_engine/analysis/`. Tests: `engine/tests/test_dsp.py`.

## 0. Decoding

FFmpeg (external process) → float32 stereo @ 44.1 kHz. Mono analysis signal
= channel mean, resampled to 22.05 kHz with soxr (HQ). Files under 1 s are
rejected. Original files are opened read-only.

## 1. Measured features

| Feature | Method | Key parameters |
|---|---|---|
| **Tempo (BPM)** | Spectral-flux onset envelope (log-mel, hop 256 @ 22.05 kHz → 86.1 frames/s); global autocorrelation; comb score Σₖ ac(k·L) for k=1..4 over 60–200 BPM at 0.01 BPM; fold into one octave `[fold_min, 2·fold_min)` (default 86–172); refine ±1.5 % with a 64-beat comb at 0.002 BPM. Snapped to the nearest integer when within 0.08 BPM (`bpm_raw` keeps the unsnapped value). | `tempo_fold_min` setting |
| Tempo confidence | 1 − (best non-octave/non-triplet competing comb peak ÷ best peak) | — |
| Tempo stability | Fraction of active 30 s windows (15 s hop) whose local tempo agrees within ±1 % | windows with < 50 % median onset energy are ignored (breakdowns) |
| Beat offset | Phase maximising mean onset strength on the beat grid (¼-frame resolution) | — |
| **Key** | HPSS (median filtering, margin 3) → harmonic signal → CQT chroma from E2 (82 Hz), 6 octaves, hop 2048; frames weighted by harmonic RMS; Pearson correlation against 24 rotations of Krumhansl–Kessler and Temperley profiles, averaged | E2 floor excludes kick fundamentals, which otherwise dominate chroma (measured: 5/6 → 6/6 correct on synthetic progressions with a tonal kick) |
| Key confidence | clip((r₁ − r₂)/0.15) × clip((r₁ − 0.3)/0.5) | runner-up key reported |
| **Integrated loudness** | ITU-R BS.1770-4: K-weighting (libebur128 bilinear coefficients), 400 ms blocks, 75 % overlap, absolute gate −70 LUFS, relative gate −10 LU | verified against pyloudnorm to ±0.1 LU |
| Loudness range | EBU Tech 3342: 3 s short-term loudness at 1 s hop, gates −70 LUFS / −20 LU, 10th–95th percentile | |
| True peak | 4× polyphase oversampling (BS.1770-4 Annex 2 approximation) | ≥ sample peak by construction |
| Crest factor, PLR | sample peak − RMS (dB); true peak − integrated loudness | |
| Spectral | median over active frames of centroid, 85 % roll-off, flatness, bandwidth (STFT 2048/512); energy share in sub < 60, bass 60–250, low-mid 250–2k, high-mid 2–6k, high > 6k Hz; spectral contrast (7 bands) | |
| Percussive share | E(P) / (E(H) + E(P)) from the margin-3 HPSS (residual excluded) | |
| Onset rate | librosa peak-picked onsets per second | |
| Off-beat / 16th emphasis | mean onset strength at beat + ½ (and + ¼, + ¾) relative to on-beat | requires a tempo |
| Pulse clarity | normalised autocorrelation of the onset envelope at the beat lag; *kick pulse* uses a < 200 Hz onset envelope | |
| Repetition | mean cosine similarity of bar-level (MFCC + chroma) vectors at lags of 1, 2 and 4 bars, mapped to 0..1 | requires ≥ 8 bars |
| Harmonic change | mean (1 − cosine) between consecutive bar chroma vectors | |
| Mix-in / mix-out | first / last second where short-term loudness ≥ median − 4 LU | a heuristic, labelled as an estimate in the UI |
| Breakdowns | spans ≥ 8 s with short-term loudness < median − 6 LU | |
| Waveform | per 512-sample block: min/max (int8) and 3-band RMS (< 250, 250–4k, > 4k Hz; uint8) | 43 points/s |

### Validation status

* **Synthetic ground truth** (automated, every commit): tempo exact (±0.05 BPM)
  at 118–140 BPM including fractional 128.5; half-time folding; key correct on
  major/minor progressions with confidence > 0.5; drums-only tracks get key
  confidence < 0.5; silence produces no BPM, key or loudness; loudness matches
  the reference implementation.
* **Real-music accuracy: not yet measured.** Synthetic tests prove the methods
  are implemented correctly, not that they are accurate on real records. The
  M2 milestone adds an evaluation harness on public annotated datasets
  (e.g. GiantSteps Tempo/Key, used only for evaluation) and publishes accuracy
  (Acc1/Acc2 for tempo, MIREX weighted score for key) in this document. Until
  then, the UI shows confidence and invites correction rather than claiming
  accuracy.

### Known failure modes

* Tempo: breakbeat / half-time material outside the fold range; tracks with
  long beatless intros and tempo changes (stability flags these).
* Key: atonal techno (low confidence is the correct answer), relative
  major/minor confusion, modal music (Dorian/Phrygian are common in techno and
  are forced onto major/minor templates).
* Loudness: measured on the decoded signal; lossy files can read 0.1–0.3 dB
  higher true peak than their lossless masters.

## 2. Estimated profile (heuristic-v0)

**These are not measurements.** Each dimension is a weighted mean of measured
descriptors normalised by fixed, documented ranges (`analysis/profile.py`).
The ranges are engineering starting points, *not* fitted to listener ratings.
Confidence is fixed per dimension (0.2–0.55) and reduced when an input
(tempo, key) is itself uncertain. The UI shows each estimate's inputs.

| Dimension | Inputs (weight) | Confidence |
|---|---|---|
| Energy | loudness −16..−6 LUFS (0.4), onset rate 1..6 /s (0.3), high-frequency share 0.02..0.25 (0.3) | 0.50 |
| Drive | tempo 115..140 (0.35), kick pulse clarity (0.35), pulse clarity (0.3) | 0.45 × tempo factor |
| Darkness | inverse log-centroid 800..3500 Hz (0.5), inverse HF share (0.3), minor mode × key confidence (0.2) | 0.40 |
| Emotional character | major mode × key confidence (0.5), brightness (0.5) | 0.20 — weak proxy, no affect model |
| Groove | off-beat emphasis (0.5), 16th activity (0.5) | 0.30 × tempo factor |
| Percussion | percussive energy share 0.2..0.8 | 0.55 |
| Hypnosis | repetition (0.5), harmonic stasis (0.3), narrow LRA (0.2) | 0.35 |
| Vocal intensity | **not estimated** (value = null) — needs a vocal-detection model (M3). User-set values are used by the composer. | 0 |

Calibration plan (M4): user overrides are stored with the estimate they
replaced. With enough corrections, profile v1 fits per-dimension mappings
(monotonic regression per user, then a shared model), reported with
cross-validated error, replacing the fixed ranges.

## 3. Similarity (handcrafted-features-v0)

50-dimensional vector (13 MFCC means, 13 MFCC std, 7 contrast, 5 log band
shares, 4 log spectral shape, 6 rhythm, 2 loudness), z-scored across the
library, group-weighted so each descriptor family has comparable influence,
cosine similarity. Key and tempo are deliberately excluded: they are handled
by compatibility scoring, so "similar sound" and "mixable" stay separate.

## 4. Compatibility score

`score = 100 · Σ wᵢ sᵢ / Σ wᵢ` over available components (defaults):

| Component | sᵢ | Default w |
|---|---|---|
| Tempo | 1 − pitch% / max_pitch% (6 %), best of 1×, 2×, ½× (×0.85 for half/double) | 0.30 |
| Key | Camelot relation: same 1.0, ±1 0.9, relative 0.85, diagonal 0.6, +2 0.5, +7 (semitone) 0.45, other 0.1; pulled towards 0.5 by min(key confidence) | 0.25 |
| Energy | 1 − \|ΔE\| (effective energy) | 0.15 |
| Timbre | similarity mapped −0.2..0.9 → 0..1 | 0.20 |
| Groove | 1 − \|Δgroove\| | 0.10 |

Unknown components are dropped and listed, never imputed. The composer uses
a vectorised implementation that is tested against this definition
(`test_vectorised_matrix_matches_pairwise_score`).
