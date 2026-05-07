#!/usr/bin/env python3
"""UTMC Mod Browser — search GameBanana for Undertale/Deltarune mods,
download them into a drop folder UTMC's "Add Mod" can pick up.

Stdlib only. Default port 8765, default drop folder
~/.local/share/utmc-luigi/incoming-mods/.
"""
from __future__ import annotations

import argparse
import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

# ---- GameBanana game IDs (verified via /Util/Game/NameMatch) ----
GAMES = {
    "undertale": {"id": 5506, "label": "UNDERTALE"},
    "deltarune": {"id": 6755, "label": "Deltarune"},
}

DEFAULT_PORT = 8765
DEFAULT_DROP = Path.home() / ".local/share/utmc-luigi/incoming-mods"
USER_AGENT = "utmc-mod-browser/1.0 (+https://github.com/butterdog445/utmc-linux-installer)"


def gb_get(path: str) -> dict:
    """GET to gamebanana.com/apiv11/<path> returning parsed JSON."""
    url = f"https://gamebanana.com/apiv11/{path.lstrip('/')}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def stream_download(url: str, dest: Path) -> int:
    """Follow redirects, stream to disk, return bytes written."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    written = 0
    with urllib.request.urlopen(req, timeout=120) as resp:
        # If GameBanana served HTML (interstitial), follow the obvious link.
        ctype = resp.headers.get("Content-Type", "")
        if "text/html" in ctype:
            raise RuntimeError(f"Got HTML interstitial for {url}; manual download needed")
        with dest.open("wb") as f:
            while True:
                chunk = resp.read(64 * 1024)
                if not chunk:
                    break
                f.write(chunk)
                written += len(chunk)
    return written


def open_in_filemanager(path: Path) -> None:
    """Best-effort 'reveal in file manager'."""
    try:
        subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass


class Handler(http.server.BaseHTTPRequestHandler):
    drop_dir: Path = DEFAULT_DROP

    def log_message(self, fmt, *args):  # quieter
        sys.stderr.write(f"[mod-browser] {fmt % args}\n")

    # ---- routing helpers ----
    def _send_json(self, code: int, payload) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html: str) -> None:
        body = html.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---- GET ----
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        try:
            if path == "/":
                self._send_html(INDEX_HTML)
                return

            if path == "/api/search":
                game_key = (qs.get("game", ["undertale"])[0]).lower()
                if game_key not in GAMES:
                    self._send_json(400, {"error": f"unknown game {game_key!r}"})
                    return
                page = int(qs.get("page", ["1"])[0])
                q = qs.get("q", [""])[0].strip()
                gid = GAMES[game_key]["id"]
                if q:
                    api = (
                        f"Game/{gid}/Subfeed?_nPage={page}"
                        f"&_csvModelInclusions=Mod&_sName={urllib.parse.quote(q)}"
                    )
                else:
                    api = f"Game/{gid}/Subfeed?_nPage={page}&_csvModelInclusions=Mod"
                data = gb_get(api)
                self._send_json(200, _summarize_subfeed(data))
                return

            if path.startswith("/api/mod/"):
                mod_id = path.rsplit("/", 1)[-1]
                if not mod_id.isdigit():
                    self._send_json(400, {"error": "bad mod id"})
                    return
                data = gb_get(f"Mod/{mod_id}/DownloadPage")
                files = []
                for f in data.get("_aFiles", []) + data.get("_aArchivedFiles", []):
                    files.append({
                        "id": f.get("_idRow"),
                        "name": f.get("_sFile"),
                        "size": f.get("_nFilesize"),
                        "downloads": f.get("_nDownloadCount"),
                        "url": f.get("_sDownloadUrl"),
                        "av_clean": f.get("_sAvResult") == "clean",
                        "description": f.get("_sDescription"),
                    })
                self._send_json(200, {
                    "mod_id": int(mod_id),
                    "files": files,
                    "withheld": data.get("_bIsWithheld", False),
                    "trashed": data.get("_bIsTrashed", False),
                })
                return

            if path == "/api/incoming":
                items = []
                if self.drop_dir.exists():
                    for f in sorted(self.drop_dir.iterdir(), key=lambda x: -x.stat().st_mtime):
                        items.append({
                            "name": f.name,
                            "size": f.stat().st_size,
                            "mtime": int(f.stat().st_mtime),
                        })
                self._send_json(200, {"folder": str(self.drop_dir), "items": items})
                return

            if path == "/api/open-folder":
                self.drop_dir.mkdir(parents=True, exist_ok=True)
                open_in_filemanager(self.drop_dir)
                self._send_json(200, {"opened": str(self.drop_dir)})
                return

        except urllib.error.HTTPError as e:
            self._send_json(e.code, {"error": str(e), "upstream": "gamebanana"})
            return
        except Exception as e:
            self._send_json(500, {"error": f"{type(e).__name__}: {e}"})
            return

        self._send_json(404, {"error": "not found"})

    # ---- POST ----
    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/download":
            self._send_json(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length", 0))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": "bad json"})
            return

        url = body.get("url")
        filename = body.get("filename") or "mod.zip"
        if not url:
            self._send_json(400, {"error": "missing url"})
            return

        # Sanitize filename (no path traversal).
        filename = os.path.basename(filename).replace("..", "_")
        if not filename:
            filename = "mod.zip"

        self.drop_dir.mkdir(parents=True, exist_ok=True)
        dest = self.drop_dir / filename
        # Avoid overwrites: append (1), (2), ...
        i = 1
        stem, suffix = os.path.splitext(dest.name)
        while dest.exists():
            dest = self.drop_dir / f"{stem} ({i}){suffix}"
            i += 1

        try:
            written = stream_download(url, dest)
        except Exception as e:
            self._send_json(502, {"error": f"download failed: {e}"})
            return

        self._send_json(200, {"saved": str(dest), "bytes": written})


def _summarize_subfeed(data: dict) -> dict:
    out = {
        "count": data.get("_aMetadata", {}).get("_nRecordCount", 0),
        "complete": data.get("_aMetadata", {}).get("_bIsComplete", False),
        "results": [],
    }
    for r in data.get("_aRecords", []):
        if r.get("_sModelName") != "Mod":
            continue
        thumb = ""
        imgs = (r.get("_aPreviewMedia") or {}).get("_aImages") or []
        if imgs:
            thumb = imgs[0].get("_sBaseUrl", "") + "/" + imgs[0].get("_sFile220", imgs[0].get("_sFile", ""))
        submitter = (r.get("_aSubmitter") or {}).get("_sName") or "?"
        out["results"].append({
            "id": r.get("_idRow"),
            "name": r.get("_sName"),
            "url": r.get("_sProfileUrl"),
            "thumb": thumb,
            "author": submitter,
            "added": r.get("_tsDateAdded"),
            "modified": r.get("_tsDateModified"),
            "has_files": r.get("_bHasFiles", False),
        })
    return out


# ---- single-file frontend ----
INDEX_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>UTMC Mod Browser</title>
<style>
  :root { color-scheme: dark; --bg:#0e0e10; --fg:#e5e5e5; --muted:#888; --accent:#ff5; --card:#1a1a1d; --border:#333; }
  body { margin:0; font-family:system-ui,sans-serif; background:var(--bg); color:var(--fg); }
  header { padding: 14px 20px; border-bottom: 1px solid var(--border); display:flex; gap:14px; align-items:center; flex-wrap: wrap; }
  header h1 { margin:0; font-size: 18px; }
  .tabs { display:flex; gap:6px; }
  .tab { background:#222; border:1px solid var(--border); color:var(--fg); padding:6px 12px; cursor:pointer; border-radius:4px; }
  .tab.active { background:var(--accent); color:#000; border-color:var(--accent); }
  input[type=search] { flex:1; min-width:200px; background:#222; border:1px solid var(--border); color:var(--fg); padding:8px 10px; border-radius:4px; }
  button { background:#222; border:1px solid var(--border); color:var(--fg); padding:6px 12px; cursor:pointer; border-radius:4px; }
  button:hover { background:#2a2a2e; }
  button.primary { background:var(--accent); color:#000; border-color:var(--accent); font-weight:600; }
  main { display:grid; grid-template-columns: 1fr 320px; gap:20px; padding: 20px; max-width: 1400px; margin: 0 auto; }
  .results { display:grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap:14px; }
  .card { background:var(--card); border:1px solid var(--border); border-radius:6px; overflow:hidden; display:flex; flex-direction:column; }
  .card img { width:100%; aspect-ratio: 16/9; object-fit:cover; background:#000; }
  .card .body { padding: 10px 12px; flex:1; display:flex; flex-direction:column; gap:6px; }
  .card .name { font-weight:600; font-size: 14px; line-height:1.3; }
  .card .meta { color:var(--muted); font-size:12px; }
  .card .actions { display:flex; gap:6px; margin-top:6px; }
  .files { background:#0a0a0c; border-top:1px solid var(--border); padding:8px 12px; max-height:200px; overflow:auto; }
  .file { display:flex; gap:8px; align-items:center; padding:4px 0; font-size:12px; }
  .file .fname { flex:1; word-break:break-all; }
  .file .av-bad { color:#f66; }
  aside { background:var(--card); border:1px solid var(--border); border-radius:6px; padding:14px; height:fit-content; position: sticky; top:20px; }
  aside h2 { margin-top:0; font-size:14px; }
  .toast { position: fixed; bottom: 20px; right: 20px; background: var(--accent); color:#000; padding:10px 16px; border-radius:6px; font-weight:600; box-shadow:0 4px 12px rgba(0,0,0,.4); }
  .empty { color:var(--muted); padding: 40px 0; text-align:center; }
  .pager { display:flex; justify-content:center; gap:10px; margin-top:20px; }
  a { color:#9cf; }
</style></head><body>
<header>
  <h1>UTMC Mod Browser</h1>
  <div class="tabs">
    <button class="tab active" data-game="undertale">Undertale</button>
    <button class="tab" data-game="deltarune">Deltarune</button>
  </div>
  <input type="search" id="q" placeholder="Search mods… (leave blank for newest)">
  <button onclick="search(1)" class="primary">Search</button>
</header>
<main>
  <div>
    <div class="results" id="results"></div>
    <div class="pager" id="pager"></div>
  </div>
  <aside>
    <h2>Drop folder</h2>
    <div id="dropFolder" class="meta" style="word-break:break-all"></div>
    <button onclick="openFolder()" style="margin-top:8px">Open in file manager</button>
    <h2 style="margin-top:14px">Recently downloaded</h2>
    <div id="incoming"></div>
    <h2 style="margin-top:14px">How to install</h2>
    <p class="meta" style="margin:0">After download, open <b>Undertale Mod Manager</b>, click <b>Add Mod</b>, and pick the file from this folder.</p>
  </aside>
</main>
<script>
let game = "undertale", page = 1;

document.querySelectorAll(".tab").forEach(t => t.onclick = () => {
  document.querySelectorAll(".tab").forEach(x => x.classList.remove("active"));
  t.classList.add("active");
  game = t.dataset.game;
  search(1);
});

document.getElementById("q").addEventListener("keydown", e => { if (e.key === "Enter") search(1); });

async function search(p) {
  page = p;
  const q = document.getElementById("q").value;
  const res = document.getElementById("results");
  res.innerHTML = '<div class="empty">Loading…</div>';
  const r = await fetch(`/api/search?game=${encodeURIComponent(game)}&q=${encodeURIComponent(q)}&page=${page}`);
  if (!r.ok) { res.innerHTML = '<div class="empty">Search failed.</div>'; return; }
  const data = await r.json();
  if (!data.results.length) { res.innerHTML = '<div class="empty">No mods found.</div>'; return; }
  res.innerHTML = data.results.map(m => `
    <div class="card" data-mod="${m.id}">
      <a href="${m.url}" target="_blank">${m.thumb ? `<img src="${m.thumb}" loading="lazy">` : '<div style="aspect-ratio:16/9;background:#000"></div>'}</a>
      <div class="body">
        <div class="name">${escapeHtml(m.name||'(untitled)')}</div>
        <div class="meta">by ${escapeHtml(m.author||'?')} · <a href="${m.url}" target="_blank">View</a></div>
        <div class="actions">
          <button onclick="loadFiles(${m.id}, this)" class="primary">Get files</button>
        </div>
      </div>
    </div>`).join("");
  // Pager
  const pg = document.getElementById("pager");
  pg.innerHTML = `
    <button onclick="search(${Math.max(1,page-1)})" ${page<=1?'disabled':''}>← Prev</button>
    <span style="align-self:center">page ${page}</span>
    <button onclick="search(${page+1})" ${data.complete && data.results.length<15?'disabled':''}>Next →</button>`;
  loadIncoming();
}

async function loadFiles(modId, btn) {
  btn.disabled = true; btn.textContent = "Loading…";
  const r = await fetch(`/api/mod/${modId}`);
  const data = await r.json();
  const card = btn.closest(".card");
  if (!data.files || !data.files.length) {
    card.insertAdjacentHTML("beforeend", '<div class="files"><div class="meta">No downloadable files.</div></div>');
    return;
  }
  const html = '<div class="files">' + data.files.map(f => `
      <div class="file">
        <div class="fname">${escapeHtml(f.name||'?')} <span class="meta">(${humanSize(f.size||0)})</span>
          ${f.av_clean ? '' : '<span class="av-bad">⚠ AV not clean</span>'}
        </div>
        <button onclick='download(${JSON.stringify(f.url)}, ${JSON.stringify(f.name)}, this)'>Download</button>
      </div>`).join("") + '</div>';
  card.insertAdjacentHTML("beforeend", html);
  btn.remove();
}

async function download(url, name, btn) {
  btn.disabled = true; btn.textContent = "Downloading…";
  const r = await fetch("/api/download", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({url, filename:name})});
  const data = await r.json();
  if (r.ok) { btn.textContent = "✓ Saved"; toast("Saved → " + data.saved.split("/").pop()); loadIncoming(); }
  else { btn.disabled = false; btn.textContent = "Retry"; toast("✗ " + (data.error||"failed")); }
}

async function loadIncoming() {
  const r = await fetch("/api/incoming");
  const data = await r.json();
  document.getElementById("dropFolder").textContent = data.folder;
  document.getElementById("incoming").innerHTML = data.items.length
    ? data.items.slice(0,20).map(i => `<div class="meta" style="padding:3px 0; word-break:break-all">${escapeHtml(i.name)} <span style="opacity:.6">(${humanSize(i.size)})</span></div>`).join("")
    : '<div class="meta">(empty)</div>';
}

async function openFolder() { await fetch("/api/open-folder"); }

function humanSize(b) { if(!b) return "0 B"; const u=["B","KB","MB","GB"]; let i=0; while(b>=1024 && i<u.length-1) { b/=1024; i++; } return b.toFixed(b<10?1:0) + " " + u[i]; }
function escapeHtml(s) { return String(s).replace(/[&<>"]/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }
function toast(msg) { const t=document.createElement("div"); t.className="toast"; t.textContent=msg; document.body.appendChild(t); setTimeout(()=>t.remove(),3500); }

search(1);
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser(description="UTMC Mod Browser — GameBanana search & download")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--drop-dir", type=Path, default=DEFAULT_DROP,
                    help="Folder downloaded mods land in (UTMC's Add Mod will pick from here).")
    ap.add_argument("--no-open", action="store_true", help="Don't auto-open the browser")
    args = ap.parse_args()

    args.drop_dir.mkdir(parents=True, exist_ok=True)
    Handler.drop_dir = args.drop_dir

    with socketserver.ThreadingTCPServer(("127.0.0.1", args.port), Handler) as httpd:
        url = f"http://127.0.0.1:{args.port}/"
        print(f"[mod-browser] serving at {url}")
        print(f"[mod-browser] drop folder: {args.drop_dir}")
        if not args.no_open:
            def _open():
                time.sleep(1)
                try:
                    subprocess.Popen(["xdg-open", url])
                except Exception:
                    pass
            threading.Thread(target=_open, daemon=True).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("[mod-browser] bye")


if __name__ == "__main__":
    main()
