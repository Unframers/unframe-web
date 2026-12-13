#!/usr/bin/env bash
# Freeze the Python engine into engine/dist/strata-engine (onedir).
# Optional: STRATA_BUNDLE_FFMPEG=/path/to/lgpl/ffmpeg  APPLE_SIGNING_IDENTITY="Developer ID Application: ..."
set -euo pipefail
cd "$(dirname "$0")/../engine"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -e ".[dev]" "pyinstaller>=6.6"
cd packaging
../.venv/bin/pyinstaller --noconfirm --clean --distpath ../dist --workpath ../build strata-engine.spec
echo "Engine built: $(cd ../dist/strata-engine && pwd)"
