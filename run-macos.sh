#!/bin/bash
set -e
cd "$(dirname "$0")"

if ! command -v brew >/dev/null 2>&1; then
    echo "Homebrew is needed first: install it from https://brew.sh, then run this again."
    exit 1
fi
BREW="$(brew --prefix)"

if [ ! -x "$BREW/bin/python3.13" ] || [ ! -e "$BREW/lib/libmpv.dylib" ]; then
    echo "== Installing Python 3.13 and mpv with Homebrew"
    brew install python@3.13 mpv
fi

if [ ! -x .venv/bin/python ]; then
    echo "== Setting up StreamPilot's Python packages (first run only)"
    "$BREW/bin/python3.13" -m venv .venv
    .venv/bin/pip install --quiet -r requirements.txt
fi

DYLD_FALLBACK_LIBRARY_PATH="$BREW/lib" exec .venv/bin/python main.py "$@"
