#!/usr/bin/env python3
"""Extend the existing browser at response time, leaving its code, cache and reviews untouched."""
import argparse
import csv
import io
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import webbrowser
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit
from http.client import HTTPConnection

sys.dont_write_bytecode = True
from measurements import BROWSER, DEFAULT, HERE, ROOT, read_subjects
from dant_audit_agent import make_handler
from investigation import Investigation, QUESTIONS, digest, timestamp
import astra
import population
import audit_model
from urllib.parse import parse_qs
from screen_store import Store, intervening
from activity_history import acg_history

# A new pair page opens several plot, catalog and style requests at once.
class AuditServer(ThreadingHTTPServer):
    request_queue_size = 32


MAX_CSV = 24 * 1024 * 1024
API_BUSY = threading.Lock()


def read_selection(data, rats):
    """A file selects existing unit names only. Its contents never become model input or code."""
    if "path" in data:
        p = Path(data["path"].strip()).expanduser()
        if not p.is_absolute():
            p = ROOT / p
        if p.is_dir():
            p = p / "Units.csv"
        p = p.resolve()
        if (not p.is_relative_to(ROOT.resolve()) or p.suffix.lower() != ".csv" or not p.is_file()
                or p.stat().st_size > MAX_CSV):
            raise ValueError("Choose a project CSV or a folder containing Units.csv. Use the file picker for other folders.")
        text = p.read_text(encoding="utf-8-sig")
    else:
        text = data.get("csv", "").lstrip("\ufeff")
    if not text or len(text.encode()) > MAX_CSV:
        raise ValueError("Choose a nonempty UTF-8 CSV up to 24 MB.")
    rows = csv.DictReader(io.StringIO(text))
    cols = set(rows.fieldnames or [])
    keys = next((k for k in [("UnitA", "UnitB"), ("UnitName",), ("UnitID",)] if set(k) <= cols), None)
    if not keys:
        raise ValueError("Use columns UnitA and UnitB, or a list with UnitName or UnitID.")
    valid, skipped, mismatch = {}, 0, 0
    for row in rows:
        names = tuple((row.get(k) or "").strip() for k in keys)
        rat = names[0].partition("_")[0]
        if rat not in rats or any(n not in rats[rat].byname for n in names) or len(set(names)) != len(keys):
            skipped += 1
            continue
        if len(keys) == 1 and row.get("ClusterID"):
            if str(rats[rat].units[rats[rat].byname[names[0]]]["cluster"]) != row["ClusterID"].strip():
                mismatch += 1
                continue
        valid.setdefault(rat, {})[names] = None
    valid = {k: list(v) for k, v in valid.items() if len(keys) == 2 or len(v) >= 2}
    if not valid:
        raise ValueError("No compatible pair. Choose two known units from the same prepared rat. Check the ClusterIDs.")
    return {"pairs": len(keys) == 2, "groups": valid, "skipped": skipped, "mismatch": mismatch}


def save_case(record):
    folder = HERE / "assessments"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink():
        raise ValueError("Invalid assessment directory.")
    name = "audit_" + secrets.token_hex(10) + ".json"
    record["finished"] = timestamp()
    record["code_sha256"] = {x.name: digest(x) for x in [
        HERE / "measurements.py", HERE / "investigation.py", HERE / "astra.py", HERE / "server.py", HERE / "screen_store.py", HERE / "longitudinal.py", HERE / "pilot_check.py",
        BROWSER / "chains.py", BROWSER / "history.py", BROWSER / "screen.py", BROWSER / "prepare.py",
        BROWSER / "sources.py", BROWSER.parent / "audit_duplicates.py",
        BROWSER.parent / "features/code/s01_unit_features.py", BROWSER.parent / "features/code/s02_pairs_and_scores.py"]}
    with os.fdopen(os.open(folder / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(record, f, indent=2, allow_nan=False)
    return name


def handler_for(rats, bad, enable, store=None, windows=False):
    store = store or Store(rats,bad)
    Base = make_handler(rats, bad, DEFAULT)
    data_root=ROOT / "Results/Fig_M2Ephys_SRTST/Data"
    if windows:
        from window_scores import scorer, attach, update
        table38=population.manifest(data_root)
        original=audit_model.bundle(store,table38["token"])
        bundle38,scores38=attach(rats,original,data_root/population.FILES[0])
        for r in rats.values():
            r.window_model=scorer(r)
        save38=HERE/"results/curation_38"

    mode = bool(enable and os.environ.get("OPENAI_API_KEY", "").strip())
    info = dict(ready=mode, hasScreens=True, hasACGHistory=True, model=astra.MODEL, effort=astra.EFFORT, examples={},
                questions=QUESTIONS, default_csv=str(DEFAULT))
    page = (BROWSER / "template/index.html").read_text()
    if page.count("</body>") != 1 or 'id="workspace"' not in page:
        raise ValueError("Check compatibility with the original browser template.")
    page = page.replace("</head>", '<link rel="stylesheet" href="assistant.css"></head>')
    page = page.replace("</body>", (HERE / "assistant.html").read_text() +
                        '\n<script src="/population.js"></script>\n<script src="assistant.js"></script>\n<script src="activity_history.js"></script>\n</body>')

    if windows:
        page=page.replace("</head>",'<link rel="stylesheet" href="window_panel.css"></head>')
        page=page.replace('<script src="plots.js">','<script src="window_panel.js"></script><script src="plots.js">')
        page=page.replace(
            '<div id="waveCharts"></div>', '<div id="twoWindows"></div><div id="waveCharts"></div>')

    class Handler(Base):
        def send(self, content, mime="text/plain", status=200):
            if mime == "text/html" and status == 200:
                content = page
            return super().send(content, mime, status)

        def dispatch(self, post=False):
            port = self.server.server_port
            host = self.headers.get("Host")
            if host not in {f"localhost:{port}", f"127.0.0.1:{port}"}:
                return self.send("Local access only", status=403)
            route = urlsplit(self.path).path
            if not post and route == "/agent-health":
                return self.result({"app": "m2-pair-assistant", "ready": mode, "screens": 1, "population": 1, "bundledBrowser": 1, "naiveBayes": 1, "windows": windows})
            if not post and windows and route == "/":
                html=(HERE/"screens.html").read_text().replace('<main class="frame">',"""<main class="frame">
                <p style="background:#e6f6f3;padding:12px;border-left:4px solid #00685e"><b>38-site audit</b> · Both peak windows · Training positives need matched PSTH r ≥ 0.5. Auto Same uses the refitted model. Saved LDA, q+ and pilot flags describe the original screen. Votes and CSV saves here are separate from the original audit.</p>""")
                return Base.send(self,html,"text/html")
            if not post and route in ("/", "/screens.css", "/screens.js", "/population.js"):
                src = HERE / (route.lstrip("/") or "screens.html")
                return Base.send(self, src.read_bytes(), {".html":"text/html", ".css":"text/css",
                                                         ".js":"text/javascript"}[src.suffix])
            if not post and route.startswith("/psth/"):
                from psth.service import artifact
                blob, mime = artifact(route)
                return self.send(blob, mime, 404 if mime=="text/plain" and blob==b"Missing figure" else 200)
            if not post and route == "/population":
                try:
                    table = population.manifest(ROOT / "Results/Fig_M2Ephys_SRTST/Data")
                    if windows and table["token"]!=bundle38["token"]:
                        raise ValueError("Refit the changed selection.")
                    return self.result(dict(table, catalogs=list(rats), automatic=bundle38 if windows else audit_model.bundle(store,table["token"])))
                except (OSError, KeyError, TypeError, ValueError, csv.Error) as error:
                    return self.result({"error": "Population actions unavailable. "+str(error)})
            if not post and route == "/screens":
                from save_curation import final_info, final_path
                if windows:
                    target=final_path(save38)
                    return self.result(dict(store.roster(),ready=mode,saveDirectory=str(target.parent),
                                             finalPath=str(target),finalCSV=final_info(save38)))
                target = final_path()
                return self.result(dict(store.roster(), ready=mode, saveDirectory=str(target.parent),
                                        finalPath=str(target), finalCSV=final_info()))
            if not post and route.startswith("/saved/"):
                try:
                    _, _, name, run, resource = route.split("/")
                    folder, meta = store.read(rats[name], run)
                    if resource == "summary.json":
                        return self.result(meta)
                    if resource in ("pairs", "candidates.csv", "coverage.csv", "adjacent_pilot.csv"):
                        file = folder / ("candidates.csv" if resource == "pairs" else resource)
                        if digest(file)!=meta["files"][file.name][1]:
                            raise ValueError("Saved evidence is damaged. Redo the screen.")
                        if windows and resource in ("pairs","candidates.csv") and run == bundle38["rats"][name]["run"]:
                            with file.open() as stream:
                                reader=csv.DictReader(stream)
                                rows=update(list(reader),scores38[name])
                            if resource=="candidates.csv":
                                buff=io.StringIO()
                                fields=list(rows[0]) if rows else [*reader.fieldnames, "bayes", "P_same_38", "Waveform_method"]
                                writer=csv.DictWriter(buff,fieldnames=fields)
                                writer.writeheader()
                                writer.writerows(rows)
                                return self.send(buff.getvalue(),"text/csv")
                            if urlsplit(self.path).query=="view=population":
                                return self.result(dict(rows=rows,membership=population.snapshot(rats[name], rows, data_root)))
                            return self.result(rows)
                        if resource == "pairs":
                            with file.open() as stream:
                                rows = list(csv.DictReader(stream))
                            if urlsplit(self.path).query == "view=population":
                                base = ROOT / "Results/Fig_M2Ephys_SRTST/Data"
                                return self.result(dict(rows=rows, membership=population.snapshot(rats[name], rows, base)))
                            return self.result(rows)
                        return self.send(file.read_bytes(), "text/csv")
                except (ValueError, KeyError, OSError, TypeError):
                    pass
                return self.result({"error":"Saved screen is unavailable or outdated. Return to the rat list."},404)
            parts = route.split("/")
            if post and route in ("/population-psth","/save-curation"):
                action = route[1:]
            elif len(parts) != 4 or parts[1] != "r" or parts[2] not in rats:
                return super().dispatch(post)
            else:
                rat, action = rats[parts[2]], parts[3]
            if not post:
                if windows and action in ("window_panel.css","window_panel.js"):
                    return self.send((HERE/action).read_bytes(),"text/css" if action.endswith(".css") else "text/javascript")
                if windows and action=="plots.js":
                    js=(BROWSER/"template/plots.js").read_text()
                    prefix="function drawWaves(v) {"
                    if js.count(prefix)!=1:
                        raise ValueError("Check plotting template")
                    return self.send(js.replace(prefix,(HERE/"window_plot_entry.js").read_text()),"text/javascript")
                if windows and action in ("site-windows","bayes"):
                    try:
                        q=parse_qs(urlsplit(self.path).query)
                        i,j=(rat.valid_index(q[k][0]) for k in ("i","j"))
                        if action=="bayes":
                            return self.result(scorer(rat).score(i,j))
                        raw=q.get("raw",["false"])[0]=="true"
                        full=q.get("full",["false"])[0]=="true"
                        return self.result(scorer(rat).windows.describe(i,j,q.get("mode",["38"])[0],raw,full))
                    except (KeyError,IndexError,TypeError,ValueError,OSError) as exc:
                        return self.result({"error":str(exc)},400)
                if action == "bayes":
                    try:
                        q=parse_qs(urlsplit(self.path).query)
                        table=population.manifest(ROOT / "Results/Fig_M2Ephys_SRTST/Data")
                        raw=audit_model.bundle(store,table["token"])
                        return self.result(audit_model.pair_score(store,rat,raw.get("rats",{}).get(rat.name),
                                                                  q["i"][0],q["j"][0]))
                    except (KeyError,IndexError,TypeError,ValueError,OSError):
                        return self.result({"reason":"Model unavailable"})
                if action == "assistant-info":
                    return self.result(info)
                if action in ("assistant.css", "assistant.js", "activity_history.js"):
                    return self.send((HERE / action).read_bytes(),
                                     "text/css" if action.endswith("css") else "text/javascript")
                if action == "browser.js":
                    script = (BROWSER / "template/browser.js").read_text()
                    script = script.replace("search for chains across up to three session steps.",
                        "search for chains. In the original pilot view the limit is three steps. In All sessions you can also use every date.")
                    # Add choices to the existing per-rat CSV without modifying the shared browser.
                    script = script.replace("if(r.star||r.note.trim()||r.decision)",
                        "if(field==='decision')window.setPopulationVote?.(r,i,j); if(r.star||r.note.trim()||r.decision)")
                    script = script.replace("'ClusterID_A','ClusterID_B']]", "'ClusterID_A','ClusterID_B','PopulationChoice']]")
                    script = script.replace("a.cluster,b.cluster]);", "a.cluster,b.cluster,r.population?JSON.stringify(r.population):'']);")
                    script = script.replace("reviewer:get('Reviewer'),decision};",
                        "reviewer:get('Reviewer'),decision,population:populationAudit.importChoice(get('PopulationChoice'),a,b,decision)};")
                    return self.send(script, "text/javascript")
                if action == "agent.js":
                    # The shared page uses relative URLs. Keep its selected run with graph and pair calls.
                    script = (BROWSER / "template/agent.js").read_text()
                    script = script.replace("const response=await fetch(action,", """
  const scan = new URLSearchParams(location.search).get('scan');
  if(scan && ['pair','analyze'].includes(action)){
    body={...body,scan};
    action='full-'+action;
  }
  const response=await fetch(action,""").replace(
                        "within three session steps.", "${result.run?'across all sessions.':'within three session steps.'}")
                    return self.send(script, "text/javascript")
                if action == "assistant-guide":
                    return self.send((HERE / "README.md").read_text())
            if not post or action not in ("population-psth", "save-curation", "select-data", "inspect-local", "ask-astra", "screen-job", "screen-files", "full-pair", "full-analyze", "intervening", "acg-history"):
                return super().dispatch(post)
            if (self.headers.get("Origin") != "http://" + host
                    or (action not in ("full-pair","full-analyze") and self.headers.get("X-Audit") != "pair")
                    or self.headers.get_content_type() != "application/json"):
                return self.result({"error": "Use the local assistant panel."}, 403)
            try:
                limit = MAX_CSV * 2 if action in ("select-data","save-curation") else 4000000
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= limit:
                    raise ValueError("Request size is outside the supported range.")
                req = json.loads(self.rfile.read(size))
                if not isinstance(req, dict):
                    raise ValueError("Expected an object.")
                if action == "save-curation":
                    from save_curation import save
                    if windows:
                        if req["screening"]["automatic"]["sha256"]!=bundle38["sha256"]:
                            raise ValueError("Model changed. Reload before saving.")
                        return self.result(save(req,population.manifest(data_root),folder=save38))
                    return self.result(save(req, population.manifest(ROOT / "Results/Fig_M2Ephys_SRTST/Data")))
                if action == "population-psth":
                    from psth.service import generate
                    table = population.manifest(ROOT / "Results/Fig_M2Ephys_SRTST/Data")
                    return self.result(generate(req, table, rats))
                if action == "select-data":
                    return self.result(read_selection(req, rats))
                if action == "screen-files":
                    return self.result(store.preflight(rat,req["paths"]))
                if action == "screen-job":
                    return self.result(store.start(rat, req.get("action"), req.get("previous"),req.get("token")))
                if action == "acg-history":
                    return self.result(acg_history(rat, req))
                if action == "intervening":
                    return self.result(intervening(rat, rat.byname[req["a"]], rat.byname[req["b"]]))
                if req.get("scan") or action in ("full-pair","full-analyze"):
                    rat=store.subject(rat,req.get("scan"))
                if action == "full-pair":
                    record=rat.pair(dict(req,include_chain=True))
                    if windows:
                        record.update(rat.window_model.score(rat.valid_index(req["a"]),rat.valid_index(req["b"])))
                        record["wf_r"]=record.get("wf")
                    return self.result(record)
                if action == "full-analyze":
                    return self.result(rat.analyze(req))
                case = Investigation(rat, req)
                if action == "inspect-local":
                    return self.result(case.local(req.get("topic", "pair")))
                if not mode or req.get("consent") is not True:
                    return self.result({"error": "Astra is off or this request was not approved."}, 403)
                question, prior = req.get("question", "").strip(), req.get("prior", [])
                if not 1 <= len(question) <= 2000 or not isinstance(prior, list) or len(prior) > 4 or any(
                        not isinstance(v, str) or len(v) > 2500 for v in prior):
                    raise ValueError("Check the question or conversation length.")
                if not API_BUSY.acquire(blocking=False):
                    return self.result({"error": "Astra is already investigating another question."}, 409)
                try:
                    return self.ask(case, question, prior)
                finally:
                    API_BUSY.release()
            except (ConnectionResetError, BrokenPipeError):
                return
            except (ValueError, csv.Error) as e:
                return self.result({"error": str(e)[:240]}, 400)
            except (OSError, KeyError, TypeError, AttributeError, IndexError):
                return self.result({"error": "Check the selected recording names, file and analysis controls."}, 400)

        def ask(self, case, question, prior):
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()

            def event(**data):
                self.wfile.write((json.dumps(data, allow_nan=False) + "\n").encode())
                self.wfile.flush()

            case.notify = lambda msg: event(step=msg)
            try:
                case.prepare()
                if any("unavailable" in v for v in case.baseline.values()):
                    raise RuntimeError("A local measurement failed. Review the evidence before sending a question.")
                astra.run(case, question, prior)
            except (ConnectionResetError, BrokenPipeError):
                case.record["error"] = "Browser disconnected."
                raise
            except RuntimeError as e:
                case.record["error"] = str(e)
            except Exception as e:
                case.record["error"] = f"Investigation stopped ({type(e).__name__}). No assessment."
            finally:
                try:
                    case.record["saved"] = save_case(case.record)
                except Exception:
                    case.record["save_warning"] = "Local save failed. Download JSON before leaving this pair."
            event(record=case.record)
    return Handler


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8767)
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--windows", action="store_true",help="38-site review with separate saves")
    p.add_argument("--enable-openai", action="store_true", help="Require an API key and confirmation in the panel")
    args = p.parse_args()
    if args.enable_openai and not os.environ.get("OPENAI_API_KEY", "").strip():
        p.error("Supply the key in the launching Terminal or start without --enable-openai.")
    if args.windows and args.port in (8767,8768):
        p.error("Choose a separate port for the 38-site study, e.g. 8776.")
    rats, bad = read_subjects(DEFAULT)
    while True:
        try:
            server = AuditServer(("127.0.0.1", args.port), handler_for(rats, bad, args.enable_openai, windows=args.windows))
            break
        except OSError:
            base = "http://127.0.0.1:" + str(args.port)
            try:
                # This handshake must stay on loopback even with a macOS system proxy.
                conn = HTTPConnection("127.0.0.1", args.port, timeout=2)
                try:
                    conn.request("GET", "/agent-health")
                    response = conn.getresponse()
                    if response.status != 200:
                        raise ValueError("Unexpected local server")
                    existing = json.loads(response.read(2048))
                finally:
                    conn.close()
                if existing["app"] != "m2-pair-assistant" or existing["ready"] != args.enable_openai:
                    raise ValueError()
                if bool(existing.get("windows")) != args.windows:
                    raise ValueError("Different audit version")
                if not existing.get("screens"):
                    if args.port != 8767:raise ValueError()
                    print("An earlier pair browser is open on 8767. Using 8768 for the updated interface.")
                    print("Reviews are separate for each port. Export your earlier reviews and import them here.")
                    args.port=8768
                    continue
            except Exception:
                p.error("Port busy. Stop the other launcher with Control-C before switching modes.")
            print("Already running. Restart the original server to change the key.")
            if not args.no_browser:
                webbrowser.open(base)
            return
    server.first = next(iter(rats))
    url = f"http://127.0.0.1:{server.server_port}/"
    print(url, "·", "Astra enabled, confirmation required" if args.enable_openai else "Local measurements only", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
