#!/usr/bin/env bash
# UTMC (Luigi's Undertale Mod Manager) — portable Linux installer.
#
# Sets up Luigi's UTMC on Linux by:
#   - downloading the latest GameJolt build via their API (signed URL is fetched fresh)
#   - extracting it into ~/.local/share/utmc-luigi/
#   - creating an isolated 64-bit Wine prefix at ~/.local/share/utmc-prefix/
#   - locating Steam library folders and symlinking Undertale/Deltarune dirs
#     into the prefix's "C:\Program Files (x86)\Steam\steamapps\common\"
#     so UTMC's Steam auto-detect works under Wine
#   - extracting the .exe icon and registering a .desktop entry
#
# Re-runnable: any step that already exists is left alone unless --force is passed.

set -euo pipefail

# ---------- config ----------
APP_NAME="Undertale Mod Manager"
APP_SLUG="utmc-luigi"
GJ_GAME_ID="896341"
GJ_BUILD_ID="1824927"   # v3.0.0 (Beta) Windows build
APP_DIR_DEFAULT="$HOME/.local/share/$APP_SLUG"
PREFIX_DIR_DEFAULT="$HOME/.local/share/$APP_SLUG-prefix"
BIN_DIR="$HOME/.local/bin"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_DIR="$HOME/.local/share/icons"

FORCE=0
APP_DIR="$APP_DIR_DEFAULT"
PREFIX_DIR="$PREFIX_DIR_DEFAULT"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --force) FORCE=1; shift ;;
    --app-dir) APP_DIR="$2"; shift 2 ;;
    --prefix-dir) PREFIX_DIR="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,18p' "$0" | sed 's/^# \?//'
      echo
      echo "Usage: $0 [--force] [--app-dir PATH] [--prefix-dir PATH]"
      exit 0 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

log() { printf '\033[1;36m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m!!\033[0m %s\n' "$*" >&2; }
die() { printf '\033[1;31mxx\033[0m %s\n' "$*" >&2; exit 1; }

# ---------- dependency check ----------
need() { command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1 — install it via your package manager."; }
log "Checking dependencies"
need wine
need curl
need unzip
need python3
HAVE_ICOTOOLS=1
command -v wrestool >/dev/null 2>&1 || HAVE_ICOTOOLS=0
command -v icotool  >/dev/null 2>&1 || HAVE_ICOTOOLS=0
[[ $HAVE_ICOTOOLS -eq 0 ]] && warn "icoutils (wrestool/icotool) not found — will fall back to GameJolt thumbnail for the icon."

# ---------- find Steam library paths ----------
log "Looking for Steam library folders"
STEAM_ROOTS=(
  "$HOME/.steam/steam"
  "$HOME/.steam/root"
  "$HOME/.steam/debian-installation"
  "$HOME/.local/share/Steam"
  "$HOME/.var/app/com.valvesoftware.Steam/data/Steam"
  "$HOME/snap/steam/common/.local/share/Steam"
)
LIBRARY_PATHS=()
for root in "${STEAM_ROOTS[@]}"; do
  vdf="$root/steamapps/libraryfolders.vdf"
  [[ -f "$vdf" ]] || continue
  while IFS= read -r p; do
    [[ -d "$p/steamapps/common" ]] && LIBRARY_PATHS+=("$p")
  done < <(grep -oE '"path"\s*"[^"]+"' "$vdf" | sed -E 's/.*"path"\s*"([^"]+)".*/\1/')
done
# de-dup
mapfile -t LIBRARY_PATHS < <(printf '%s\n' "${LIBRARY_PATHS[@]}" | awk '!seen[$0]++')
if [[ ${#LIBRARY_PATHS[@]} -eq 0 ]]; then
  warn "No Steam libraries found — Add Game in UTMC will need manual paths."
else
  for p in "${LIBRARY_PATHS[@]}"; do log "  library: $p"; done
fi

# ---------- download latest UTMC ----------
log "Fetching signed download URL from GameJolt"
DL_JSON="$(curl -fsSL -X POST -H 'Content-Type: application/json' -d '{}' \
  "https://gamejolt.com/site-api/web/discover/games/builds/get-download-url/$GJ_BUILD_ID")"
DL_URL="$(printf '%s' "$DL_JSON" | python3 -c 'import json,sys;print(json.load(sys.stdin)["payload"]["url"])')"
[[ -n "$DL_URL" ]] || die "Could not get signed download URL from GameJolt API."

mkdir -p "$APP_DIR"
ZIP_TMP="$(mktemp --suffix=.zip)"
trap 'rm -f "$ZIP_TMP"' EXIT
log "Downloading UTMC zip"
curl -fL --progress-bar -o "$ZIP_TMP" "$DL_URL"

if [[ -f "$APP_DIR/UT Mod Manager.exe" && $FORCE -eq 0 ]]; then
  log "UTMC already extracted at $APP_DIR (use --force to overwrite)"
else
  log "Extracting to $APP_DIR"
  unzip -o -q "$ZIP_TMP" -d "$APP_DIR"
fi

# ---------- icon ----------
mkdir -p "$ICON_DIR"
ICON_PNG="$ICON_DIR/$APP_SLUG.png"
if [[ ! -f "$ICON_PNG" || $FORCE -eq 1 ]]; then
  if [[ $HAVE_ICOTOOLS -eq 1 ]]; then
    log "Extracting icon from .exe"
    TMP_ICO="$(mktemp --suffix=.ico)"
    wrestool -x -t 14 -o "$TMP_ICO" "$APP_DIR/UT Mod Manager.exe" 2>/dev/null
    icotool -x -i 1 -o "$ICON_PNG" "$TMP_ICO" 2>/dev/null || \
      curl -fsSL -o "$ICON_PNG" "https://m.gjcdn.net/game-thumbnail/500/${GJ_GAME_ID}-crop0_90_960_630-jasnytyt-v4.png"
    rm -f "$TMP_ICO"
  else
    log "Downloading GameJolt thumbnail as icon"
    curl -fsSL -o "$ICON_PNG" "https://m.gjcdn.net/game-thumbnail/500/${GJ_GAME_ID}-crop0_90_960_630-jasnytyt-v4.png"
  fi
fi

# ---------- wine prefix ----------
if [[ ! -d "$PREFIX_DIR/drive_c" || $FORCE -eq 1 ]]; then
  log "Initializing Wine prefix at $PREFIX_DIR"
  WINEARCH=win64 WINEPREFIX="$PREFIX_DIR" WINEDEBUG=-all wineboot -i >/dev/null 2>&1 || true
fi

# ---------- Steam symlinks inside prefix ----------
# IMPORTANT: UTMC enumerates the steamapps/common/<game>/ directory via
# GameMaker's file_find_*, which under Wine cannot enumerate a directory
# symlink correctly. So we create a real directory and symlink each
# top-level entry inside it. UTMC reads through these fine.
STEAM_COMMON="$PREFIX_DIR/drive_c/Program Files (x86)/Steam/steamapps/common"
mkdir -p "$STEAM_COMMON"
link_game_dir() {
  local src="$1" dest="$2"
  [[ -d "$src" ]] || return 0
  # Replace a stale directory-symlink from older versions of this script.
  [[ -L "$dest" ]] && rm -f "$dest"
  mkdir -p "$dest"
  shopt -s nullglob dotglob
  for entry in "$src"/*; do
    ln -sfn "$entry" "$dest/$(basename "$entry")"
  done
  shopt -u dotglob
}
for lib in "${LIBRARY_PATHS[@]}"; do
  for game in DELTARUNE Undertale; do
    src="$lib/steamapps/common/$game"
    if [[ -d "$src" ]]; then
      link_game_dir "$src" "$STEAM_COMMON/$game"
      log "Linked $game from $src"
    fi
  done
done

# ---------- launcher script ----------
mkdir -p "$BIN_DIR"
LAUNCHER="$BIN_DIR/$APP_SLUG"
cat > "$LAUNCHER" <<EOF
#!/usr/bin/env bash
# Auto-generated by utmc-linux-installer.
set -euo pipefail
APP_DIR="$APP_DIR"
PREFIX="$PREFIX_DIR"
STEAM_COMMON="\$PREFIX/drive_c/Program Files (x86)/Steam/steamapps/common"
export WINEPREFIX="\$PREFIX"
export WINEARCH=win64
export WINEDEBUG="\${WINEDEBUG:-fixme-all,err+all}"
[[ -d "\$PREFIX/drive_c" ]] || wineboot -i
mkdir -p "\$STEAM_COMMON"
EOF
# Re-link known Steam libraries on each launch (libraries can move/appear)
{
  printf 'STEAM_LIBS=(\n'
  for lib in "${LIBRARY_PATHS[@]}"; do
    printf '  %q\n' "$lib"
  done
  printf ')\n'
} >> "$LAUNCHER"
cat >> "$LAUNCHER" <<'EOF'
link_game_dir() {
  local src="$1" dest="$2"
  [[ -d "$src" ]] || return 0
  [[ -L "$dest" ]] && rm -f "$dest"
  mkdir -p "$dest"
  shopt -s nullglob dotglob
  for entry in "$src"/*; do
    ln -sfn "$entry" "$dest/$(basename "$entry")"
  done
  shopt -u dotglob
}
for lib in "${STEAM_LIBS[@]}"; do
  for game in DELTARUNE Undertale; do
    src="$lib/steamapps/common/$game"
    [[ -d "$src" ]] && link_game_dir "$src" "$STEAM_COMMON/$game"
  done
done
cd "$APP_DIR"
exec wine "UT Mod Manager.exe" "$@"
EOF
chmod +x "$LAUNCHER"

# ---------- .desktop entry ----------
mkdir -p "$DESKTOP_DIR"
DESKTOP_FILE="$DESKTOP_DIR/$APP_NAME.desktop"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Name=$APP_NAME
Comment=Luigi (UTMC) mod manager for Undertale and Deltarune
Exec=$LAUNCHER
Icon=$ICON_PNG
Terminal=false
Type=Application
Categories=Game;
StartupNotify=true
EOF

# ---------- mod browser companion ----------
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &> /dev/null && pwd)"
if [[ -f "$SCRIPT_DIR/mod-browser/server.py" ]]; then
  log "Installing UTMC Mod Browser companion app"
  MB_DIR="$APP_DIR/mod-browser"
  mkdir -p "$MB_DIR"
  cp "$SCRIPT_DIR/mod-browser/server.py" "$MB_DIR/server.py"
  chmod +x "$MB_DIR/server.py"

  # Launcher
  MB_LAUNCHER="$BIN_DIR/utmc-mod-browser"
  cat > "$MB_LAUNCHER" <<EOF
#!/usr/bin/env bash
set -euo pipefail
exec python3 "$MB_DIR/server.py" --drop-dir "$APP_DIR/incoming-mods" "\$@"
EOF
  chmod +x "$MB_LAUNCHER"

  # Desktop entry — reuse UTMC's icon to visually link the apps.
  MB_DESKTOP="$DESKTOP_DIR/UTMC Mod Browser.desktop"
  cat > "$MB_DESKTOP" <<EOF
[Desktop Entry]
Name=UTMC Mod Browser
Comment=Search and download Undertale/Deltarune mods from GameBanana
Exec=$MB_LAUNCHER
Icon=$ICON_PNG
Terminal=false
Type=Application
Categories=Game;
StartupNotify=true
EOF
fi
update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true

log "Done."
echo
echo "Launch from your application menu (\"$APP_NAME\") or run:"
echo "  $LAUNCHER"
echo
echo "To search GameBanana for mods, run:"
echo "  utmc-mod-browser"
echo "or open \"UTMC Mod Browser\" from your menu."
echo
echo "Inside UTMC, click \"Add Game\" — it will auto-detect Steam Undertale/Deltarune"
echo "via symlinks at:"
echo "  $STEAM_COMMON/{DELTARUNE,Undertale}"
echo
echo "Note: UTMC needs the WINDOWS Steam build of Undertale (with data.win)."
echo "The Linux-native depot won't work. See README for steamcmd workaround."
