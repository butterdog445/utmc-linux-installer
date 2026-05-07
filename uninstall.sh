#!/usr/bin/env bash
# Remove everything install.sh put down. Does not touch Steam game files.
set -euo pipefail

APP_SLUG="utmc-luigi"
APP_NAME="Undertale Mod Manager"

paths=(
  "$HOME/.local/share/$APP_SLUG"
  "$HOME/.local/share/$APP_SLUG-prefix"
  "$HOME/.local/bin/$APP_SLUG"
  "$HOME/.local/bin/utmc-mod-browser"
  "$HOME/.local/share/applications/$APP_NAME.desktop"
  "$HOME/.local/share/applications/UTMC Mod Browser.desktop"
  "$HOME/.local/bin/fetch-undertale-windows"
  "$HOME/.local/share/icons/$APP_SLUG.png"
  "$HOME/.local/share/icons/utmc-mod-browser.png"
)

echo "About to remove:"
for p in "${paths[@]}"; do printf '  %s\n' "$p"; done
read -rp "Continue? [y/N] " ans
[[ "$ans" =~ ^[yY] ]] || { echo "Aborted."; exit 0; }

for p in "${paths[@]}"; do
  if [[ -e "$p" || -L "$p" ]]; then
    rm -rf "$p"
    echo "removed $p"
  fi
done

update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
echo "Done."
