#!/bin/bash
# Builds dist/Tavuro.app and release/Tavuro-Mac.zip on a Mac with Python 3.14 and Homebrew's mpv.
# The app runs on the kind of Mac it was built on (Apple silicon or Intel), without Homebrew.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -e "$(brew --prefix)/lib/libmpv.dylib" ]; then
    echo "mpv is missing: brew install mpv" >&2
    exit 1
fi
if [ ! -x .venv/bin/python ]; then
    "${PYTHON:-python3}" -m venv .venv
fi
.venv/bin/pip install --quiet -r requirements.txt

rm -rf build/mac dist release/Tavuro-Mac.zip
mkdir -p build/mac/Tavuro.iconset release
QT_QPA_PLATFORM=offscreen .venv/bin/python tools/make_icon.py build/mac/Tavuro.iconset
iconutil -c icns -o build/mac/Tavuro.icns build/mac/Tavuro.iconset

.venv/bin/python -m PyInstaller --noconfirm --clean installer/Tavuro-mac.spec
codesign --verify --deep --strict dist/Tavuro.app

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/Tavuro"
ditto dist/Tavuro.app "$stage/Tavuro/Tavuro.app"
cp installer/mac-read-me.txt "$stage/Tavuro/START HERE.txt"
# ditto keeps the links and permissions inside the app, which its signature needs.
ditto -c -k --sequesterRsrc --keepParent "$stage/Tavuro" release/Tavuro-Mac.zip
du -h release/Tavuro-Mac.zip
