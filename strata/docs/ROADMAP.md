# Roadmap

Principle: each milestone ships something a DJ can use, and nothing is called
"done" without a test or a measured result behind it.

## M0 — Foundations ✅
Architecture, schema, licensing review, analysis method spec, test strategy.

## M1 — Functional MVP ✅ (this iteration)
* Recursive, incremental, move-aware scanning of FLAC/WAV/AIFF/MP3/AAC/ALAC; read-only tags.
* Analysis: tempo, beat phase, key, BS.1770 loudness/LRA/true peak, spectral, rhythm, structure, waveform.
* Heuristic profile v0 with confidence + explanations; vocal intensity explicitly not estimated.
* User overrides for BPM, key and every profile dimension; survive re-analysis and moves.
* Similarity v0 (handcrafted features), explainable compatibility score with editable weights.
* Set composer: duration, BPM progression, energy curves, artist gap, vocal preference, locks,
  section regeneration, manual reorder/insert/remove with live re-scoring.
* Saved sets; M3U8 + CSV export.
* Background jobs: progress (SSE), pause/resume/cancel, per-file error capture, crash recovery.
* React UI (7 sections), keyboard navigation, Tauri shell with engine supervision.
* Packaging proven: PyInstaller onedir engine runs scans/analysis frozen; Tauri shell compiles
  and boots on Linux/WebKitGTK.

## M2 — macOS public beta (next, ~6–8 weeks)
Exit criteria are release blockers.
1. **Real-music accuracy harness.** Evaluate on public annotated sets (GiantSteps Tempo & Key,
   plus a 200-track hand-annotated underground house/techno set built with 2–3 DJs). Targets:
   tempo Acc1 ≥ 95 % on 4/4 house/techno, key MIREX score ≥ 0.70; publish results in
   ANALYSIS_METHODS.md. Fix or document every failure class.
2. **Drop numba/llvmlite/scikit-learn.** Port the 8 librosa functions used to NumPy/SciPy
   (bit-for-bit tests against librosa). Bundle 393 → ~200 MB, no JIT entitlements.
3. LGPL FFmpeg build with AudioToolbox decoders (arm64 + x86_64), notices, source offer.
4. Signing + notarization pipeline (GitHub Actions macOS runners), DMG, Sparkle-style updates via
   Tauri updater with signed manifests.
5. Engine restart → UI reconnect without reload; DB backup before migrations; corrupt-DB recovery.
6. Performance budget on a 20k-track library: scan ≤ 2 min (cached), analysis ≥ 15 tracks/min on
   an M1 Air, library view 60 fps scroll, composer ≤ 1 s for 2k-track pools.
7. Accessibility pass: VoiceOver walkthrough of every section, WCAG 2.2 AA contrast audit.

## M3 — Learned models
* Vocal-presence model (licensed weights, ONNX Runtime, CPU) → `vocal` estimate with confidence.
* Audio embedding (OpenL3 or CLAP; see LICENSING) → similarity v1 alongside v0; A/B in UI.
* Segment-level analysis: phrase boundaries (8/16/32 bars), real mix-in/out points on the grid.

## M4 — Profile calibration from corrections
* Rating flow: "rate 20 tracks" to bootstrap; corrections stored with the estimate they replaced.
* Per-user calibrated mapping (isotonic per dimension), cross-validated error shown in Settings.
* Opt-in, anonymised, *explicit-consent* sharing of corrections (features only, never audio)
  to train a shared prior. Off by default.

## M5 — Verified DJ-software interchange
* rekordbox XML export (playlists; optionally cue points at detected mix-in/out), Traktor NML,
  Serato crates — each verified against named vendor versions with fixture libraries.
* Read-only import of rekordbox XML to reuse user beatgrids/keys as overrides.

## M6 — Windows
WebView2 (Chromium) codec gaps are already handled by engine-side FLAC previews. Remaining:
long paths, MSI + Authenticode, Media Foundation AAC decoding, CI matrix.

## M7 — Sound Atlas & artwork
2-D map of the library (UMAP on embeddings), set paths drawn through it; generative
audio-reactive artwork from per-track descriptors for set covers/visuals.

## Commercial model (to validate, not assumed)
One-time licence with a year of updates, or a modest subscription once M3/M4 add ongoing model
value. Validate willingness to pay with 20–30 working DJs during the M2 beta before deciding.
