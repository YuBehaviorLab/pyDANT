"""Save an immutable local copy of the selected SRT population and its review history."""
import csv
from datetime import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import secrets
import threading

ROOT = Path(__file__).resolve().parent / "results/curation"


def check(value, message):
    if not value:
        raise ValueError(message)


FINAL_NAME = "Units_M2_SRT_final.csv"
SNAPSHOT_NAME = "Units_M2_SRT_audited_kept.csv"
PUBLISH_LOCK = threading.RLock()


def final_path(folder=ROOT):
    """Keep drafts and receipts in the audit, and the figure CSV with the M2 data."""
    if Path(__file__).with_name("study_input.py").is_file():
        # new_audit.py installs an isolated study with its own selection and outputs.
        return folder / "audited_kept.csv"
    if folder.resolve() != ROOT.resolve():
        return folder / FINAL_NAME  # Custom save locations stay self-contained.
    project = Path(os.environ.get("M2_ROOT") or Path(__file__).resolve().parents[3])
    return project.expanduser().resolve() / "Results/Fig_M2Ephys_SRTST/Data/M2SRTPseudoPopulation" / FINAL_NAME


def final_info(folder=ROOT):
    """Report a saved file only if its on-disk checksum matches its receipt."""
    target = final_path(folder)
    receipt = (folder / target.name).with_suffix(".json")
    with PUBLISH_LOCK:
        if not target.exists():
            return None
        try:
            info = json.loads(receipt.read_text(encoding="utf-8"))
            if hashlib.sha256(target.read_bytes()).hexdigest() == info["sha256"]:
                return dict(info, file=str(target))
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return dict(file=str(target), error="Final CSV differs from its saved receipt. Check the dated copy.")


def complete(data):
    counts = data["counts"]
    rats = {r["rat"] for r in data["rows"] if r["catalog"]}
    return (bool(rats) and data["kept"] > 0 and data["pending"] == data["holds"] == 0
            and not any(r["held"] for r in data["rows"])
            and all(counts.get(rat, {}).get(field) == 0
                    for rat in rats | {"All rats"} for field in ("needed","pending","conflicts")))


def publish(snapshot, data):
    """Keep each dated save intact and replace the figure input atomically."""
    check(complete(data), "Save a snapshot until decisions, Same votes and groups are resolved.")
    folder = snapshot.parent
    source = snapshot / SNAPSHOT_NAME
    blob = source.read_bytes()
    digest = hashlib.sha256(blob).hexdigest()
    check(digest+"  "+source.name in (snapshot/"SHA256SUMS").read_text().splitlines(),
          "The saved population CSV has changed.")
    ids = [r["UnitID"] for r in csv.DictReader(io.StringIO(blob.decode("utf-8")))]
    check(len(ids) == len(set(ids)) == data["kept"] and
          ids == [r["unit"] for r in data["rows"] if r["keep"]], "Final UnitIDs differ from this save.")
    target = final_path(folder)
    receipt = (folder / target.name).with_suffix(".json")
    info = dict(kept=len(ids), original=len(data["rows"]), sha256=digest, snapshot=snapshot.name,
                saved=datetime.fromtimestamp(source.stat().st_mtime).astimezone().isoformat(timespec="seconds"),
                selection=data["selection"], mask="".join("1" if r["keep"] else "0" for r in data["rows"]),
                outside=sum(r["keep"] and not r["catalog"] for r in data["rows"]),
                rule=data["automatic"]["criterion"])
    target.parent.mkdir(parents=True, exist_ok=True)
    with PUBLISH_LOCK, tempfile.TemporaryDirectory(dir=target.parent) as tmp, \
            tempfile.TemporaryDirectory(dir=folder) as records:
        existing = final_info(folder)
        check(not existing or not existing.get("error"),
              "The existing final CSV changed outside the app. Dated snapshot saved at "+snapshot.name)
        new = Path(tmp)/FINAL_NAME
        new.write_bytes(blob)
        record = Path(records) / receipt.name
        record.write_text(json.dumps(info,indent=2)+"\n",encoding="utf-8")
        new.replace(target)
        record.replace(receipt)
        result = final_info(folder)
        check(result and result.get("sha256") == digest,"Could not verify final figure input.")
        return result


def save(request, manifest, folder=ROOT):
    data = request["screening"]
    check(data["schema"]=="DANT_Audit.population.v1" and data["selection"]==manifest["token"],
          "Step 4 selection changed. Refresh and save again.")
    original = {r["name"]:r for r in manifest["rows"]}
    rows = data["rows"]
    check(len(rows)==len(original)==data["original"] and
          all(r["unit"]==key and r["rat"]==original[key]["rat"] and type(r["keep"]) is bool
              for key,r in zip(original,rows)), "Incomplete or mismatched selection.")
    kept = [r["unit"] for r in rows if r["keep"]]
    check(len(kept)==data["kept"] and len(rows)-len(kept)==data["excluded"],"Inconsistent kept count.")
    ledger = list(csv.DictReader(io.StringIO(request["ledger"])))
    check(len(ledger)==len(rows) and all(
        line["UnitID"]==r["unit"] and line["Action"]==("Exclude" if not r["keep"] else "Hold" if r["held"] else "Keep")
        and line["SelectionHash"]==manifest["token"] for r,line in zip(rows,ledger)),"Audit CSV differs from the selection.")
    votes = {}
    for d in data["decisions"]:
        a,b,rat = d["a"],d["b"],d["rat"]
        check(a!=b and original[a]["rat"]==original[b]["rat"]==rat and rat.isalnum()
              and d["vote"] in ("Same","Different","Unsure",""),"Unexpected vote.")
        choice = ""
        if d["confirmed"]:
            check(d["keepOverride"] in ("",a,b) and d["vote"]=="Same", "Invalid manual choice.")
            choice = json.dumps(dict(pair="|".join(sorted([a,b])),token=data["selection"],keep=d["keepOverride"]))
        votes.setdefault(rat,[]).append([a,b,d["vote"],d.get("reviewer",""),d.get("note",""),d.get("date",""),
                                         int(bool(d["star"])),choice])
    when = datetime.now().astimezone()
    folder.mkdir(parents=True,exist_ok=True)
    name = when.strftime("%Y%m%d_%H%M%S")+"_"+str(len(kept))+"_kept_"+secrets.token_hex(3)
    dest = folder/name
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        out = Path(tmp)/"snapshot"
        out.mkdir()
        file = out/SNAPSHOT_NAME
        with file.open("w",newline="",encoding="utf-8") as stream:
            writer = csv.DictWriter(stream,fieldnames=manifest["rows"][0]["original"].keys())
            writer.writeheader()
            writer.writerows(original[uid]["original"] for uid in kept)
        with file.open(newline="",encoding="utf-8") as stream:
            check([r["UnitID"] for r in csv.DictReader(stream)]==kept,"Saved UnitID verification failed.")
        (out/"M2_SRT_population_audit.csv").write_text(request["ledger"],encoding="utf-8")
        (out/"M2_SRT_screening.json").write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")
        (out/"reviews").mkdir()
        header = ["UnitA","UnitB","Decision","Reviewer","Evidence","ReviewDate","Starred","PopulationChoice"]
        for rat,items in votes.items():
            with (out/"reviews"/(rat+"_identity_reviews.csv")).open("w",newline="",encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(header)
                writer.writerows(items)
        with (out/"counts.csv").open("w",newline="",encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["Rat","Step4","AutoOnly","AfterCuration","Excluded","DecisionsRemaining","SamePending","GroupsToCheck","InCatalog"])
            for rat in sorted({r["rat"] for r in rows})+["All rats"]:
                units = [r for r in rows if rat=="All rats" or r["rat"]==rat]
                n = sum(r["keep"] for r in units)
                auto = sum(r["autoKeep"] for r in units) if all(type(r.get("autoKeep")) is bool for r in units) else ""
                c = data["counts"].get(rat,{})
                check(not c or (c["n"]==len(units) and c["kept"]==n),"Summary mismatch.")
                writer.writerow([rat,len(units),auto,n,len(units)-n,c.get("needed"),c.get("pending"),
                                 c.get("conflicts"),sum(r["catalog"] for r in units)])
        (out/"README.md").write_text(f"""# SRT pseudopopulation snapshot

Saved locally on {when.isoformat(timespec='seconds')} with {data['automatic']['criterion']}. The audit retained {len(kept):,} of {len(rows):,} recordings. There are {data['pending']} pending Same votes and {data['holds']} groups to check. Pending and held recordings remain included.

- Use `Units_M2_SRT_audited_kept.csv` for the retained selection in Step 4 format.
- `M2_SRT_population_audit.csv` lists every starting recording, decision, retained representative and reason.
- `counts.csv` separates automatic and curated counts. Blank decision counts indicate unavailable screening.
- `M2_SRT_screening.json` contains population decisions, rule, groups, notes and membership.
- To recover population votes in a fresh browser profile with the same inputs, open a pair for each rat and use **Import reviews** with its CSV in `reviews/`. Set **Auto Same** to {data['automatic']['criterion']}. Imports only add missing pairs. Compare the resulting UnitIDs with the kept CSV.

Each save creates a new directory. The original Step 4 file, DANT tracks and cached population remain unchanged.
""",encoding="utf-8")
        digests=[hashlib.sha256(p.read_bytes()).hexdigest()+"  "+str(p.relative_to(out)) for p in sorted(out.rglob("*")) if p.is_file()]
        (out/"SHA256SUMS").write_text("\n".join(digests)+"\n")
        out.rename(dest)
    final = publish(dest, data) if request.get("final") is True and complete(data) else None
    return dict(final=final,folder=str(dest),file=str(dest/file.name),kept=len(kept),excluded=len(rows)-len(kept),
                pending=data["pending"],holds=data["holds"],saved=when.isoformat(timespec="seconds"))
