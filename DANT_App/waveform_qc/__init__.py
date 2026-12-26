"""Pre-tracking waveform QC. Adapted from the lab's DANT_touchup 0.2.0."""

from collections import Counter
import json

import h5py
import numpy as np
import pandas as pd

from arrays import geometry, raw_map, required, values
from . import touchup
from .kriging import PARAMETERS, RULE

SITE_FIELDS = [
    "session_index",
    "site_1based",
    "channel",
    "x_um",
    "y_um",
    "shank",
    "pitch_um",
    "channel_source",
]


def acquisition(raw, session, sites):
    """Map shared rows back to the original channel and native vertical pitch."""
    q = raw_map(raw)
    keys, active = geometry(raw)
    x, y, k, ids = [values(q, name) for name in ("xcoords", "ycoords", "kcoords", "chanMap")]
    if not k.size:
        k = np.ones_like(x)
    source = "chanMap"
    if not ids.size:
        ids = np.arange(1, len(x) + 1)
        source = "map row (no chanMap ID)"
    if len(ids) == len(active):
        ids = ids[active]
    required(
        len(ids) == len(keys)
        and np.all(np.isfinite(ids))
        and np.all(ids == ids.astype(int))
        and len(np.unique(ids)) == len(keys),
        "Invalid acquisition channel map.",
    )
    channel = dict(zip(keys, ids.astype(int)))
    native = {}
    for sx, _, sh in sites:
        if (sx, sh) not in native:
            gaps = np.diff(np.unique(y[(x == sx) & (k == sh)]))
            native[sx, sh] = min(gaps) if gaps.size else 0
    return [
        (session, i + 1, channel[site], *site, native[site[0], site[2]], source)
        for i, site in enumerate(sites)
    ]


def screen(root, table, mode, inspector=None):
    """Estimate from unmodified traces, record every change, check the MAT actually passed to pyDANT."""
    from .gallery import render

    out = root / "WaveformQC"
    out.mkdir()
    source = root / "spikeInfo.mat"
    mapping = root / "SiteChannels.csv"
    rows, arrays, n, scanned, days = touchup.scan(source, mapping, None, None, inspector=inspector)
    required(n == scanned == len(table), "Incomplete waveform screen.")
    proposed = [r for r in rows if r["action"] == "proposed"]
    applied = proposed if mode == "repair" else []
    for r in rows:
        required(table.iloc[r["row_1based"] - 1].UnitName == r["unit_id"], "QC unit identity mismatch.")
    for r in applied:
        r["action"] = "filled"
    if applied:
        source = root / "spikeInfo_original.mat"
        (root / "spikeInfo.mat").rename(source)
        touchup.apply(source, root / "spikeInfo.mat", arrays)
    render(out, proposed, arrays, "python run.py", source, mapping, touchup.mapping, touchup.geometry)
    touchup.write_table(out / "candidates.csv", touchup.FIELDS, rows)
    touchup.write_table(out / "repairs.csv", touchup.FIELDS, applied)
    np.savez_compressed(
        out / "traces.npz", **{f"row_{j+1}_site_{i+1}": v for (j, i), v in arrays.items()}
    )
    counts = Counter(r["unit_id"] for r in applied)
    table["WaveformRepairs"] = [counts[name] for name in table.UnitName]
    table["OriginalPeakSite"] = table.PeakSite
    table["OriginalPeakY_um"] = table.PeakY_um
    unresolved = []
    # Recalculate peaks after kriging without changing the original sorter key.
    # Only a unit's own shank was eligible for repair. Keep the binary peak in sync.
    with h5py.File(root / "spikeInfo.mat", "r+") as f, (root / "Waveforms.bin").open("r+b") as wf:
        g = f["spikeInfo"]
        for j, ref in enumerate(g["Waveform"][()].ravel()):
            w = f[ref][()].T
            missing = np.flatnonzero(~np.isfinite(w).all(axis=1))
            if len(missing):
                unresolved.extend((j + 1, table.iloc[j].UnitName, i + 1) for i in missing)
                continue
            peak = int(np.argmax(np.ptp(w, axis=1)))
            if peak + 1 != table.at[j, "PeakSite"]:
                required(table.at[j, "WaveformRepairs"] > 0, "Unexpected peak change")
                table.at[j, "PeakSite"] = peak + 1
                table.at[j, "PeakY_um"] = f[g["Ycoords"][j, 0]][0, peak]
                f[g["Channel"][j, 0]][0, 0] = peak + 1
                wf.seek(j * w.shape[1] * 8)
                wf.write(w[peak].astype("<f8").tobytes())
    pd.DataFrame(unresolved, columns=["row_1based", "UnitName", "site_1based"]).to_csv(
        out / "unresolved.csv", index=False
    )
    stats = dict(
        mode=mode,
        detector="pyDANT" if inspector is not None else "DANT_App",
        screened=n,
        eligible=len(proposed),
        repaired=len(applied),
        units=len(counts),
        review=len(rows) - len(proposed),
        unresolved=len(unresolved),
    )
    report = dict(
        **stats,
        sessions=days,
        input_file=source.name,
        input_sha256=touchup.sha(source),
        output_sha256=touchup.sha(root / "spikeInfo.mat"),
        rule=RULE,
        interpolation=dict(method="Laplacian kriging", shift_um=0, **PARAMETERS),
    )
    (out / "run.json").write_text(json.dumps(report, indent=2) + "\n")
    (out / "README.md").write_text(
        f"""# Pre-DANT waveform check

Screened {n} recordings in {len(days)} sessions. {len(proposed)} traces met the rule.
The {mode} run replaced {len(applied)} traces in {len(counts)} recordings.
{stats['review']} ambiguous dips remain unchanged. {len(unresolved)} contacts still contain nonfinite samples.

[Browse estimates](index.html) with the arrow keys. [Repairs](repairs.csv) lists applied changes.
[Candidates](candidates.csv) includes review-only dips. [Unresolved](unresolved.csv) lists nonfinite contacts.
Use [SiteChannels](../SiteChannels.csv) to identify a contact on the corresponding date.

The screen uses measured, connected sites on the same shank and in the same session.
A missing target needs strong, similar flanks one native vertical pitch above and below and a third donor.
The estimate uses zero-shift Laplacian kriging. Every waveform comes from a single unit.
The suppression score ranks signals for review and is not a probability.
The [parameters](run.json) and [original, predicted and flanking traces](traces.npz) support inspection.
Reproduce with `python run.py` from the parent folder. This generates a new run.
""",
        encoding="utf8",
    )
    required(
        not unresolved,
        f"{len(unresolved)} nonfinite contacts remain. See WaveformQC/unresolved.csv. Tracking stopped before fitting.",
    )
    return stats
