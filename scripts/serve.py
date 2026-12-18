"""Serve the project folder for the app on 127.0.0.1:8765, or the next free port (only reachable from this computer).

Like `python -m http.server`, but tells the browser to re-check every file on each load, so a changed
app/index.html shows up after a normal refresh instead of a cached old copy.

It also takes requests from the app. Two edit data/labels/<paper_id>.json and then rebuild app/data.js:
  POST /api/delete  {"paper": id, "para": "p002"}  mark a paragraph as noise (the "Delete" button)
  POST /api/restore {"paper": id, "para": "p002"}  undo such a delete
A delete moves the paragraph to `noise` and keeps its labels and function under `manual_noise`, so it can be
restored and the paper-labeler knows the user removed it.
One saves your own notes (see scripts/notes.py); it only rewrites app/notes.js, no rebuild:
  POST /api/note {"paper": id, "target": "paper" | "p012" | "f03", "text": "..."}  (empty text deletes the note)
"""
import functools
import http.server
import json
import re
import socket
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

import notes

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
LOCK = threading.Lock()


def edit_labels(action: str, paper: str, para: str) -> dict:
    if not re.fullmatch(r"[a-z0-9-]+", paper or "") or not re.fullmatch(r"p\d+", para or ""):
        raise ValueError("bad paper or paragraph id")
    ext_path, lab_path = DATA / "extracted" / f"{paper}.json", DATA / "labels" / f"{paper}.json"
    if not lab_path.exists():
        raise ValueError(f"{paper} is not labeled yet")
    ext = json.loads(ext_path.read_text(encoding="utf-8"))
    if para not in {p["id"] for p in ext["paragraphs"]}:
        raise ValueError(f"{paper} has no paragraph {para}")
    lab = json.loads(lab_path.read_text(encoding="utf-8"))
    noise, manual = lab.setdefault("noise", []), lab.setdefault("manual_noise", {})
    functions = lab.setdefault("functions", {})
    if action == "delete":
        if para in noise:
            return {"labels": [], "fn": ""}
        manual[para] = {"labels": lab.get("paragraphs", {}).pop(para, []), "function": functions.pop(para, None),
                        "deleted_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        noise.append(para)
        noise.sort()
        result = {"labels": [], "fn": ""}
    else:
        rec = manual.pop(para, None)
        if rec is None:
            raise ValueError(f"{para} was not deleted in the app, so there is nothing to restore")
        noise.remove(para)
        lab.setdefault("paragraphs", {})[para] = rec.get("labels", [])
        lab["paragraphs"] = dict(sorted(lab["paragraphs"].items()))
        if rec.get("function"):
            functions[para] = rec["function"]
            lab["functions"] = dict(sorted(functions.items()))
        result = {"labels": rec.get("labels", []), "fn": rec.get("function") or ""}
    if not manual:
        lab.pop("manual_noise")
    lab_path.write_text(json.dumps(lab, indent=1, ensure_ascii=False), encoding="utf-8")
    venv = next((p for p in (ROOT / ".venv/Scripts/python.exe", ROOT / ".venv/bin/python") if p.exists()), None)
    build = subprocess.run([str(venv or sys.executable), str(ROOT / "scripts" / "build_db.py")], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf-8")
    result["build"] = (build.stdout + build.stderr).strip()
    return result


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def reply(self, code: int, body: dict):
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        # Only the app itself may edit: same-origin JSON requests (other sites cannot send these cross-origin
        # without a CORS preflight, which this server never approves).
        host = self.headers.get("Host", "")
        origin = self.headers.get("Origin")
        if origin not in (None, f"http://{host}") or self.headers.get("Content-Type") != "application/json":
            return self.reply(403, {"error": "forbidden"})
        action = {"/api/delete": "delete", "/api/restore": "restore", "/api/note": "note"}.get(self.path)
        if not action:
            return self.reply(404, {"error": "unknown endpoint"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            with LOCK:
                if action == "note":
                    return self.reply(200, {"note": notes.save(body.get("paper"), body.get("target"), body.get("text"))})
                return self.reply(200, edit_labels(action, body.get("paper"), body.get("para")))
        except ValueError as e:
            return self.reply(400, {"error": str(e)})


class ExclusiveServer(http.server.ThreadingHTTPServer):
    # No SO_REUSEADDR: on Windows it lets a second server bind a port that is already in use, so the browser
    # could reach another project's app. SO_EXCLUSIVEADDRUSE makes a taken port fail instead.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--open"]
    first = int(args[0]) if args else 8765
    handler = functools.partial(Handler, directory=str(ROOT))
    for port in range(first, first + 20):  # another project's server may hold the port: take the next free one
        try:
            httpd = ExclusiveServer(("127.0.0.1", port), handler)
            break
        except OSError:
            print(f"port {port} is in use (another project's app?), trying {port + 1}")
    else:
        sys.exit(f"no free port in {first}-{first + 19}")
    url = f"http://127.0.0.1:{port}/app/index.html"
    with httpd:
        print(f"Serving {ROOT} at {url} (close this window to stop)")
        if "--open" in sys.argv:
            webbrowser.open(url)
        httpd.serve_forever()
