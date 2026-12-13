#!/usr/bin/env bash
# Run engine + UI in a browser (no Rust toolchain needed):
#   scripts/dev.sh      → open http://localhost:5173/?token=dev
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/engine"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -q -e ".[dev]"; }
.venv/bin/python -m strata_engine --port 8765 --token dev --dev --data-dir "${STRATA_DATA_DIR:-$ROOT/.devdata}" &
ENGINE=$!
trap 'kill $ENGINE 2>/dev/null' EXIT
cd "$ROOT/app"
[ -d node_modules ] || npm ci
npm run dev
