"""Rebuild an isolated pyDANT run from an exact list of lab RTarrays."""

from pathlib import Path
from hashlib import sha256
import json
import os
import sys
import time
import traceback

import hjson
import numpy as np
import pandas as pd
from arrays import (
    Raw,
    FIELDS,
    common_sites,
    event_arrays,
    observations,
    probe_sessions,
    required,
    trials_csv,
)
from matwriter import spike_info
from waveform_qc import acquisition, screen, SITE_FIELDS


def digest(path):
    h = sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def save(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf8"
    )
    tmp.replace(path)


def engine_settings(template, root, peth, ci, max_lag_samples=None):
    with template.open() as f:
        settings = hjson.load(f)
    settings.update(
        path_to_data=str(root),
        output_folder=str(root / "DANT_Output"),
        n_jobs=1,
        save_intermediate_results=True,
    )
    settings["motionEstimation"]["compute_ci"] = ci
    # The app screens the MAT and synchronizes peak exports before conversion.
    # Never infer a second generation of repairs from already repaired donors.
    settings["waveformCorrection"]["bad_channel_mode"] = "off"
    if max_lag_samples is not None:
        settings["waveformCorrection"]["max_lag_samples"] = max_lag_samples
    required(
        not settings["waveformCorrection"].get("path_to_motion"),
        "Use default settings with no external motion.",
    )
    if not peth:
        for group in ("motionEstimation", "sharedMotion", "clustering"):
            for key in ("features", "features_after_shared"):
                if key not in settings.get(group, {}):
                    continue
                sets = settings[group][key]
                for features in sets if sets and isinstance(sets[0], list) else [sets]:
                    if "PETH" in features:
                        features.remove("PETH")
                    required(features, "Removing PETH left an empty feature set.")
    return settings


def prepare(root, cfg, report):
    paths, rat = cfg["paths"], cfg["rat"]
    dates = list(paths)
    required(
        dates == sorted(dates) and len(dates) >= 2, "Choose at least two dates in chronological order."
    )
    report("Checking file identities and channel maps")
    sessions, maps = probe_sessions(paths, rat)
    for row, path in zip(sessions, paths.values()):
        row["path"] = path
    sites = common_sites(maps, cfg["low"], cfg["high"], cfg["shank"])
    required(
        sites, "Selected dates have no common sites. Check the range or process one bank at a time."
    )
    counts = pd.Series([s[2] for s in sites]).value_counts()
    required(
        counts.min() >= cfg["min_sites"],
        f"Need {cfg['min_sites']} shared sites per shank for the selected pyDANT settings.",
    )
    pd.DataFrame(sites, columns=["X_um", "Y_um", "ShankID"]).to_csv(root / "Sites.csv", index=False)
    all_trials = None
    if cfg["behavior"]:
        all_trials = trials_csv(cfg["behavior"], rat, dates)
        all_trials.to_csv(root / "Behavior.csv", index=False)
    excluded, records, event_log, spi, wfi = [], [], [], [], []
    channel_map = []
    peth_ok = True
    shape = None
    with spike_info(root / "spikeInfo.mat") as append, (root / "SpikeTimes.bin").open("wb") as sp, (
        root / "Waveforms.bin"
    ).open("wb") as wf:
        for session, (day, path) in enumerate(paths.items(), 1):
            report(f"Reading {day}  ·  {session} of {len(paths)}")
            with Raw(Path(path)) as raw:
                channel_map.extend(acquisition(raw, session, sites))
                trials = all_trials[all_trials.SessionName == day] if all_trials is not None else None
                events = event_arrays(raw, trials) if cfg["events"] else [np.array([])] * 3
                counts = {key: len(t) for key, t in zip(FIELDS, events)}
                for key, t in zip(FIELDS, events):
                    event_log.extend((rat, day, key, value) for value in t)
                before = len(records)
                for row, info in observations(
                    raw, sites, events, rat, day, session, cfg["region"], excluded
                ):
                    if shape is None:
                        shape = info["Waveform"].shape
                    required(shape == info["Waveform"].shape, f"Template sample count differs at {day}.")
                    if not np.isfinite(info["PETH"]).all() or np.ptp(info["PETH"]) == 0:
                        peth_ok = False
                    append(info)
                    t, w = info["SpikeTimes"], info["Waveform"][info["Channel"] - 1]
                    spi.append((row["UnitName"], sp.tell(), len(t)))
                    wfi.append((row["UnitName"], wf.tell(), len(w)))
                    sp.write(t.astype("<f8", copy=False).tobytes())
                    wf.write(w.astype("<f8", copy=False).tobytes())
                    records.append(row)
                sessions[session - 1].update(counts, included=len(records) - before)
    pd.DataFrame(channel_map, columns=SITE_FIELDS).to_csv(root / "SiteChannels.csv", index=False)
    df = pd.DataFrame(records)
    pd.DataFrame(sessions).to_csv(root / "SessionsUsed.csv", index=False)
    pd.DataFrame(excluded, columns=["UnitName", "SessionName", "Unit", "Reason"]).to_csv(
        root / "Excluded.csv", index=False
    )
    pd.DataFrame(event_log, columns=["RatName", "SessionName", "Event", "Time_ms"]).to_csv(
        root / "Events.csv", index=False
    )
    pd.DataFrame(spi, columns=["UnitName", "OffsetBytes", "NumSpikes"]).to_csv(
        root / "SpikeTimesIndex.csv", index=False
    )
    pd.DataFrame(wfi, columns=["UnitName", "OffsetBytes", "NumSamples"]).to_csv(
        root / "WaveformsIndex.csv", index=False
    )
    required(df.UnitName.is_unique, "Duplicate UnitName. Check SpikeNotes before tracking.")
    empty = [r["date"] for r in sessions if not r["included"]]
    required(
        not empty, "No usable units on " + ", ".join(empty) + ". Review Excluded.csv and reselect dates."
    )
    if not peth_ok:
        report("Using ACG and waveform features only. PETHs are disabled or incomplete.")
    return df, peth_ok, len(sites)


def labels_for_csv(labels):
    labels = np.asarray(labels, int).ravel()
    ids = labels.copy()
    missing = ids <= 0
    ids[missing] = max(0, int(ids.max())) + np.arange(1, missing.sum() + 1)
    return ids


def export(root, table, multi):
    from pyDANT.utils import Motion

    out = root / "DANT_Output"
    labels = np.load(out / "IdxCluster.npy").astype(int).ravel()
    xyz = np.load(out / "locations.npy")
    shank = np.load(out / "unit_shanks.npy").astype(int).ravel()
    required(len(labels) == len(table) == len(xyz) == len(shank), "pyDANT returned incomplete results")
    required(np.array_equal(shank, table.ShankID), "Peak shank mismatch. Check the channel map.")
    motions = {s: Motion.load(str(out / f"Shank{s}" if multi else out)) for s in set(shank)}
    shifts = np.array(
        [motions[s].get_motion(int(day), y) for day, y, s in zip(table.SessionIndex, xyz[:, 1], shank)]
    ).ravel()
    required(
        np.isfinite(shifts).all() and np.isfinite(xyz[:, :2]).all(), "Nonfinite locations or motion."
    )
    table["IdxCluster"] = labels
    table["ClusterID"] = labels_for_csv(labels)
    table["XRaw_um"] = table["XCorrected_um"] = xyz[:, 0]
    table["YRaw_um"] = xyz[:, 1]
    table["MotionShift_um"] = shifts
    table["YCorrected_um"] = xyz[:, 1] - shifts
    table["Depth"] = -table.YCorrected_um
    required(
        not table.duplicated(["ClusterID", "SessionName"]).any(), "Duplicate date in a curated track."
    )
    required(table.groupby("ClusterID").ShankID.nunique().max() == 1, "Cross-shank assignment detected.")
    table.to_csv(root / "Units.csv", index=False)
    (root / "Unit.csv").write_bytes((root / "Units.csv").read_bytes())
    return dict(
        units=len(table),
        tracks=int(table.ClusterID.nunique()),
        repeated=int(table.IdxCluster[table.IdxCluster > 0].nunique()),
        singletons=int((labels <= 0).sum()),
    )


def figure_notes(root):
    for p in (root / "DANT_Output").rglob("*"):
        if p.suffix.lower() not in (".png", ".pdf", ".svg", ".jpg"):
            continue
        rel = Path(os.path.relpath(root, p.parent))
        sources = [x.name for x in (root / "engine/pyDANT").glob("*.py") if p.stem in x.read_text()]
        p.with_suffix(".md").write_text(
            f"""# {p.stem}

This diagnostic was produced during the pyDANT run in [{root.name}]({rel}/).
The inputs are the RTarrays listed in [config.json]({rel}/config.json), [spikeInfo.mat]({rel}/spikeInfo.mat)
and [settings.json]({rel}/settings.json). The run extracts available templates and spiking features, estimates
motion and groups units across recording dates. The plot is an engine diagnostic, before independent chain review.

Output file [{p.name}](<{p.name}>). The plotting code is in [{' and '.join(sources) or 'pyDANT'}]({rel}/engine/pyDANT/).
Reproduce from the run folder with {chr(96)}python run.py{chr(96)}. Results go to a new sibling directory.
""",
            encoding="utf8",
        )


def run(root):
    root = Path(root).resolve()
    start = time.monotonic()

    def report(message, state="running", **data):
        print(message, flush=True)
        save(
            root / "status.json",
            dict(state=state, message=message, seconds=round(time.monotonic() - start, 1), **data),
        )

    try:
        cfg = json.loads((root / "config.json").read_text())
        required(not (root / "spikeInfo.mat").exists(), "Use run.py to make a new run.")
        report("Verifying inputs")
        checks = {}
        for path in cfg["inputs"]:
            checks[path] = digest(path)
            if cfg.get("hashes"):
                required(
                    checks[path] == cfg["hashes"][path],
                    f"Input changed since original run. Check {path}",
                )
        cfg["hashes"] = checks
        save(root / "config.json", cfg)
        np.random.seed(cfg["seed"])
        sys.path.insert(0, str(root / "engine"))
        import pyDANT

        required(
            Path(pyDANT.__file__).resolve().is_relative_to(root / "engine"),
            "Engine snapshot not loaded.",
        )
        table, peth, nsites = prepare(root, cfg, report)
        report("Checking for missing waveforms on the shared sites")
        qc = screen(root, table, cfg["qc"], inspector=getattr(pyDANT, "inspectWaveforms", None))
        print("Pre-DANT waveform check", qc, flush=True)
        lag = cfg.get("max_lag_samples")
        settings = engine_settings(root / "engine/settings.json", root, peth, cfg["ci"], lag)
        if lag is not None:
            required(
                hasattr(pyDANT, "waveformLagSamples") and pyDANT.waveformLagSamples(settings) == lag,
                "The saved pyDANT engine does not support the requested lag.",
            )
        save(root / "settings.json", settings)
        report(f"Converting spikeInfo.mat for {len(table)} units on {nsites} sites")
        pyDANT.spikeInfo2npy(settings)
        if not peth:
            (root / "peth.npy").rename(root / "peth_unused.npy")
        multi = table.ShankID.nunique() > 1
        report(
            f"Running pyDANT on {table.ShankID.nunique()} shank(s) with "
            + ("PETH, ACG and waveforms" if peth else "ACG and waveforms")
        )
        (pyDANT.runDANTMultiShank if multi else pyDANT.runDANT)(settings)
        if lag is not None:
            shifts = np.load(root / "DANT_Output/waveform_lag_samples.npy", mmap_mode="r")
            required(shifts.shape == (len(table), len(table)), "Invalid waveform lag matrix.")
        summary = export(root, table, multi)
        summary["max_lag_samples"] = lag
        summary.update(rat=cfg["rat"], sessions=len(cfg["paths"]), sites=nsites, peth=peth, qc=qc)
        if cfg.get("reference"):
            from benchmark import compare

            try:
                summary["reference"] = compare(table, cfg["reference"], cfg["rat"], root)
            except (ValueError, OSError) as exc:
                summary["comparison_warning"] = str(exc)
        figure_notes(root)
        report("Tracking complete", "complete", **summary)
    except Exception as exc:
        traceback.print_exc()
        try:
            figure_notes(root)
        finally:
            report(str(exc) or type(exc).__name__, "failed")
        raise


if __name__ == "__main__":
    run(Path(__file__).parent)
