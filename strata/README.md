# STRATA

Local-first music intelligence and DJ set composition for underground house, techno,
tech-house and progressive house. STRATA works alongside Rekordbox and other DJ
software. It does not replace them.

> **Status: MVP (M1).** Scanning, metadata, DSP analysis, waveform, editable profiles,
> similarity, compatibility, set composer and M3U8/CSV export all work end to end.
> Perceptual profiles are **uncalibrated heuristics** that are labelled as such in the
> UI. Accuracy has only been checked on synthetic audio. See
> [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) for what is verified and what is not.

## Principles (enforced in code)

- **No fabricated analysis.** Every value is measured, estimated (with confidence) or
  user-set, and the UI shows which. If a feature can't be computed it is `null`, never a
  placeholder. Vocal intensity is `null` until a real model ships.
- **Read-only on your music.** Audio files and DJ-software databases are never written.
  Files are opened read-only and STRATA stores its data in its own app-data folder.
- **Nothing leaves the machine.** The engine binds to `127.0.0.1` behind a per-launch
  token and makes no outbound requests.

## Layout

```
strata/
  docs/       ARCHITECTURE, SCHEMA, ROADMAP, ACCEPTANCE, ANALYSIS_METHODS, LICENSING
  engine/     Python analysis engine (FastAPI on localhost, SQLite, process-pool jobs)
    strata_engine/   source
    tests/           pytest suite (synthetic audio with known ground truth)
    tools/           make_demo_library.py (synthetic demo music for dev/E2E)
    packaging/       PyInstaller spec for the bundled engine
  app/        Tauri 2 + React/TypeScript desktop app
    src/             UI
    src-tauri/       Rust shell: spawns and supervises the engine, native dialogs
    e2e/             Playwright workflow script
  scripts/    dev.sh, test.sh, build-engine.sh
```

## Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.11+ | engine |
| FFmpeg | 6+ | on `PATH` for dev, or set `STRATA_FFMPEG`. Ship an **LGPL** build ([docs/LICENSING.md](docs/LICENSING.md)) |
| Node | 20+ | frontend |
| Rust | stable | Tauri shell |
| macOS | Xcode CLT | Linux needs `libwebkit2gtk-4.1-dev` (and related packages) for the shell |

## Development

```bash
# 1. Engine
cd engine
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'

# 2. Frontend
cd ../app && npm ci

# 3a. Run the full desktop app (the Tauri shell spawns engine/.venv automatically)
npm run tauri dev

# 3b. Or work in a plain browser (faster UI iteration)
../scripts/dev.sh        # engine on :8765 with token "dev" + Vite on :5173
# open http://localhost:5173/?engine=http://127.0.0.1:8765&token=dev
```

The browser mode has no native folder picker, so type the folder path in Settings.

Synthetic demo music, for UI work without copyrighted files:

```bash
engine/.venv/bin/python engine/tools/make_demo_library.py ~/strata-demo-music
```

## Tests

```bash
scripts/test.sh          # engine pytest + frontend typecheck + vitest
```

The engine suite synthesizes tracks with known tempo, key and structure, encodes them
into every supported container (FLAC/WAV/AIFF/MP3/AAC/ALAC), and checks the DSP,
scanner (including move detection), jobs (pause/cancel/crash recovery), API security,
composer and exports.

End-to-end UI workflow (scan → analyse → profile edit → compare → compose →
lock/regenerate → save → export):

```bash
cd engine && .venv/bin/python -m strata_engine --port 8765 --token dev --dev --data-dir /tmp/strata-e2e &
cd ../app && npm run build && npx vite preview --port 4173 &
DEMO_MUSIC=~/strata-demo-music node e2e/workflow.cjs   # needs Playwright + Chromium
```

## Install on your own Mac (no Terminal afterwards)

Once the prerequisites above are installed, double-click **`Build STRATA.command`** in
Finder. It builds the engine and app, installs `STRATA.app` in `/Applications` and opens it.
From then on, launch STRATA from Launchpad, Spotlight or the Dock like any app. Run the
script again after pulling updates. If a build fails, a dialog appears and the full output
is in `build.log`. The engine's runtime log is in
`~/Library/Application Support/audio.strata.app/engine.log`.

This build is for your own machine only: it is unsigned, so it can't be distributed.

## Release build (macOS)

```bash
STRATA_BUNDLE_FFMPEG=/path/to/lgpl/ffmpeg scripts/build-engine.sh   # → engine/dist/strata-engine/
cd app && npm run tauri build -- --config src-tauri/tauri.release.conf.json
```

Signing and notarisation need an Apple Developer ID. Set `APPLE_SIGNING_IDENTITY`,
`APPLE_ID`, `APPLE_PASSWORD` and `APPLE_TEAM_ID` as described in the Tauri docs. The
engine bundle uses the JIT entitlements in `src-tauri/entitlements.plist` because numba
needs them. That requirement goes away once the librosa dependency is removed (ROADMAP
M2). **macOS signing and notarisation have not been verified yet.**

## Documentation

- [Architecture](docs/ARCHITECTURE.md): process model, security, pipeline, jobs, risks
- [Schema](docs/SCHEMA.md): SQLite tables and invariants
- [Analysis methods](docs/ANALYSIS_METHODS.md): every algorithm, its parameters and limits
- [Licensing](docs/LICENSING.md): dependency licences and commercial distribution
- [Roadmap](docs/ROADMAP.md) and [Acceptance criteria](docs/ACCEPTANCE.md)

## Licence

Proprietary. All rights reserved. Third-party notices are listed in [docs/LICENSING.md](docs/LICENSING.md).
