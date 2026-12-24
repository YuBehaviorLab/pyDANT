"""Verify a saved DANT_Audit study and optionally list qualifying pairs with both IDs retained.

Python 3.11+. Call with --app /path/to/DANT_Audit --port 8771 [--report new.csv].
Reads the current final save. Never changes the cohort, votes or original data.
"""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.parse import quote


def require(test, message):
    if not test:
        raise ValueError(message)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def window_edges(app, base_sha, policy, selected, rats):
    """Verify the expanded evidence and use its scores for the retained-pairs report."""
    version = "two-windows-38-psth-0.5-v1"
    require(policy["version"] == version, "Unknown 38-site model")
    signature = hashlib.sha256(version.encode())
    selected_sha = sha(selected)
    edges = {}
    for name in sorted(rats):
        require(Path(name).name == name and name not in {"", ".", ".."}, "Invalid rat name")
        root = app / "browser/cache" / name / "windows_v1"
        fit = root / "model.json"
        model = read_json(fit)
        screen = root / "screen.json"
        layer = read_json(screen)
        signature.update(sha(screen).encode())
        require(layer["version"] == model["version"] == version and
                layer["model"] == sha(fit) and layer["original"] == base_sha and
                layer["selection"] == selected_sha and layer["run"] == rats[name]["run"] and
                model["folds"] == sha(root / "folds.npz") and
                model["library"] == sha(root / "metadata.json"),
                "Changed 38-site evidence for " + name)
        edges[name] = layer
    require(signature.hexdigest() == policy["sha256"], "Changed 38-site model or scores")
    return edges


def verify(app, port, report, windows=False):
    saved = app / "results" / ("curation_38" if windows else "curation")
    private = (app / "study_input.py").exists()
    project = app.parent if private else app.parents[2]
    data = project / "Results/Fig_M2Ephys_SRTST/Data"
    selected = data / ("selected.csv" if private else "Units_M2_SRT_selected.csv")
    final = saved / "audited_kept.csv" if private else data / "M2SRTPseudoPopulation/Units_M2_SRT_final.csv"
    if windows and not private:
        final = saved / "Units_M2_SRT_final.csv"
    if not final.exists():
        raise FileNotFoundError(f"Check the project path and Save final CSV first. Missing {final}")
    receipt = read_json(saved / final.with_suffix(".json").name)
    if private:
        setup = read_json(project / "setup.json")
        require(setup["selection"] == receipt["selection"], "Study setup and final selection differ")
    snap = saved / receipt["snapshot"]
    require(snap.resolve().parent == saved.resolve(), "Unexpected snapshot location")
    for line in (snap / "SHA256SUMS").read_text().splitlines():
        fingerprint, name = line.split("  ", 1)
        f = snap / name
        require(f.resolve().is_relative_to(snap.resolve()) and sha(f) == fingerprint, f"Checksum failed for {name}")
    require(sha(final) == receipt["sha256"] == sha(snap / "Units_M2_SRT_audited_kept.csv"), "Final CSV differs from snapshot")
    state = read_json(snap / "M2_SRT_screening.json")
    log = read_csv(snap / "M2_SRT_population_audit.csv")
    src, kept = read_csv(selected), read_csv(final)
    ids = [r["UnitID"] for r in src]
    require(all(ids) and len(ids) == len(set(ids)) == receipt["original"] == state["original"], "Source IDs are missing or repeated")
    require(ids == [r["UnitID"] for r in log] == [r["unit"] for r in state["rows"]], "Audit or source order changed")
    require(state["selection"] == receipt["selection"] and all(r["SelectionHash"] == state["selection"] for r in log),
            "Selection mismatch")
    require(not state["holds"] and not state["pending"] and not any(state["counts"]["All rats"][k]
            for k in ("needed", "conflicts", "pending")), "Unresolved votes or groups")
    require(all(r["Action"] in ("Keep", "Exclude") for r in log), "Check unresolved entries")
    require(kept == [r for r, line in zip(src, log) if line["Action"] == "Keep"], "CSV fields or row order differ")
    names = {r["UnitID"] for r in kept}
    require(len(names) == len(kept) == state["kept"] == receipt["kept"] == len(src) - state["excluded"],
            "Count mismatch")
    require([r["UnitID"] for r in kept] == [r["unit"] for r in state["rows"] if r["keep"]], "JSON and CSV disagree")
    require(all(r["KeptUnitID"] in names for r in log), "An exclusion lacks a retained representative")
    excluded = {r["unit"] for r in state["rows"] if not r["keep"]}
    outside = {r["unit"] for r in state["rows"] if not r["catalog"]}
    require(len(outside) == receipt["outside"] and not (outside & excluded), "Check unscreened recordings")
    print("Snapshot", snap.name, "|", receipt["rule"])
    print(len(src), "selected =", len(kept), "kept +", state["excluded"], "excluded")
    print("Outside catalogs", sum(not r["catalog"] for r in state["rows"]), "| final SHA-256", receipt["sha256"])
    policy = state["automatic"]
    mode = str(policy["mode"])
    if mode == "off":
        print("Manual only. No automatic threshold to check.")
        return
    require(mode in {"80", "90", "95", "98", "99", "hard"}, "Unknown rule")
    models = app / "results/rat_bayes_20261216/models.json"
    inv = app / "results/population_screen_20261216/inputs.json"
    model = read_json(models)
    inputs = read_json(inv)
    original_sha = sha(models)
    layers = window_edges(app, original_sha, policy, selected, model["rats"]) if windows else {}
    require((windows or original_sha == policy["sha256"]) and sha(inv) == model["inputs"] and
            model["token"] == state["selection"] == inputs["selection_sha256"] and
            inputs["selection"] == sha(selected), "Model, inventory or input list changed")
    require(inputs["reviewed_behavior"] == sha(project / "m2_paper_project/ms_data/Behavior_reviewed.csv"),
            "Reviewed trial table changed")
    require(set(model["rats"]) == set(inputs["sources"]), "Model coverage changed")
    votes = {tuple(sorted((r["a"], r["b"]))): r["vote"] for r in state["decisions"]}
    ledger = {r["UnitID"]: r for r in log}
    runs = {r["rat"]: r["runs"] for r in state["availableRuns"]}
    findings = []
    for rat, trained in model["rats"].items():
        run = trained["run"]
        require(run in runs[rat] and run == inputs["sources"][rat]["run"], "Different saved run for " + rat)
        pairs = app / "results" / rat / run / "candidates.csv"
        source = inputs["sources"][rat]
        require(sha(pairs) == source["pairs_sha256"], "Candidate list changed for " + rat)
        require(sha(pairs.parent / "summary.json") == source["summary_sha256"] and
                sha(pairs.parent / "scores.npy") == trained["scores"] == source["scores_sha256"],
                "Summary or scores changed for " + rat)
        original = read_csv(pairs)
        index = len(original)
        if windows:
            require(layers[rat]["candidates"] == source["pairs_sha256"], "38-site candidate list changed")
        for e in (layers[rat] if windows else trained)["edges"]:
            a, b = e["a"], e["b"]
            if e["number"]:
                n = e["number"]
                require([original[n-1][k] for k in ("UnitA", "UnitB")] == [a, b], "Pair index mismatch")
                scope = "population"
            else:
                index += 1
                n, scope = index, "extra"
            qualifies = e["hard"] if mode == "hard" else e["p"] is not None and e["p"] > int(mode)/100
            if not qualifies or a not in names or b not in names:
                continue
            vote = votes.get(tuple(sorted((a, b))), "")
            link = f"http://127.0.0.1:{port}/r/{quote(rat)}/?scan={run}&scope={scope}#{quote(a)}~{quote(b)}"
            findings.append(dict(Rat=rat, PairNumber=n, List="Pseudopopulation" if scope=="population" else "Extra pairs",
                P_same=e["p"], UnitA=a, UnitB=b, DirectVote=vote, TrackA=e["trackA"], TrackB=e["trackB"],
                CorrectA=ledger[a]["CorrectTotal"], CorrectB=ledger[b]["CorrectTotal"], Waveform_r=e["wf"],
                ACG_r=e["acg"], Corrected_um=e["um"], SharedDate=e["overlap"], GroupA=ledger[a]["GroupMembers"],
                GroupB=ledger[b]["GroupMembers"], ConfirmedPairsA=ledger[a]["ConfirmedPairs"],
                ConfirmedPairsB=ledger[b]["ConfirmedPairs"], Rule=receipt["rule"], Snapshot=snap.name, Inspect=link))
    findings.sort(key=lambda e: (-(e["P_same"] or 0), e["Rat"], e["PairNumber"]))
    print("Rule met and both retained", len(findings), "| no direct vote", sum(not r["DirectVote"] for r in findings))
    if report and findings:
        with report.open("x", encoding="utf-8-sig", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(findings[0]))
            writer.writeheader()
            writer.writerows(findings)
        print("Review separately", report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--port", type=int, required=True, help="Local audit port for the Inspect links")
    parser.add_argument("--report", type=Path, help="A new CSV path. Written only when there are pairs to check.")
    parser.add_argument("--windows", action="store_true", help="Verify the separate 38-site review")
    options = parser.parse_args()
    verify(options.app.expanduser().resolve(), options.port, options.report, options.windows)
