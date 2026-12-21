#!/usr/bin/env python3
"""DANT Chain Audit. A single local reviewer, one dataset at a time."""
import argparse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
import json
import os
from pathlib import Path
from threading import RLock, Thread, Timer
from urllib.parse import urlsplit
from uuid import uuid4
import webbrowser

from sources import catalog, required, raw_file, path_for
from features import choose_config
from audit import Audit
from probe import project_cache

HERE = Path(__file__).resolve().parent
STATIC = {
    "/window_panel.js": ("window_panel.js","text/javascript"),
    "/window_panel.css": ("window_panel.css","text/css"),
    "/": ("index.html", "text/html"),
    "/three-sessions": ("three_sessions.html", "text/html"),
    "/three_sessions.js": ("three_sessions.js", "text/javascript"),
    "/three_sessions.css": ("three_sessions.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/probe.js": ("probe.js", "text/javascript"),
    "/responses.js": ("responses.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


class Workbench:
    def __init__(self, cfg, out):
        self.lock = RLock()
        self.out = out
        self.cfg = cfg
        self.tables = {}
        self.active = None
        self.job = {}
        self.inventory = ""
        self.error = ""
        if cfg["units"]:
            try:
                self.configure(cfg)
            except Exception as e:
                self.error = str(e)

    def automatic_reference(self, title, cfg):
        if not cfg["reference"] and title.endswith(" · M2"):
            folder = project_cache(cfg["units"]) / title.split(" · ")[0]
            if (folder / "windows_v1/metadata.json").is_file():
                return str(folder)
        return ""

    def configure(self, cfg):
        required(not self.job.get("running"), "Wait until preparation finishes")
        sets = catalog(cfg["units"])
        tables = dict(sets)
        required(len(sets) == len(tables), "Ambiguous recording set names. Check Region and ProbeID.")
        required(tables, "Units.csv is empty")
        if cfg["saved"]:
            required(Path(cfg["saved"]).is_dir(), "SDF directory not found")
        if cfg["reference"]:
            required(Path(cfg["reference"]).is_dir(), "Template folder not found")
        groups = []
        for title, df in tables.items():
            days = df.drop_duplicates("SessionName")
            n = sum(raw_file(cfg["raw"], r).is_file() for r in days.itertuples()) if cfg["raw"] else 0
            size = df.ClusterID.value_counts()
            templates = False
            if cfg["reference"]:
                ref = Path(cfg["reference"])
                if not (ref / "units.csv").is_file():
                    ref = path_for(ref, df.RatName.iat[0])
                templates = (ref / "units.csv").is_file() and (ref / "waves.npz").is_file()
            groups.append(
                dict(
                    title=title,
                    expanded=bool(self.automatic_reference(title,cfg)) or
                             (templates and (ref/"windows_v1/metadata.json").is_file()),
                    sessions=len(days),
                    units=len(df),
                    tracks=len(size),
                    multi=int((size > 1).sum()),
                    raw=n,
                    templates=templates,
                    conflicts=int(df.duplicated(["SessionName", "ClusterID"]).sum()),
                )
            )
        if self.active:
            self.active.b.trace.cache_clear()
        self.cfg = cfg
        self.tables = tables
        self.groups = groups
        self.inventory = uuid4().hex
        self.error = ""
        self.active = None
        self.job = {}
        return self.listing()

    def listing(self):
        base = Path(self.cfg["units"]).parent.parent.parent
        defaults = {}
        for k, v in [
            ("saved", base / "Results/Fig_M2Ephys_SRTST/Data/SDFs"),
            ("reference", project_cache(self.cfg["units"])),
        ]:
            if v.is_dir():
                defaults[k] = str(v)
        return dict(
            defaults=defaults,
            cfg=self.cfg,
            groups=getattr(self, "groups", []),
            error=self.error,
            out=str(self.out),
            inventory=self.inventory,
            job=self.job,
        )

    def start(self, req):
        title = req["title"]
        required(req["inventory"] == self.inventory, "Data source changed. Reload this page.")
        required(not self.job.get("running"), "Another animal is loading")
        df = self.tables[title]
        if self.active and self.active.b.title == title:
            return self.job
        key = uuid4().hex
        self.job = dict(key=key, title=title, running=True, status="Preparing recordings")

        def progress(text):
            with self.lock:
                self.job["status"] = text

        def run():
            try:
                if self.active:
                    self.active.b.trace.cache_clear()
                self.active = None
                ref = self.automatic_reference(title, self.cfg)
                cfg = dict(self.cfg,reference=ref) if ref else self.cfg
                bank = Audit(cfg, title, df, self.out, progress)
                with self.lock:
                    self.active = bank
                    self.job.update(running=False, status="Ready")
            except Exception as e:
                with self.lock:
                    self.job.update(running=False, error=str(e) or type(e).__name__)

        Thread(target=run, daemon=True).start()
        return self.job

    def call(self, path, q):
        with self.lock:
            if path == "list":
                return self.listing()
            if path == "configure":
                return self.configure(choose_config(**q))
            if path == "open":
                return self.start(q)
            required(q.get("key") == self.job.get("key"), "This view has changed. Reload the audit.")
            if path == "status":
                return self.job
            a = self.active
            required(a is not None and not self.job.get("running"), "Open an animal first.")
            if path == "overview":
                return a.overview()
            if path == "discover":
                return a.discover(q["version"], int(q["window"]))
            if path == "locate":
                return a.locate(q["text"])
            if path == "chain":
                return a.detail(q["track"], int(q["window"]))
            if path == "sites":
                required(a.b.windows is not None, "Full-shank cache missing")
                return a.b.windows.describe(int(q["i"]),int(q["j"]),q.get("mode","38"),
                                            q.get("raw") is True,q.get("full") is True)
            if path == "compare":
                return a.compare(int(q["i"]), int(q["j"]))
            if path == "trace":
                i = int(q["i"])
                required(0 <= i < len(a.b.names), "Invalid unit ID")
                return a.b.trace(i)
            if path == "change":
                return a.change(q)
            if path == "export":
                return a.export(q["version"])
            raise ValueError("Unknown request")


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, kind="application/json"):
        content = (
            data
            if isinstance(data, bytes)
            else json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        )
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:",
        )
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def permitted(self):
        host = self.headers.get("Host")
        return host in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        ) and ("Origin" not in self.headers or self.headers["Origin"] == "http://" + host)

    def do_GET(self):
        key = urlsplit(self.path).path
        if key == "/" and getattr(self.server, "three_only", False):
            key = "/three-sessions"
        if not self.permitted() or key not in STATIC:
            return self.reply(404, {"error": "Not found"})
        filename, kind = STATIC[key]
        self.reply(200, (HERE / filename).read_bytes(), kind)

    def do_POST(self):
        if (
            not self.permitted()
            or not self.path.startswith("/api/")
            or self.headers.get("X-Chain") != "1"
        ):
            return self.reply(403, {"error": "Local requests only"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            required(0 < size < 32768, "Invalid request length")
            req = json.loads(self.rfile.read(size))
            route = self.path[5:]
            if route.startswith("three-"):
                data = self.server.review.call(route, req)
            else:
                required(not self.server.three_only, "Only the Step 12a screen is available here")
                data = self.server.work.call(route, req)
                if route in ("list", "configure"):
                    data["threeSessions"] = (
                        self.server.review.available()
                        and Path(data["cfg"]["units"]).resolve() == self.server.review.units
                    )
            self.reply(200, data)
        except (
            OSError,
            KeyError,
            IndexError,
            ValueError,
            TypeError,
            RuntimeError,
            AttributeError,
        ) as exc:
            self.reply(400, {"error": str(exc)})
        except Exception:
            import traceback

            traceback.print_exc()
            self.reply(500, {"error": "Unexpected error. Check the Chain Audit terminal."})

    def log_message(self, *args):
        pass


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--units", default="", help="Units.csv or its Ephys folder")
    p.add_argument("--source", default="binary", choices=["binary", "r"])
    p.add_argument("--r-dir", default="", help="Folder of RTarray_<rat>_<session>.mat")
    p.add_argument("--sdf-dir", default="", help="Optional folder of per-unit SDF MAT files")
    p.add_argument("--reference", default="", help="Optional common-frame templates and coordinates")
    p.add_argument("--out", type=Path, default=HERE / "runs")
    p.add_argument("--port", type=int, default=8770)
    p.add_argument("--three-sessions", action="store_true", help="Serve only the selected Step 12a triples")
    p.add_argument("--no-browser", action="store_true")
    args = p.parse_args()
    cfg = choose_config(args.units, args.source, args.r_dir, args.sdf_dir, args.reference)
    from three_sessions import ThreeSessions
    out = args.out.expanduser().resolve()
    # Only the startup Units path can determine the Step 12a folder. Browser
    # configuration requests must never redirect writes to another project.
    units = cfg["units"] or (HERE / "data" / "Ephys" / "Units.csv")
    review = ThreeSessions(units, out)
    if args.three_sessions and not review.available():
        p.error("Missing Step 12a inputs. Run Step12a_AcrossDayStability.py --mode screen first.")
    app = None if args.three_sessions else Workbench(cfg, out)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as http:
        http.work = app
        http.three_only = args.three_sessions
        http.review = review
        url = f"http://127.0.0.1:{http.server_port}/"
        print(url, flush=True)
        if not args.no_browser:
            Timer(0.3, webbrowser.open, args=[url]).start()
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
