#!/bin/bash
# Tries dist/Tavuro.app the way a new user's Mac would: with Homebrew out of the way. For a throwaway Mac only (GitHub's):
# it writes to this account's Tavuro folder, settings and keychain.
set -uo pipefail
cd "$(dirname "$0")/.."
if [ "${GITHUB_ACTIONS:-}" != true ]; then
    echo "Only for GitHub's Macs: it would change your own Tavuro library." >&2
    exit 1
fi

out="$PWD/build/check"
app="$PWD/dist/Tavuro.app"
data="$HOME/Library/Application Support/Tavuro"
brew="$(brew --prefix)"
failed=0
check() { if eval "$2"; then echo "ok      $1"; else echo "FAILED  $1"; failed=1; fi; }
# wait_for <seconds> <condition>: goes on as soon as the condition is true
wait_for() { for ((i = 0; i < $1 * 2; i++)); do eval "$2" && return; sleep 0.5; done; return 1; }
rm -rf "$out"; mkdir -p "$out/web"

ffmpeg -loglevel error -f lavfi -i testsrc2=s=1920x1080:r=25 -f lavfi -i sine=frequency=440 -t 60 \
    -c:v libx264 -preset ultrafast -pix_fmt yuv420p -g 50 -c:a aac -f mpegts "$out/web/test.ts"
.venv/bin/python tools/mac_test_library.py "$out/web/test.m3u" http://127.0.0.1:8765/test.ts
/usr/bin/python3 -m http.server 8765 --bind 127.0.0.1 --directory "$out/web" >/dev/null 2>&1 &
server=$!

sudo mv "$brew" "$brew.away"
open "$app"
log="$data/logs/tavuro.log"
wait_for 40 'grep -q "Stream 1920x1080" "$log" 2>/dev/null'
wait_for 20 'defaults read com.tavuro.Tavuro 2>/dev/null | grep -q "update.last_check"'
sleep 2
pid="$(pgrep -f "$app/Contents/MacOS/Tavuro" | head -1)"
screencapture -x "$out/app.png"
cp "$data/logs/"* "$out/" 2>/dev/null
defaults read com.tavuro.Tavuro > "$out/settings.txt" 2>&1
[ -n "$pid" ] && lsof -p "$pid" | awk '$4 == "txt"' > "$out/loaded.txt"

check "the app is running" '[ -n "$pid" ]'
check "it played the video" 'grep -q "Stream 1920x1080" "$log"'
check "no errors in its log" '! grep -E "ERROR|Traceback" "$log"'
check "it never froze" '! grep -q "Freeze at" "$data/logs/freeze.log"'
check "it reached GitHub over https" 'grep -q "update/last_check\|update.last_check" "$out/settings.txt"'
check "the login is encrypted with a key from the keychain" \
    '/usr/bin/python3 -c "import sqlite3,sys; sys.exit(not sqlite3.connect(sys.argv[1]).execute(\"SELECT password FROM sources\").fetchone()[0].startswith(\"kr1:\"))" "$data/library.db"'
check "it loads nothing from outside the app" \
    '! grep -v -E "$app/|/System/|/usr/lib/|/usr/share/|/Library/Caches|/private/var/|/Library/Preferences|$HOME/Library" "$out/loaded.txt"'
[ -n "$pid" ] && osascript -e 'tell application "Tavuro" to quit'
check "it quits" 'wait_for 10 "! kill -0 $pid 2>/dev/null"'

# The window that Dolby Vision titles use.
VK_DRIVER_FILES="$app/Contents/Frameworks/MoltenVK_icd.json" "$app/Contents/Frameworks/mpv" --no-config \
    --force-window=yes --fs --vo=gpu-next --gpu-context=macvk --hwdec=auto-safe --log-file="$out/mpv-window.log" \
    http://127.0.0.1:8765/test.ts > /dev/null 2>&1 &
mpv=$!
wait_for 15 'grep -q "first video frame" "$out/mpv-window.log" 2>/dev/null'
sleep 2
screencapture -x "$out/mpv-window.png"
if grep -q "Apple Paravirtual device" "$out/mpv-window.log"; then
    # The virtual graphics of GitHub's Macs crash at the first frame, so only the opening counts there.
    check "the Dolby Vision window opens" 'grep -q "VO: \[gpu-next\]" "$out/mpv-window.log"'
else
    check "the Dolby Vision window plays" 'kill -0 $mpv && grep -q "VO: \[gpu-next\]" "$out/mpv-window.log"'
fi
kill $mpv 2>/dev/null

# What people see after downloading it.
cp -R "$app" "$HOME/Downloads/Tavuro.app"
xattr -w com.apple.quarantine "0081;$(printf %x "$(date +%s)");Safari;" "$HOME/Downloads/Tavuro.app"
spctl -a -vv "$HOME/Downloads/Tavuro.app" > "$out/gatekeeper.txt" 2>&1
open "$HOME/Downloads/Tavuro.app"
sleep 5
screencapture -x "$out/first-open.png"

sudo mv "$brew.away" "$brew"
kill $server
exit $failed
