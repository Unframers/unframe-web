# Dependency licences & commercial distribution

Status: engineering review, **not legal advice**. Have counsel confirm before
the first paid release. Versions as installed 2026-12.

## Verdict

The MVP stack is distributable in a closed-source commercial product **if**
FFmpeg is shipped as an LGPL-only build and LGPL libraries remain replaceable
shared libraries (PyInstaller onedir satisfies this). Two components named in
the original brief are **not** commercially usable as-is and were left out
of the MVP on purpose:

| Component | Licence | Problem | Decision |
|---|---|---|---|
| **Essentia** (C++/Python) | AGPL-3.0 (commercial licence sold by UPF/MTG) | AGPL would require releasing STRATA's source under AGPL | Not used. Revisit only with a commercial licence; the analyser interface (`analyze_audio`) allows plugging it in as an alternate backend |
| **Essentia-TensorFlow models** (Discogs-EffNet, mood/genre heads, etc.) | Mostly CC BY-NC-SA 4.0 | Non-commercial | Not used. Commercial terms on request from MTG |
| **mutagen** (common tag library) | GPL-2.0+ | Copyleft over the frozen application | Replaced by tinytag (MIT) |

## Shipped components

| Component | Licence | Obligations |
|---|---|---|
| Tauri, tauri-plugin-dialog | MIT / Apache-2.0 | notices |
| React, React DOM | MIT | notice |
| WaveSurfer.js | BSD-3-Clause | notice |
| Space Grotesk, IBM Plex Mono (@fontsource) | SIL OFL 1.1 | ship licence; fonts may not be sold standalone |
| Python runtime | PSF | notice |
| NumPy, SciPy, scikit-learn | BSD-3-Clause | notices (SciPy/NumPy wheels bundle OpenBLAS: BSD-3; gfortran runtime: GPL with runtime exception) |
| librosa | ISC | notice |
| numba / llvmlite (LLVM inside) | BSD-2 / Apache-2.0 with LLVM exception | notices |
| soundfile + libsndfile | BSD-3 + **LGPL-2.1** | keep as separate shared library; provide licence and relinking info |
| python-soxr + libsoxr | **LGPL-2.1+** | same as above |
| audioread, lazy_loader, pooch, msgpack, platformdirs | MIT / BSD / Apache-2.0 | notices |
| tinytag | MIT | notice |
| FastAPI, Starlette, uvicorn, pydantic, anyio | MIT / BSD-3 | notices |
| PyInstaller | GPL-2.0 **with bootloader exception** | exception explicitly permits distributing non-free frozen apps |
| SQLite | Public domain | none |
| **FFmpeg** | LGPL-2.1+ **only if built without `--enable-gpl` / `--enable-nonfree`** | ship our own build; publish its exact configure line and source offer. The distro FFmpeg used in development (Ubuntu, Homebrew) is GPL — never bundle it |

Generate the full third-party notice file at release time
(`pip-licenses --format=markdown --with-urls` and `npx license-checker --production`,
plus `cargo about` for Rust crates) and ship it in the app's About panel.

## Codec patents (separate from copyright)

* MP3: patents expired (2017).
* FLAC, ALAC, WAV/AIFF PCM: royalty-free.
* **AAC decoding**: may still be subject to patent-pool licensing in some
  jurisdictions. Recommended mitigation on macOS: build FFmpeg with
  AudioToolbox and decode AAC/ALAC with `aac_at`/`alac_at` (Apple's licensed
  OS decoders) instead of shipping FFmpeg's native AAC decoder. On Windows use
  Media Foundation decoders similarly. Confirm with counsel.

## Audio-embedding models (M3 candidates)

Verify the *weights* licence, not just the code licence, and the training-data
terms, before shipping any model:

| Model | Code / weights licence (to verify at adoption) | Notes |
|---|---|---|
| OpenL3 | MIT | music-trained variant available; heavy TF dependency → export to ONNX |
| LAION-CLAP | CC0-1.0 repo (check each checkpoint) | text-audio joint space enables "describe the vibe" search |
| MusiCNN | ISC | small, music-specific tags |
| MERT | CC BY-NC 4.0 | **non-commercial — excluded** |
| Essentia Discogs-EffNet | CC BY-NC-SA 4.0 | **non-commercial without MTG licence** |

## DJ software

* STRATA never reads or writes rekordbox/Serato/Traktor databases. rekordbox's
  `master.db` is encrypted and undocumented; writing it risks corrupting a
  DJ's library. Integration uses documented interchange formats: M3U8 now;
  rekordbox XML, Traktor NML and Serato crates in M5, each verified against
  named vendor versions before release.
* Do not use vendor trademarks in product naming or marketing beyond
  nominative "works with" statements.
