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
failed=0
# limit <seconds> <command>: stops a command that waits for a click nobody makes here. macOS 15 has no "timeout".
limit() {
    /usr/bin/perl -e 'alarm shift; exec @ARGV or exit 127' "$@"
    local code=$?
    [ $code -ne 142 ] || echo "stopped after $1 seconds: ${*:2}" >&2
    return $code
}
check() { if eval "$2"; then echo "ok      $1"; else echo "FAILED  $1"; failed=1; fi; }
# wait_for <seconds> <condition>: goes on as soon as the condition is true
wait_for() { local end=$((SECONDS + $1)); until eval "$2"; do ((SECONDS < end)) || return 1; sleep 0.5; done; }
brew="$(limit 30 brew --prefix)"
rm -rf "$out"; mkdir -p "$out/web"

limit 45 ffmpeg -nostdin -loglevel error -f lavfi -i testsrc2=s=1920x1080:r=25 -f lavfi -i sine=frequency=440 -t 60 \
    -c:v libx264 -preset ultrafast -pix_fmt yuv420p -g 50 -c:a aac -f mpegts "$out/web/test.ts"
limit 30 .venv/bin/python tools/mac_test_library.py "$out/web/test.m3u" http://127.0.0.1:8765/test.ts
/usr/bin/python3 -m http.server 8765 --bind 127.0.0.1 --directory "$out/web" >/dev/null 2>&1 &
server=$!

sudo -n mv "$brew" "$brew.away"
limit 30 open "$app"
log="$data/logs/tavuro.log"
wait_for 40 'grep -q "Stream 1920x1080" "$log" 2>/dev/null'
wait_for 20 'limit 5 defaults read com.tavuro.Tavuro 2>/dev/null | grep -q "update.last_check"'
sleep 2
pid="$(pgrep -f "$app/Contents/MacOS/Tavuro" | head -1)"
limit 15 screencapture -x "$out/app.png"
cp "$data/logs/"* "$out/" 2>/dev/null
limit 5 defaults read com.tavuro.Tavuro > "$out/settings.txt" 2>&1
[ -n "$pid" ] && limit 15 lsof -p "$pid" | awk '$4 == "txt"' > "$out/loaded.txt"
[ $? -ne 142 ] || rm -f "$out/loaded.txt"  # half a list proves nothing

check "the app is running" '[ -n "$pid" ]'
check "it played the video" 'grep -q "Stream 1920x1080" "$log"'
check "no errors in its log" '! grep -E "ERROR|Traceback" "$log"'
check "it never froze" '! grep -q "Freeze at" "$data/logs/freeze.log"'
check "it reached GitHub over https" 'grep -q "update/last_check\|update.last_check" "$out/settings.txt"'
check "the login is encrypted with a key from the keychain" \
    'limit 15 /usr/bin/python3 -c "import sqlite3,sys; sys.exit(not sqlite3.connect(sys.argv[1]).execute(\"SELECT password FROM sources\").fetchone()[0].startswith(\"kr1:\"))" "$data/library.db"'
check "it loads nothing from outside the app" \
    '[ -s "$out/loaded.txt" ] && ! grep -v -E "$app/|/System/|/usr/lib/|/usr/share/|/Library/Caches|/private/var/|/Library/Preferences|$HOME/Library" "$out/loaded.txt"'
# osascript says "User canceled" even when it works: Qt tells macOS to wait, and then closes the app itself.
[ -n "$pid" ] && limit 20 osascript -e 'tell application "Tavuro" to quit'
check "it quits" '[ -n "$pid" ] && wait_for 10 "! kill -0 $pid 2>/dev/null"'
check "it closed normally, without a crash" \
    'grep -q "Tavuro closed" "$log" && [ -f "$data/logs/crash.log" ] && ! grep "Fatal Python error" "$data/logs/crash.log"'
cp "$data/logs/"* "$out/" 2>/dev/null

# The window that Dolby Vision titles use.
VK_DRIVER_FILES="$app/Contents/Frameworks/MoltenVK_icd.json" "$app/Contents/Frameworks/mpv" --no-config \
    --force-window=yes --fs --vo=gpu-next --gpu-context=macvk --hwdec=auto-safe --log-file="$out/mpv-window.log" \
    http://127.0.0.1:8765/test.ts > /dev/null 2>&1 &
mpv=$!
wait_for 15 'grep -q "first video frame" "$out/mpv-window.log" 2>/dev/null'
sleep 2
limit 15 screencapture -x "$out/mpv-window.png"
if grep -q "Apple Paravirtual device" "$out/mpv-window.log"; then
    # The virtual graphics of GitHub's Macs crash at the first frame, so only the opening counts there.
    check "the Dolby Vision window opens" 'grep -q "VO: \[gpu-next\]" "$out/mpv-window.log"'
else
    check "the Dolby Vision window plays" 'kill -0 $mpv && grep -q "VO: \[gpu-next\]" "$out/mpv-window.log"'
fi
kill $mpv 2>/dev/null

# What people see after downloading it. macOS verifies the app, then warns about it, and "open" waits for the answer: take
# the picture meanwhile.
cp -R "$app" "$HOME/Downloads/Tavuro.app"
xattr -w com.apple.quarantine "0081;$(printf %x "$(date +%s)");Safari;" "$HOME/Downloads/Tavuro.app"
limit 30 spctl -a -vv "$HOME/Downloads/Tavuro.app" > "$out/gatekeeper.txt" 2>&1
limit 45 open "$HOME/Downloads/Tavuro.app" &
opening=$!
sleep 30
limit 15 screencapture -x "$out/first-open.png"
wait $opening

sudo -n mv "$brew.away" "$brew"
kill $server
exit $failed
