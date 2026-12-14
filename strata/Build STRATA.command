#!/bin/bash
# Double-click in Finder to build STRATA.app and install it in /Applications.
# Needs (once): Xcode command-line tools, Homebrew python@3.12 + node + ffmpeg, Rust via rustup.
# Takes ~10 minutes the first time, ~3 minutes after that. Output is logged to build.log.

ROOT="$(cd "$(dirname "$0")" && pwd)"
LOG="$ROOT/build.log"
cd "$ROOT" || exit 1
exec > >(tee "$LOG") 2>&1

export PATH="$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

fail() {
  echo
  echo "BUILD FAILED: $1"
  echo "Full log: $LOG"
  osascript -e "display alert \"STRATA build failed\" message \"$1

The full log is in strata/build.log. Send its last lines to get help.\" as critical" >/dev/null 2>&1
  exit 1
}

step() { echo; echo "==> $1"; }

step "Checking tools"
xcode-select -p >/dev/null 2>&1 || fail "Xcode command-line tools are missing. Run: xcode-select --install"
command -v cargo >/dev/null || fail "Rust is missing. Install it from https://rustup.rs"
command -v npm   >/dev/null || fail "Node is missing. Run: brew install node"
command -v ffmpeg >/dev/null || fail "FFmpeg is missing. Run: brew install ffmpeg"
echo "cargo $(cargo --version | cut -d' ' -f2), node $(node --version), $(ffmpeg -version | head -1 | cut -d' ' -f1-3)"

step "Building the analysis engine (Python, a few minutes)"
"$ROOT/scripts/build-engine.sh" || fail "The analysis engine did not build."

step "Installing interface dependencies"
cd "$ROOT/app" || exit 1
npm ci --no-audit --no-fund || fail "npm install failed."

step "Building STRATA.app (Rust, several minutes the first time)"
npm run tauri build -- --bundles app --config src-tauri/tauri.release.conf.json \
  || fail "The app bundle did not build."

APP="$ROOT/app/src-tauri/target/release/bundle/macos/STRATA.app"
[ -d "$APP" ] || fail "Build finished but STRATA.app was not found."

step "Installing to /Applications"
DEST="/Applications/STRATA.app"
if [ ! -w /Applications ]; then DEST="$HOME/Applications/STRATA.app"; mkdir -p "$HOME/Applications"; fi
osascript -e 'tell application "STRATA" to quit' >/dev/null 2>&1
rm -rf "$DEST"
ditto "$APP" "$DEST" || fail "Could not copy STRATA.app to $(dirname "$DEST")."

echo
echo "Done: $DEST"
echo "Open it from Launchpad, Spotlight (Cmd+Space, type STRATA) or the Applications folder."
open "$DEST"
