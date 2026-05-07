#!/usr/bin/env bash
# Fetch the WINDOWS Steam depot of Undertale (app 391540) into a directory
# UTMC can read. UTMC requires data.win; the Linux-native depot has game.unx
# instead, so users on Linux need this if they want UT mods to work.
#
# Steam will prompt for username, password, and Steam Guard code.
set -euo pipefail

INSTALL_DIR_DEFAULT="$HOME/.local/share/utmc-luigi-prefix/drive_c/Program Files (x86)/Steam/steamapps/common/Undertale"
INSTALL_DIR="${1:-$INSTALL_DIR_DEFAULT}"
APPID=391540

command -v steamcmd >/dev/null 2>&1 || {
  echo "steamcmd is required. Install it via your package manager:" >&2
  echo "  Debian/Ubuntu: sudo apt install steamcmd  (multiverse + i386)" >&2
  echo "  Arch:          yay -S steamcmd  (or AUR)" >&2
  echo "  Fedora:        flatpak install com.valvesoftware.Steam, then use console" >&2
  exit 1
}

if [[ -z "${STEAM_USER:-}" ]]; then
  read -rp "Steam username: " STEAM_USER
fi

mkdir -p "$INSTALL_DIR"

echo
echo "Installing Undertale (Windows depot) into:"
echo "  $INSTALL_DIR"
echo
echo "Steam will prompt for password + Steam Guard now."
echo

steamcmd \
  +@sSteamCmdForcePlatformType windows \
  +force_install_dir "$INSTALL_DIR" \
  +login "$STEAM_USER" \
  +app_update "$APPID" validate \
  +quit

echo
echo "Done. Files in: $INSTALL_DIR"
ls "$INSTALL_DIR"
