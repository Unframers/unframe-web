# STRATA — Technical Architecture

Status: MVP architecture, v0.1 (2026-12). Owner: core team.

## 1. Product boundaries

STRATA is a **local-first analysis and set-composition companion** for DJs.
It is deliberately *not*:

- a performance tool (no decks, no sync, no live mixing),
- a library manager that writes to files (tags are never written),
- a cloud service (no audio leaves the machine; there is no account).

Two corollaries drive the architecture:

1. Every number shown to the user is either **measured** (signal processing with
   a documented method) or **estimated** (heuristic or model output with a
   stated confidence). The two are stored separately and rendered differently.
2. The user's own corrections are first-class data. They override estimates,
   survive re-analysis, and later become training/calibration data.

## 2. Process model

```
┌──────────────────────────── Tauri shell (Rust) ─────────────────────────────┐
│  • window, menus, native dialogs (folder picker, save dialog)               │
│  • spawns + supervises the engine process, restarts on crash                │
│  • exposes `engine_info` → { baseUrl, token } to the webview                │
│                                                                             │
│   ┌──────────── WebView: React + TypeScript UI ─────────────┐               │
│   │ fetch()/EventSource → http://127.0.0.1:<port>/api/...   │               │
│   │ WaveSurfer.js ← /api/tracks/:id/audio (Range) + peaks   │               │
│   └─────────────────────────────────────────────────────────┘               │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │ spawn, stdout handshake: STRATA_READY {...}
┌──────────────────────────────────▼──────────────────────────────────────────┐
│ strata-engine (Python, frozen with PyInstaller for release)                 │
│  HTTP API (FastAPI/uvicorn) bound to 127.0.0.1, random port, bearer token   │
│  ├─ Scanner         walk roots → stat → fast content hash → tags (read-only)│
│  ├─ Job manager     persistent queue, pause/resume/cancel, crash recovery   │
│  │   └─ ProcessPool (N = cores-1, max 6) → analysis pipeline per track      │
│  ├─ Analysis        ffmpeg decode → tempo, key, loudness, spectral, rhythm, │
│  │                  waveform peaks, feature vector, heuristic profile       │
│  ├─ Similarity      z-scored feature vectors, cosine, in-memory index       │
│  ├─ Compatibility   weighted, explainable transition score                  │
│  ├─ Composer        constrained beam search over the pool                   │
│  └─ Export          M3U8 / CSV                                              │
│  SQLite (WAL) in the app-data directory                                     │
└─────────────────────────────────────────────────────────────────────────────┘
```

### Why a local HTTP engine rather than Tauri commands → stdio RPC

- **Testability**: the UI can be developed and end-to-end tested in a plain
  browser against the real engine without compiling the Rust shell.
- **Audio streaming**: WaveSurfer needs a URL with HTTP Range support; the
  engine serves only files that exist in its `tracks` table (by id, never by
  path), which is a tighter scope than Tauri's asset protocol over whole
  music folders.
- **Progress streaming**: Server-Sent Events are simpler than multiplexing
  notifications over stdio.

Security surface introduced and how it is closed:

| Risk | Mitigation |
|---|---|
| Other local processes call the API | 256-bit random bearer token per launch, passed only via the Tauri handshake |
| DNS rebinding from a web page | bind 127.0.0.1 only; reject requests whose `Host` is not `127.0.0.1:<port>`/`localhost:<port>` |
| Arbitrary file read via audio endpoint | audio served by track id only; path must still be under an enabled library root |
| CORS | only the Tauri origin (and the Vite dev origin in dev builds) is allowed |

`EventSource` cannot set headers, so the SSE endpoint and `<audio>` element accept
the token as a query parameter. That token is per-launch and never persisted.

### Why Python for analysis

The MIR ecosystem (librosa, numpy/scipy, future ONNX models) is in Python, and
analysis quality is the product. The cost is **packaging**: a frozen Python
runtime with numpy/scipy/numba is ~150–250 MB and every `.so`/`.dylib` must be
signed for macOS notarization. That cost is accepted and planned for (§9).
Rewriting the DSP in Rust is a credible v2 optimisation once algorithms are
stable, not before.

## 3. Analysis pipeline (per track)

```
file ──ffmpeg──► float32 stereo @ 44.1 kHz ──► loudness (BS.1770-4 K-weighting,
                         │                       integrated, LRA, sample/true peak)
                         ├─► mono @ 22.05 kHz ──► onset envelope ──► tempo + beat phase
                         │                     ├─► HPSS ──► chroma(CQT) ──► key
                         │                     ├─► STFT ──► spectral + band energies, MFCC
                         │                     └─► bar-level self-similarity (repetition)
                         └─► waveform peaks (min/max, 3-band RMS)
measured features ──► heuristic profile v0 (estimates + confidence + explanation)
measured features ──► feature vector (float32) for similarity
```

All methods, constants and their known failure modes are documented in
[`ANALYSIS_METHODS.md`](ANALYSIS_METHODS.md). Each result row records
`analyzer_version`; bumping it marks tracks for re-analysis without discarding
user overrides.

## 4. Data model

The SQLite schema lives in `engine/strata_engine/migrations/` and is
documented in [`SCHEMA.md`](SCHEMA.md). Key principles:

- `tracks` holds file identity and read-only tag metadata.
- `analysis` holds **measured** values only.
- `profiles` holds **estimated** values with `confidence`, `source` and an
  `explanation` (which measured inputs produced the estimate).
- `overrides` holds user corrections keyed by `(track_id, field)`.
  Effective value = override ?? estimate. Re-analysis never touches overrides.
- Identity across moves/renames uses a fast content hash
  (`blake2b(size ‖ first 256 KiB ‖ last 256 KiB)`), so moving a folder keeps
  analysis and corrections.

## 5. Background jobs

- One job at a time per kind (`scan`, `analyze`); jobs are rows in `jobs`.
- Per-track state lives in `tracks.analysis_status`
  (`pending → queued → running → done | error`). On engine start, `queued`/`running`
  rows are reset to `pending` → **crash recovery is automatic and idempotent**.
- Pause stops dispatching new tracks; in-flight tracks finish (a track is
  ~1–4 s of CPU). Cancel drains the queue and marks the job `cancelled`.
- Errors are recorded per track (`job_errors`, `tracks.analysis_error`) and
  never stop the job. Corrupt files are a normal condition, not an exception.
- Progress is pushed over SSE (`/api/events`) at most 10×/s.

## 6. Similarity & compatibility

- **v0 (MVP)**: handcrafted feature vector (timbre, spectral balance, rhythm,
  tonal summary) z-scored across the library, cosine similarity, brute force in
  numpy. 20k tracks × ~90 dims = 7 MB, query < 10 ms. No ANN index needed yet.
- **v1**: learned audio embeddings (see `LICENSING.md` for which models are
  commercially usable), computed by ONNX Runtime in the same worker pool and
  stored in `embeddings`. The UI keeps both and labels which one ranked a result.
- **Compatibility** is an explainable weighted sum (tempo, key, energy,
  timbre, groove) with user-editable weights. Every score is returned with its
  per-component breakdown.

## 7. Set composer

Constrained beam search (default width 48) over slot positions:

- Targets: duration, BPM start→end, energy curve (preset or custom points).
- Constraints: locked tracks (fixed positions), artist minimum gap, vocal
  preference, genre filter, track exclusion.
- Objective per step: transition compatibility + closeness to target
  energy/BPM at that point in time − penalties.
- **Regenerate section** re-runs the search for slots `[a, b)` with the
  surrounding tracks fixed, including the transition *into* slot `b`.
- Deterministic given a seed; "regenerate" changes the seed and excludes the
  previous picks for that section.

Every placed track carries the reason it was chosen (score breakdown), so the
DJ can disagree with the reasoning rather than with a black box.

## 8. Frontend

- React 18 + TypeScript + Vite. No global state library: a small query cache
  hook over the engine API and URL-hash routing.
- Virtualised track table (fixed row height, windowed rendering) to remain
  fluid at 50k rows.
- Keyboard: `g` then `d/l/a/c/s/v/,` to navigate sections, `/` focuses search,
  `j/k` move selection, `Enter` opens analysis, `Space` play/pause,
  `x` add to set, `l` lock in composer. All interactive controls are reachable
  by Tab with visible focus rings; colour is never the only carrier of meaning
  (measured/estimated also differ by label and shape).
- Fonts bundled locally (`@fontsource`), no network requests at runtime.

## 9. Build & distribution (macOS first)

1. `engine`: PyInstaller **onedir** build → copied into the Tauri bundle's
   `Resources/engine/`. (Onefile is rejected: 2–5 s cold-start unpacking on
   every launch and Gatekeeper friction.)
2. FFmpeg: an **LGPL-only** static build (no `--enable-gpl`/`--enable-nonfree`)
   shipped as a separate executable in `Resources/engine/bin/`.
3. Sign every Mach-O inside the bundle (inside-out), then the app, with
   hardened runtime. `librosa` depends on `numba`, which JIT-compiles: the
   engine needs `com.apple.security.cs.allow-jit` and
   `com.apple.security.cs.allow-unsigned-executable-memory`. Notarize with
   `notarytool`, staple.
4. Distribute outside the Mac App Store first: the App Store sandbox makes
   recursive access to arbitrary music folders and spawning a Python runtime
   painful (security-scoped bookmarks would be required for every root).
5. Universal binary is not practical for the Python side; ship separate
   arm64 and x86_64 builds.

Windows (phase 3): same engine (PyInstaller), MSI via Tauri, Authenticode
signing, WebView2 runtime bootstrap. Path handling already uses `pathlib`;
the main risks are long paths (>260 chars) and non-UTF-8 legacy tags.

## 10. Known risks (ranked)

1. **Licensing of analysis components** (see `LICENSING.md`). Essentia is
   AGPL-3.0; most Essentia-TensorFlow models are CC BY-NC-SA. Shipping either
   in a closed-source commercial product without a commercial licence is not
   possible. The MVP therefore uses no Essentia code.
2. **Heuristic perceptual profiles will disagree with DJs.** That is expected;
   they are labelled as estimates, editable, and the correction data is the
   path to a calibrated model.
3. **Packaging size and notarization** of the Python engine.
4. **Tempo octave errors** on half-time/breakbeat material; mitigated by a
   configurable tempo range prior and surfaced confidence.
