#!/usr/bin/env python3
"""Local, single-operator browser UI. Outputs always go to a fresh run directory."""
import argparse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Timer
import webbrowser

from arrays import discover, required
from jobs import APP, RUNS, engine, inspect, launch, lag_default

STATIC = {
    "/": ("index.html", "text/html"),
    "/ui.js": ("ui.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


def browse(file):
    if sys.platform == "darwin":
        cmd = "POSIX path of (choose " + ("file" if file else "folder") + ")"
        p = subprocess.run(["/usr/bin/osascript", "-e", cmd], capture_output=True, text=True)
        if p.returncode and "-128" not in p.stderr:
            raise ValueError("Picker unavailable. Paste the full path.")
        return p.stdout.strip()
    import tkinter as tk
    from tkinter import filedialog

    win = tk.Tk()
    win.withdraw()
    try:
        return (
            filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
            if file
            else filedialog.askdirectory()
        )
    finally:
        win.destroy()


class Work:
    def __init__(self):
        self.lock = Lock()
        self.process = None
        self.root = None
        if RUNS.exists():
            reports = sorted(RUNS.glob("*/status.json"), key=lambda p: p.stat().st_mtime)
            if reports:
                self.root = reports[-1].parent

    def summary(self):
        if not self.root:
            return {"state": "idle"}
        report = json.loads((self.root / "status.json").read_text(encoding="utf8"))
        report["path"] = str(self.root)
        if self.process and self.process.poll() is not None and report["state"] == "running":
            report.update(state="failed", message="Process stopped. Check run.log.")
        if report["state"] == "running" and not self.process:
            report.update(
                state="unknown", message="Earlier run. Check its log before starting another job."
            )
        path = self.root / "run.log"
        if path.is_file():
            with path.open("rb") as f:
                f.seek(max(0, path.stat().st_size - 2200))
                report["log"] = f.read().decode("utf8", errors="replace")
        return report

    def api(self, route, data):
        if route == "/settings":
            root = engine()
            return dict(engine=str(root), output=str(RUNS), max_lag_samples=lag_default(root))
        if route == "/picker":
            return {"path": browse(data.get("file") is True)}
        if route == "/rats":
            return {"rats": {k: len(v) for k, v in discover(data["folder"]).items()}}
        if route == "/inspect":
            return inspect(data)
        with self.lock:
            if route == "/run":
                required(
                    self.process is None or self.process.poll() is not None, "A job is already running."
                )
                self.root, self.process = launch(data)
                return self.summary()
            if route == "/status":
                return self.summary()
            if route == "/viewer" and self.root:
                page = self.root / "WaveformQC/index.html"
                required(page.is_file(), "No QC report yet.")
                webbrowser.open(page.as_uri())
                return {}
            if route == "/show" and self.root and self.root.is_dir():
                if sys.platform == "win32":
                    os.startfile(str(self.root))
                else:
                    subprocess.Popen(
                        ["open" if sys.platform == "darwin" else "xdg-open", str(self.root)]
                    )
                return {}
        raise ValueError("Unknown request")


class Handler(BaseHTTPRequestHandler):
    work = Work()

    def log_message(self, *args):
        pass

    def local(self):
        return self.headers.get("Host") in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        )

    def respond(self, payload, status=200, mime="application/json"):
        body = (
            payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.local() or self.path not in STATIC:
            return self.respond({}, 404)
        file, mime = STATIC[self.path]
        self.respond((APP / file).read_bytes(), mime=mime)

    def do_POST(self):
        if (
            not self.local()
            or self.headers.get("X-DANT") != "1"
            or self.headers.get("Origin", "http://" + self.headers["Host"])
            != "http://" + self.headers["Host"]
        ):
            return self.respond({}, 403)
        try:
            n = int(self.headers.get("Content-Length", 0))
            required(0 < n < 200000, "Unexpected request length")
            self.respond(self.work.api(self.path, json.loads(self.rfile.read(n))))
        except Exception as e:
            self.respond({"error": str(e) or type(e).__name__}, 400)


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("--port", type=int, default=8771)
    arg.add_argument("--no-browser", action="store_true")
    args = arg.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    url = f"http://127.0.0.1:{server.server_port}/"
    print(url, flush=True)
    if not args.no_browser:
        Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
