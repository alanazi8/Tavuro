#!/bin/bash
# Run StreamPilot on macOS from this source folder: no app download, so no Apple signing or Gatekeeper prompt.
# First run sets everything up (a few minutes); later runs just start the app.
#   bash run-macos.sh
set -e
cd "$(dirname "$0")"

if ! command -v brew >/dev/null 2>&1; then
    echo "Homebrew is needed first: install it from https://brew.sh, then run this again."
    exit 1
fi
BREW="$(brew --prefix)"   # /opt/homebrew on Apple Silicon, /usr/local on Intel Macs

if [ ! -x "$BREW/bin/python3.13" ] || [ ! -e "$BREW/lib/libmpv.dylib" ]; then
    echo "== Installing Python 3.13 and mpv with Homebrew"
    brew install python@3.13 mpv
fi

if [ ! -x .venv/bin/python ]; then
    echo "== Setting up StreamPilot's Python packages (first run only)"
    "$BREW/bin/python3.13" -m venv .venv
    .venv/bin/pip install --quiet -r requirements.txt
fi

# python-mpv finds Homebrew's libmpv here.
DYLD_FALLBACK_LIBRARY_PATH="$BREW/lib" exec .venv/bin/python main.py "$@"
