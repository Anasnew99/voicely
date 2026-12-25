#!/usr/bin/env bash
# Installs Voicely for the current user. No root needed. Safe to run again.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

data="${XDG_DATA_HOME:-$HOME/.local/share}"
app="$data/voicely"
extension="$data/gnome-shell/extensions/voicely@anasnew99.github.io"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
python="$app/venv/bin/python"
model="mobiuslabsgmbh/faster-whisper-large-v3-turbo"

for tool in uv parecord glib-compile-schemas gnome-shell; do
  command -v "$tool" >/dev/null || { echo "Missing: $tool" >&2; exit 1; }
done

echo "Python packages"
[ -x "$python" ] || uv venv -q --python 3.12 "$app/venv"
if command -v nvidia-smi >/dev/null; then
  uv pip install -q --python "$python" -r requirements.txt
else
  echo "No NVIDIA GPU found, so speech will run on the CPU"
  grep -v '^nvidia-' requirements.txt | uv pip install -q --python "$python" -r -
fi

if [ ! -f "$app/models/large-v3-turbo/model.bin" ]; then
  echo "Whisper model (1.6 GB)"
  "$python" -c "
import sys
from huggingface_hub import snapshot_download
snapshot_download(sys.argv[1], local_dir=sys.argv[2])" "$model" "$app/models/large-v3-turbo"
fi

echo "Voicely"
rm -rf "$app/app" "$extension"
mkdir -p "$app/app" "$extension" "$units" "$data/dbus-1/services" "$HOME/.local/bin"
cp -r voicely "$app/app/"
cp -r extension/. "$extension/"
glib-compile-schemas "$extension/schemas"

cat > "$HOME/.local/bin/voicely" <<EOF
#!/bin/sh
PYTHONPATH="$app/app" exec "$python" -m voicely "\$@"
EOF
chmod +x "$HOME/.local/bin/voicely"

# Started on demand by the extension, so there is nothing to enable.
cat > "$units/voicely.service" <<EOF
[Unit]
Description=Voicely dictation

[Service]
Type=dbus
BusName=io.github.anasnew99.Voicely
ExecStart="$HOME/.local/bin/voicely" service
Restart=on-failure
EOF
cat > "$data/dbus-1/services/io.github.anasnew99.Voicely.service" <<EOF
[D-BUS Service]
Name=io.github.anasnew99.Voicely
Exec=/bin/false
SystemdService=voicely.service
EOF
PYTHONPATH="$app/app" "$python" -c "from voicely.__main__ import ensure_config; ensure_config()"

systemctl --user daemon-reload
busctl --user call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig >/dev/null
systemctl --user restart voicely.service

# GNOME finds new extensions only at login, so mark it enabled for then.
"$python" - <<'EOF'
import ast, subprocess
key = ["org.gnome.shell", "enabled-extensions"]
raw = subprocess.check_output(["gsettings", "get", *key], text=True).strip()
enabled = ast.literal_eval(raw.removeprefix("@as "))
if "voicely@anasnew99.github.io" not in enabled:
    subprocess.check_call(["gsettings", "set", *key, str(enabled + ["voicely@anasnew99.github.io"])])
EOF

echo
"$HOME/.local/bin/voicely" status
echo
echo "Installed. Log out and back in, then hold Super+Z and speak."
