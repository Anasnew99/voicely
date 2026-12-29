#!/usr/bin/env bash
# Presses the real shortcut in an invisible GNOME session and checks what gets
# typed. Your desktop, settings and microphone are not touched.
# Needs an installed venv and model: set VOICELY_HOME if they are elsewhere.
# Set SPEECH to cohere-nano or whisper to choose the speech model.
#
#   tests/e2e.sh speech.wav [dictation|rewriting]
#
# The WAV needs 3 or more seconds of clear English speech. The two parts are
# independent, so they can run at the same time. Without one, both run.
set -euo pipefail
case "$#${2:-}" in 1 | 2dictation | 2rewriting) ;; *) sed -n '2,11s/^# \{0,1\}//p' "$0"; exit 2 ;; esac
export PART="${2:-}"
wav="$(readlink -f "$1")"
cd "$(dirname "$(readlink -f "$0")")/.."
export REPO="$PWD" INSTALLED="${VOICELY_HOME:-$HOME/.local/share/voicely}"
export WORK="$(mktemp -d)"
# The test session may take a moment to let go of its folder.
trap 'rm -rf "$WORK" 2>/dev/null || { sleep 2; rm -rf "$WORK"; } || true' EXIT

mkdir -p "$WORK"/{data/gnome-shell/extensions,config,cache} && mkdir -m 700 "$WORK/run"
ln -s "$INSTALLED" "$WORK/data/voicely"
extension="$WORK/data/gnome-shell/extensions/voicely@anasnew99.github.io"
cp -r extension "$extension"
glib-compile-schemas "$extension/schemas"
ffmpeg -v error -i "$wav" -ac 1 -ar 16000 -af apad=whole_dur=30 "$WORK/speech.wav"

export VOICELY_RECORD_COMMAND="[\"ffmpeg\",\"-v\",\"error\",\"-re\",\"-i\",\"$WORK/speech.wav\",\"-f\",\"s16le\",\"-\"]"
export XDG_DATA_HOME="$WORK/data" XDG_CONFIG_HOME="$WORK/config" XDG_CACHE_HOME="$WORK/cache" XDG_RUNTIME_DIR="$WORK/run"
export PYTHONDONTWRITEBYTECODE=1
unset WAYLAND_DISPLAY DISPLAY DBUS_SESSION_BUS_ADDRESS
mkdir -p "$WORK/config/voicely" "$WORK/bin"
# Rewriting uses a stand-in for `claude` that answers in capitals.
cat > "$WORK/bin/claude" <<'EOF'
#!/usr/bin/python3
import json, sys, time
if sys.argv[1:3] == ["auth", "status"]:
    print('{"loggedIn": true}'); sys.exit()
text = json.loads(sys.stdin.readline())["message"]["content"]
time.sleep(1)
text = text.split("<text>\n")[1].split("\n</text>")[0].upper()
print(json.dumps({"type": "result", "result": text}))
EOF
chmod +x "$WORK/bin/claude"
# Clean up with the local model if it is installed; the real Claude is never called.
polish=off
[ ! -x "$INSTALLED/llama.cpp/llama-server" ] || polish=local
printf 'speech = "%s"\npolish = "%s"\nrewrite = "claude-code"\n' "${SPEECH:-cohere-nano}" "$polish" > "$WORK/config/voicely/config.toml"
echo "    speech: ${SPEECH:-cohere-nano}, cleanup: $polish"

status=0
timeout 150 dbus-run-session -- bash -c '
  # A private stand-in for the system bus keeps the test shell off the real one.
  export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS
  gsettings set org.gnome.shell enabled-extensions "[\"voicely@anasnew99.github.io\"]"
  PATH="$WORK/bin:$PATH" PYTHONPATH="$REPO" "$INSTALLED/venv/bin/python" -m voicely service > "$WORK/service.log" 2>&1 & service=$!
  gnome-shell --headless --wayland --no-x11 --virtual-monitor 1280x800 --unsafe-mode \
    --wayland-display voicely-test > "$WORK/shell.log" 2>&1 & shell=$!
  WAYLAND_DISPLAY=voicely-test /usr/bin/python3 tests/e2e.py; result=$?
  kill $service $shell; wait $service
  exit $result' 2> "$WORK/bus.log" || status=$?

grep -A4 -E "voicely@|JS ERROR" "$WORK/shell.log" || true
if [ $status -ne 0 ]; then
  cat "$WORK/service.log"; tail -5 "$WORK/bus.log"
fi
exit $status
