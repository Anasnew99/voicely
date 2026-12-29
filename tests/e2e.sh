#!/usr/bin/env bash
# Presses the real shortcut in an invisible GNOME session and checks what gets
# typed. Your desktop, settings and microphone are not touched.
# Needs an installed venv and model: set VOICELY_HOME if they are elsewhere.
# Set SPEECH to cohere-nano or whisper to choose the speech model.
#
#   tests/e2e.sh speech.wav     (3 or more seconds of clear English speech)
set -euo pipefail
[ $# -eq 1 ] || { sed -n '2,8s/^# \{0,1\}//p' "$0"; exit 2; }
wav="$(readlink -f "$1")"
cd "$(dirname "$(readlink -f "$0")")/.."
export REPO="$PWD" INSTALLED="${VOICELY_HOME:-$HOME/.local/share/voicely}"
export WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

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
mkdir -p "$WORK/config/voicely" 
# Clean up with the local model if it is installed; Claude is never called.
polish=off
[ ! -x "$INSTALLED/llama.cpp/llama-server" ] || polish=local
printf 'speech = "%s"\npolish = "%s"\n' "${SPEECH:-cohere-nano}" "$polish" > "$WORK/config/voicely/config.toml"
echo "    speech: ${SPEECH:-cohere-nano}, cleanup: $polish"

status=0
timeout 110 dbus-run-session -- bash -c '
  # A private stand-in for the system bus keeps the test shell off the real one.
  export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS
  gsettings set org.gnome.shell enabled-extensions "[\"voicely@anasnew99.github.io\"]"
  PYTHONPATH="$REPO" "$INSTALLED/venv/bin/python" -m voicely service > "$WORK/service.log" 2>&1 & service=$!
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
