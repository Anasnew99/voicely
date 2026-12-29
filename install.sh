#!/usr/bin/env bash
# Installs Voicely for the current user. No root needed. Safe to run again.
#
#   ./install.sh                   asks what to use the first time
#   ./install.sh --speech CHOICE   cohere-nano or whisper
#   ./install.sh --polish CHOICE   local, api, claude-code or off
set -euo pipefail

speech="" polish=""
while [ $# -gt 0 ]; do
  case "$1 ${2:-}" in
    "--speech cohere-nano" | "--speech whisper") speech="$2" ;;
    "--polish local" | "--polish api" | "--polish claude-code" | "--polish off") polish="$2" ;;
    "--speech "*) echo "--speech takes cohere-nano or whisper" >&2; exit 2 ;;
    "--polish "*) echo "--polish takes local, api, claude-code or off" >&2; exit 2 ;;
    *) echo "Unknown option: $1" >&2; exit 2 ;;
  esac
  shift 2
done
cd "$(dirname "$(readlink -f "$0")")"

data="${XDG_DATA_HOME:-$HOME/.local/share}"
app="$data/voicely"
extension="$data/gnome-shell/extensions/voicely@anasnew99.github.io"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
python="$app/venv/bin/python"
config="${XDG_CONFIG_HOME:-$HOME/.config}/voicely/config.toml"
whisper_repo="mobiuslabsgmbh/faster-whisper-large-v3-turbo"

# Cohere Transcribe 2 Nano, S1-mini by Superwhisper, and llama.cpp, which runs
# them. All are pinned.
nano_repo="ggml-org/cohere-transcribe-2.0-nano-GGUF"
nano_revision="b136349f147af4160b079e667e00601eda37a4a8"
nano_sha256="f74c2d3aad7fd4d21a35d4f073c52f773174f23f08e45714310defbc5ca711b7  cohere-transcribe-2.0-nano-Q8_0.gguf
8d63b09ac86cea21f190e35a3e7dabd0a1357499590fa9c7984c6e72c51ef90c  mmproj-cohere-transcribe-2.0-nano-Q8_0.gguf"
s1_repo="superwhisper/s1-mini-GGUF"
s1_revision="34add00a48a2e5d24e5a4ee5405a99620a3a240c"
s1_sha256="3b41ebe2502cbd03e811d5d16b022f5ab551eda58d62597d152f89535003c634"
llama_url="https://github.com/ggml-org/llama.cpp/releases/download/b13368/llama-b13368-bin-ubuntu-x64.tar.gz"
llama_sha256="20bc773e5520fd593df1cd7f51d9845f4b7e565296fbda940db739727358ba83"

for tool in curl tar sha256sum uv parecord glib-compile-schemas gnome-shell; do
  command -v "$tool" >/dev/null || { echo "Missing: $tool" >&2; exit 1; }
done

# Ask once. Later runs keep the settings in config.toml.
if [ -z "$speech" ] && ! grep -qs '^speech *=' "$config"; then
  speech=cohere-nano
  if [ -t 0 ] && [ "$(uname -m)" = x86_64 ]; then
    cat <<'EOF'
What should turn your speech into text? Both are private and work offline.

  1) Cohere Transcribe 2 Nano (recommended). Fast, even without a graphics card.
     Knows 14 languages, one at a time. 0.5 GB download.
  2) Whisper. Slower, but knows about 99 languages, can switch between them, and
     can learn names you list. 1.6 GB download, plus 1.4 GB with an NVIDIA GPU.

You can change this later.
EOF
    while read -rp "Choose 1 or 2 [1]: " answer; do
      case "$answer" in
        "" | 1) break ;;
        2) speech=whisper; break ;;
      esac
    done
    echo
  fi
fi
if [ "$speech" = cohere-nano ] && [ "$(uname -m)" != x86_64 ]; then
  echo "Cohere Transcribe 2 Nano needs an x86-64 processor here, so Voicely will use Whisper."
  speech=whisper
fi
if [ -z "$polish" ] && [ ! -f "$config" ]; then
  polish=local
  if [ -t 0 ]; then
    cat <<'EOF'
How should Voicely clean up your text (remove "um"s, fix punctuation)?

  1) On this computer. Private, works offline, English only. 0.5 GB download.
  2) With Claude. Works in many languages. Your text, but never your voice, is
     sent to Anthropic, and you need an API key.

You can change this later.
EOF
    while read -rp "Choose 1 or 2 [1]: " answer; do
      case "$answer" in
        "" | 1) break ;;
        2) polish=api; break ;;
      esac
    done
    echo
  fi
fi
if [ "$polish" = local ] && [ "$(uname -m)" != x86_64 ]; then
  echo "Cleaning up text on this computer needs an x86-64 processor, so it is off."
  polish=off
fi

echo "Python packages"
[ -x "$python" ] || uv venv -q --python 3.12 "$app/venv"
grep -v '^nvidia-' requirements.txt | uv pip install -q --python "$python" -r -

echo "Voicely"
rm -rf "$app/app" "$extension"
mkdir -p "$app/app" "$extension" "$units" "$data/dbus-1/services" "$HOME/.local/bin"
cp -r voicely "$app/app/"
cp -r extension/. "$extension/"
glib-compile-schemas "$extension/schemas"

cat > "$HOME/.local/bin/voicely" <<EOF
#!/bin/sh
PYTHONPATH="$app/app" exec "$python" -P -m voicely "\$@"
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
for setting in speech polish; do
  value="${!setting}"
  if [ -z "$value" ]; then
    continue
  elif grep -q "^$setting *=" "$config"; then
    sed -i "s/^$setting *=.*/$setting = \"$value\"/" "$config"
  else
    sed -i "1i $setting = \"$value\"" "$config"
  fi
done

# Nano knows some languages, one at a time. Whisper is there for the rest.
engine="$(PYTHONPATH="$app/app" "$python" -c "
from voicely import config, nano
c, _ = config.load()
print(c.speech if nano.supports(c) else 'whisper')")"
if [ "$engine" = whisper ]; then
  if grep -q '^speech *= *"cohere-nano"' "$config"; then
    echo "The languages in your settings need Whisper, so Voicely will use that."
  fi
  if command -v nvidia-smi >/dev/null; then
    echo "NVIDIA libraries"
    uv pip install -q --python "$python" -r requirements.txt
  else
    echo "No NVIDIA GPU found, so Whisper will run on the CPU"
  fi
  if [ ! -f "$app/models/large-v3-turbo/model.bin" ]; then
    echo "Whisper model (1.6 GB)"
    "$python" -c "
import sys
from huggingface_hub import snapshot_download
snapshot_download(sys.argv[1], local_dir=sys.argv[2])" "$whisper_repo" "$app/models/large-v3-turbo"
  fi
else
  nano="$app/models/cohere-transcribe-2-nano"
  if [ ! -d "$nano" ]; then
    echo "Cohere Transcribe 2 Nano (0.5 GB)"
    rm -rf "$nano.new"
    "$python" -c "
import sys
from huggingface_hub import snapshot_download
snapshot_download(sys.argv[1], revision=sys.argv[2], local_dir=sys.argv[3],
                  allow_patterns=['*-Q8_0.gguf'])" \
      "$nano_repo" "$nano_revision" "$nano.new"
    (cd "$nano.new" && echo "$nano_sha256" | sha256sum --check --quiet)
    mv "$nano.new" "$nano"
  fi
fi

if grep -q '^polish *= *"local"' "$config"; then
  s1="$app/models/s1-mini"
  if [ ! -f "$s1/s1-mini-q4_k_m.gguf" ]; then
    echo "S1-mini by Superwhisper (0.5 GB)"
    rm -rf "$s1.new"
    # The licence and notice must stay with the model.
    "$python" -c "
import sys
from huggingface_hub import snapshot_download
snapshot_download(sys.argv[1], revision=sys.argv[2], local_dir=sys.argv[3],
                  allow_patterns=['s1-mini-q4_k_m.gguf', 'LICENSE', 'NOTICE'])" \
      "$s1_repo" "$s1_revision" "$s1.new"
    echo "$s1_sha256  $s1.new/s1-mini-q4_k_m.gguf" | sha256sum --check --quiet
    rm -rf "$s1"
    mv "$s1.new" "$s1"
  fi
fi

if [ "$engine" = cohere-nano ] || grep -q '^polish *= *"local"' "$config"; then
  if [ "$(cat "$app/llama.cpp/version" 2>/dev/null)" != "$llama_sha256" ]; then
    echo "llama.cpp (25 MB)"
    rm -rf "$app/llama.cpp" "$app/llama.new"
    mkdir "$app/llama.new"
    curl -fsSL "$llama_url" -o "$app/llama.new/llama.tar.gz"
    echo "$llama_sha256  $app/llama.new/llama.tar.gz" | sha256sum --check --quiet
    tar -xzf "$app/llama.new/llama.tar.gz" -C "$app/llama.new" --strip-components=1
    rm "$app/llama.new/llama.tar.gz"
    echo "$llama_sha256" > "$app/llama.new/version"
    mv "$app/llama.new" "$app/llama.cpp"
  fi
fi

systemctl --user daemon-reload
busctl --user call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig >/dev/null
systemctl --user restart voicely.service

# GNOME finds new extensions only at login, so mark it enabled for then.
# Uninstalling puts it on the disabled list, which overrules the enabled one.
"$python" - <<'EOF'
import ast, subprocess
uuid = "voicely@anasnew99.github.io"
for name, wanted in ("disabled-extensions", False), ("enabled-extensions", True):
    key = ["org.gnome.shell", name]
    raw = subprocess.check_output(["gsettings", "get", *key], text=True).strip()
    listed = ast.literal_eval(raw.removeprefix("@as "))
    if (uuid in listed) != wanted:
        changed = [e for e in listed if e != uuid] + [uuid] * wanted
        subprocess.check_call(["gsettings", "set", *key, str(changed)])
EOF

echo
"$HOME/.local/bin/voicely" status
echo
if [ "$polish" = api ]; then
  echo "To finish setting up Claude, run: voicely key"
  echo "To add languages, run: voicely config"
  echo
fi
echo "Installed. Log out and back in, then hold Super+Z and speak."
