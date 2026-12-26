#!/usr/bin/env bash
# Removes Voicely, including the speech and cleanup models. Keeps your settings and API key.
set -uo pipefail
data="${XDG_DATA_HOME:-$HOME/.local/share}"
config="${XDG_CONFIG_HOME:-$HOME/.config}"
gnome-extensions disable voicely@anasnew99.github.io 2>/dev/null
systemctl --user stop voicely.service 2>/dev/null
rm -rf "$data/voicely" "$data/gnome-shell/extensions/voicely@anasnew99.github.io"
rm -f "$HOME/.local/bin/voicely" "$config/systemd/user/voicely.service" \
  "$data/dbus-1/services/io.github.anasnew99.Voicely.service"
systemctl --user daemon-reload
echo "Removed. Settings and any saved API key are still in $config/voicely"
