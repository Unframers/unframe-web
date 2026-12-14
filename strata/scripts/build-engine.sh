#!/usr/bin/env bash
# Freeze the Python engine into engine/dist/strata-engine (PyInstaller onedir).
# Uses its own virtualenv (engine/.buildvenv) so a broken dev .venv can't break releases.
# Optional: STRATA_BUNDLE_FFMPEG=/path/to/lgpl/ffmpeg  APPLE_SIGNING_IDENTITY="Developer ID Application: ..."
#           STRATA_PYTHON=/path/to/python3.11+
set -euo pipefail
cd "$(dirname "$0")/../engine"

pick_python() {
  for c in "${STRATA_PYTHON:-}" python3.12 python3.13 python3.11 \
           /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.13 /opt/homebrew/bin/python3.11 \
           /usr/local/bin/python3.12 /usr/local/bin/python3.13 /usr/local/bin/python3.11 python3; do
    [ -n "$c" ] || continue
    if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] < (3,14) else 1)' 2>/dev/null; then
      command -v "$c"; return 0
    fi
  done
  return 1
}

VENV=.buildvenv
if ! "$VENV/bin/python" -c 'import encodings' >/dev/null 2>&1; then
  PY="$(pick_python)" || { echo "Need Python 3.11-3.13 (e.g. brew install python@3.12)" >&2; exit 1; }
  echo "Creating build environment with $PY"
  rm -rf "$VENV"
  "$PY" -m venv "$VENV"
fi
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q -e "." "pyinstaller>=6.6"
cd packaging
../$VENV/bin/pyinstaller --noconfirm --clean --log-level WARN --distpath ../dist --workpath ../build strata-engine.spec
# Smoke test: the frozen engine must at least start and print its version.
../dist/strata-engine/strata-engine --version
echo "Engine built: $(cd ../dist/strata-engine && pwd)"
