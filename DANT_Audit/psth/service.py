"""Local-only generation. No client-supplied filenames or source data paths."""
import hashlib
import json
import re
import tempfile
import threading
from pathlib import Path

from .compute import DATA, HERE, require
from .heatmap import RESULTS, compare, save

BUSY = threading.Lock()
MIME = {"pdf":"application/pdf", "png":"image/png", "csv":"text/csv",
        "md":"text/plain", "json":"application/json"}


def generate(request, manifest, rats):
    scope = request.get("scope")
    ref = request.get("reference")
    # Step 4 also includes rats without an all-session DANT catalog.
    allowed = {r["rat"] for r in manifest["rows"]}
    require(isinstance(scope,str) and (scope == "all" or scope in allowed)
            and re.fullmatch(r"[A-Za-z0-9_]+",scope), "Choose a Step 4 rat or all rats.")
    require(request.get("token")==manifest["token"], "Selection changed. Reload the list.")
    require(ref in ("original","subset"), "Choose original or subset landmarks.")
    valid = {u["name"] for u in manifest["rows"] if scope=="all" or u["rat"]==scope}
    def ids(key):
        values = request.get(key)
        require(isinstance(values,list) and 0 < len(values) <= len(valid)
                and all(isinstance(v,str) and v in valid for v in values)
                and len(values)==len(set(values)),"Check the selected "+key+" UnitIDs.")
        return sorted(values)
    kept = ids("kept")
    auto = ids("auto") if request.get("auto") is not None else None
    ctx = {k:request.get(k) for k in ("needed","pending","conflicts","uncovered")}
    require(all(v is None or type(v) is int and 0<=v<1000000 for v in ctx.values()),"Invalid review counts.")
    ctx["rule"] = request.get("rule")
    require(ctx["rule"] in ("off","hard","80","90","95","98","99"), "Check automatic rule.")
    ctx["automatic_kept"] = len(auto) if auto is not None else None
    if not BUSY.acquire(blocking=False):
        raise ValueError("A heatmap is being generated. Try again when it finishes.")
    try:
        c = compare(kept,rat=None if scope=="all" else scope,reference=ref,auto_selection=auto,data=DATA)
        key = [manifest["token"],c.report["inputs"],scope,ref,kept,auto,ctx,
               hashlib.sha256((HERE/"heatmap.py").read_bytes()).hexdigest()]
        run = hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()[:20]
        directory = RESULTS/run
        if not directory.exists():
            with tempfile.TemporaryDirectory(dir=RESULTS) as tmp:
                staging = Path(tmp)/"output"
                result = save(c,staging,context=ctx,published_folder=directory)
                staging.rename(directory)
        else:
            file = next(directory.glob("*_population_PSTH.json"),None)
            require(file is not None,"Incomplete figure folder. Check "+str(directory))
            result = json.loads(file.read_text())
        return dict(folder=str(directory),prefix="/psth/"+run+"/"+result["stem"],**result)
    finally:
        BUSY.release()


def artifact(route):
    match = re.fullmatch(r"/psth/([0-9a-f]{20})/([A-Za-z0-9_]+_population_PSTH)\.(png|pdf|csv|md|json)",route)
    if match:
        run,name,ext = match.groups()
        file = RESULTS/run/(name+"."+ext)
        if file.is_file() and file.resolve().is_relative_to(RESULTS.resolve()):
            return file.read_bytes(), MIME[ext]
    return b"Missing figure", "text/plain"
