# UTMC on Linux

A portable installer that sets up **Luigi (UTMC)'s Undertale Mod Manager** on
Linux via Wine, with Steam library auto-detect that actually works under Wine.

## What you get

- UTMC v3.0.0 installed to `~/.local/share/utmc-luigi/`
- Isolated 64-bit Wine prefix at `~/.local/share/utmc-luigi-prefix/` — no
  pollution of your default `~/.wine`
- Steam Undertale/Deltarune symlinked into the prefix at the standard Windows
  Steam path, so UTMC's "Add Game" auto-detect works
- Native 256×256 icon extracted from the .exe (or GameJolt fallback)
- App-menu launcher entry **"Undertale Mod Manager"**
- **UTMC Mod Browser** companion app — a small local web app that searches
  GameBanana for UT/DR mods and downloads them into a drop folder UTMC's
  "Add Mod" picks up from. Launched as **"UTMC Mod Browser"** in your menu
  or via `utmc-mod-browser` on the CLI.
- A separate `fetch-undertale-windows.sh` helper for users whose Steam Undertale
  is the Linux-native depot

## Requirements

| Tool | Why | Install |
|---|---|---|
| `wine` | runs the Windows GameMaker .exe | distro package manager |
| `curl`, `unzip`, `python3` | fetch + extract the GameJolt build | almost certainly already present |
| `icoutils` | extract the .exe's embedded icon (optional; falls back to thumbnail) | `apt install icoutils`, `pacman -S icoutils`, etc. |
| `steamcmd` | only if you need to fetch Windows-Undertale | see helper script |

## Install

```bash
git clone <this-repo> utmc-linux-installer
cd utmc-linux-installer
chmod +x install.sh
./install.sh
```

Re-run with `--force` to overwrite existing files. Override paths with
`--app-dir PATH` and `--prefix-dir PATH`.

## Important caveat: Linux-native Undertale won't work with UTMC

UTMC patches `data.win` (the Windows GameMaker data file). The Linux-native
Steam depot of Undertale ships `game.unx` instead — different format. If your
Undertale install came from Steam on Linux without forcing platform, mods
**will not apply**. Two fixes:

1. **Force Steam to install the Windows depot** via steamcmd (preserves your
   existing Linux install — drops Windows files into the UTMC prefix):
   ```bash
   ./fetch-undertale-windows.sh
   ```
   You'll be prompted for Steam credentials + Steam Guard. Files land at
   `~/.local/share/utmc-luigi-prefix/drive_c/Program Files (x86)/Steam/steamapps/common/Undertale/`
   so UTMC's auto-detect picks them up immediately.

2. Use [UndertaleVersionSwitcher](https://github.com/Jacky720/UndertaleVersionSwitcher)
   on the existing install (more involved).

Deltarune from Steam is fine — Valve only ships the Windows build, you've been
running it under Proton already.

## Uninstall

```bash
./uninstall.sh
```

Removes the install dir, prefix, launcher, .desktop entry, and icon. Does
**not** touch any Steam game files.

## How the Steam auto-detect works under Wine

UTMC's "Add Game" button checks the standard Windows Steam path:
`C:\Program Files (x86)\Steam\steamapps\common\{Undertale,DELTARUNE}\`

Under Wine, that path normally doesn't exist on Linux (Steam isn't installed in
the prefix). The installer parses every `libraryfolders.vdf` it can find and
exposes each present game at that exact path inside the dedicated prefix.

**Why per-file symlinks, not a directory symlink:** UTMC enumerates the game
folder via GameMaker's `file_find_first` / `file_find_next`. Under Wine, that
walk fails to traverse a directory-level symlink — `Found Deltarune folder!`
never fires and Add Game silently no-ops. Creating the game folder as a real
directory containing symlinks to each top-level entry sidesteps the issue
without copying the multi-GB files.

This works for Steam installed via:
- Debian/Ubuntu `.deb` (`~/.steam/debian-installation/`)
- Native `~/.local/share/Steam/`
- Flatpak (`~/.var/app/com.valvesoftware.Steam/data/Steam/`)
- Snap (`~/snap/steam/common/.local/share/Steam/`)

The launcher refreshes these symlinks on every run, so if you add or move
libraries later you don't need to rerun the installer.

## UTMC Mod Browser

A separate local web app at `mod-browser/server.py` that searches the
[GameBanana](https://gamebanana.com/) API for Undertale (5506) and Deltarune
(6755) mods, lets you download files directly, and surfaces them in a drop
folder UTMC's "Add Mod" can read.

- Stdlib-only Python — no pip deps
- Default port: 8765 (override with `--port`)
- Default drop folder: `~/.local/share/utmc-luigi/incoming-mods/`
- Surfaces GameBanana's AV scan status per file so you can avoid sketchy zips
- Click "Get files" → "Download" → switch to UTMC → Add Mod → pick from drop
  folder

Closing UTMC and the browser:
```bash
pkill -f "UT Mod Manager.exe"
pkill -f "mod-browser/server.py"
```

## Credits

- UTMC by Luigi (UTMC) — https://gamejolt.com/games/modmanager/896341
- This installer just plumbs Linux paths into UTMC's Windows-shaped expectations.
