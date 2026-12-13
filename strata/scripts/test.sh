#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
(cd "$ROOT/engine" && .venv/bin/python -m pytest -p no:warnings)
(cd "$ROOT/app" && npx tsc --noEmit -p . && npx vitest run)
