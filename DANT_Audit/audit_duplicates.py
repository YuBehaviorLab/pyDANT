#!/usr/bin/env python3
"""Screen cross-session unit pairs in one DANT probe export. Source files are read-only."""
import argparse
from collections import defaultdict
from datetime import date
import html
import json
import shlex
from pathlib import Path

import h5py
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.linalg import cho_factor, cho_solve
from scipy.ndimage import gaussian_filter1d

EVENTS = ["PressTime", "TriggerTime", "ReleaseTime"]
EVENT_LABELS = ["Press", "Trigger", "Release"]
BIN_MS = 10
SIGMA_MS = 25
EDGES = np.arange(-300, 501, BIN_MS)
MID = (EDGES[:-1] + EDGES[1:]) / 2
NEIGHBORS = 14
MAX_LAG = 2
MIN_CONTACTS = 4
MIN_ENERGY = 0.5
MIN_TRIALS = 12
WAVE_THRESHOLD = 0.90
PSTH_THRESHOLD = 0.50
COLORS = ["#135a80", "#be5e25"]


def read_dant_table(dant, rat):
    curated = dant / "DANT_Output_Curated.csv"
    path = curated if curated.is_file() else dant / "DANT_Output.csv"
    columns = ["Sessions", "SessionIDs", "UnitsSpikeInfo", "Units", "Channels", "NumInChannels"]
    members = []
    for r in pd.read_csv(path, dtype=str).to_dict("records"):
        for session, session_id, source, sorter, channel, sequence in zip(
            *(r[k].split(",") for k in columns), strict=True
        ):
            uid = f"{rat}_{session}_Ch{channel}_Unit{sequence}"
            members.append((uid, int(r["ClusterID"]), int(session_id), int(source) - 1, int(sorter)))
    return pd.DataFrame(members, columns=["UnitName", "DANT_ID", "DANTSession", "SourceRow", "SorterUnit"])


def read_units(ephys, dant, rat):
    units = pd.read_csv(ephys / "Units.csv", dtype={"SessionName": str})
    units = units.loc[units.RatName.eq(rat)].copy()
    if units.empty:
        raise ValueError(f"No exported units for {rat}")
    units = units.merge(read_dant_table(dant, rat), on="UnitName", how="left", validate="one_to_one")
    if units.SourceRow.isna().any() or not units.Unit.eq(units.SorterUnit).all():
        raise ValueError("Units.csv and the supplied DANT probe export do not match")
    if units.ShankID.nunique(dropna=False) != 1 or units.ShankID.isna().any():
        raise ValueError("This adapter expects one verified shank per DANT output")
    units = units.sort_values(["SessionName", "UnitName"]).reset_index(drop=True)
    members = units[["DANT_ID", "ClusterID"]].drop_duplicates()
    if members.DANT_ID.duplicated().any() or members.ClusterID.duplicated().any():
        raise ValueError("Raw DANT and exported clusters disagree about the identity partition")
    index = pd.read_csv(ephys / "SpikeTimesIndex.csv")
    units = units.merge(index[["UnitName", "OffsetBytes", "NumSpikes"]],
                        on="UnitName", how="left", validate="one_to_one")
    if units[["OffsetBytes", "NumSpikes"]].isna().any().any():
        raise ValueError("Missing spike-time index entry")
    return units


def read_locations(units, dant):
    directory = dant / "DANT_Output"
    idx = units.SourceRow.to_numpy(int)
    with h5py.File(directory / "Output.mat", "r") as f:
        output = f["Output"]
        session = output["Sessions"][()].ravel().astype(int)[idx]
        if not np.array_equal(session, units.DANTSession):
            raise ValueError("DANT session indices disagree with Output.mat")
        locations = output["Locations"][()].T[idx, :2]
        motion = output["Motion"]
        linear = motion["Linear"][()].ravel()[session - 1]
        constant = motion["Constant"][()].ravel()[session - 1]
        scale = motion["LinearScale"][()].item()
    corrected = locations.copy()
    corrected[:, 1] -= scale * linear * locations[:, 1] + constant
    if not np.allclose(corrected[:, 1], -units.Depth, rtol=0, atol=1e-5):
        raise ValueError("Reconstructed DANT position disagrees with exported drift-corrected Depth")
    with h5py.File(directory / "spikeInfo.mat", "r") as f:
        info = f["spikeInfo"]
        def geometry(i):
            return np.column_stack([f[info[k][i, 0]][()].ravel() for k in ("Xcoords", "Ycoords", "Kcoords")])
        representatives = units.drop_duplicates("DANTSession").SourceRow.to_numpy(int)
        sites = geometry(representatives[0])
        if any(not np.array_equal(sites, geometry(i)) for i in representatives[1:]):
            raise ValueError("The DANT sessions do not share the same contact geometry")
        if not np.array_equal(sites[:, 2], np.full(len(sites), units.ShankID.iloc[0])):
            raise ValueError("The contact map contains another shank")
    units[["XRaw_um", "YRaw_um"]] = locations
    units[["XCorrected_um", "YCorrected_um"]] = corrected
    units["MotionShift_um"] = locations[:, 1] - corrected[:, 1]
    endpoints = sites[:, 1].min(), sites[:, 1].max()
    with h5py.File(directory / "Output.mat", "r") as f:
        motion = f["Output/Motion"]
        at_ends = (scale * motion["Linear"][()].reshape(-1, 1) * np.asarray(endpoints)
                   + motion["Constant"][()].reshape(-1, 1))
    return sites[:, :2], (at_ends.min(), at_ends.max())


def spatial_kernel(target, known, shift):
    """Spikes.krigWaveform kernel, with targets read at y + shift on the raw probe."""
    dx = np.abs(target[:, None, 0] - known[None, :, 0])
    dy = np.abs(target[:, None, 1] + shift - known[None, :, 1])
    return np.exp(-dx / 20 - dy / 30)


def read_waveforms(units, dant, sites, template_endpoints):
    indices = units.SourceRow.to_numpy(int)
    neighbors = np.argsort(np.linalg.norm(sites[:, None] - sites[None, :], axis=2),
                           axis=1, kind="stable")[:, :NEIGHBORS]
    ridge = cho_factor(spatial_kernel(sites, sites, 0) + .01 * np.eye(len(sites)))
    with h5py.File(dant / "DANT_Output/spikeInfo.mat", "r") as f, \
            h5py.File(dant / "DANT_Output/Waveforms.mat", "r") as reference:
        field = f["spikeInfo/Waveform"]
        fields = field[()].ravel()
        saved = reference["waveforms_corrected"]
        samples = saved.shape[1]
        if saved.shape[2] != len(sites) or len(sites) < NEIGHBORS or saved.shape[0] not in (1, 2):
            raise ValueError("Unexpected DANT corrected-waveform dimensions")
        # Variant 0 is freshly kriged to a single zero-motion grid. Variant 1 is raw.
        contacts = np.empty((len(units), 2, NEIGHBORS), np.int16)
        waves = np.empty((len(units), 2, NEIGHBORS, samples), np.float32)
        order = np.argsort(indices)
        errors = []
        validate = set(units.drop_duplicates("DANTSession").index)
        validate.update(units.index[units.UnitName.str.contains("Ch285_") & units.SessionName.isin(["20241002", "20241003"])])
        n_templates = saved.shape[0]
        anchors = np.linspace(*template_endpoints, n_templates) if n_templates == 2 else [0.0]

        def evaluate(coeff, targets, shift):
            return spatial_kernel(targets, sites, shift) @ coeff

        positions = units.MotionShift_um.to_numpy()
        for k in order:
            source = indices[k]
            raw = f[fields[source]][()].T
            if raw.shape != (len(sites), samples) or not np.isfinite(raw).all():
                raise ValueError(f"Invalid raw waveform for {units.UnitName.iloc[k]}")
            coeff = cho_solve(ridge, raw)
            peak = np.ptp(raw, axis=1).argmax()
            shift = positions[k]
            estimate = sites[peak] - [0, shift]
            target_dist = np.linalg.norm(sites - estimate, axis=1)
            targets = np.flatnonzero(target_dist <= 250)
            corrected = evaluate(coeff, sites[targets], shift)
            main = targets[np.ptp(corrected, axis=1).argmax()]
            near = neighbors[main]
            contacts[k] = [near, neighbors[peak]]
            waves[k, 0] = evaluate(coeff, sites[near], shift)
            waves[k, 1] = raw[neighbors[peak]]
            if k in validate:
                original = saved[:, :, :, source].transpose(0, 2, 1)
                rebuilt = [evaluate(coeff, sites, shift - anchor) for anchor in anchors]
                abs_err = float(np.max(np.abs(original - rebuilt)))
                peak_err = float(np.max(np.abs(waves[k, 0] - evaluate(coeff, sites, shift)[near])))
                full_peak = int(np.ptp(evaluate(coeff, sites, shift), axis=1).argmax())
                errors.append((units.UnitName.iloc[k], abs_err, peak_err, main == full_peak))
    audit = pd.DataFrame(errors, columns=["UnitName", "MaxSavedTemplateError_source_units",
                                         "MaxFloat32StorageError_source_units", "LocalPeakEqualsFullProbe"])
    if audit.MaxSavedTemplateError_source_units.max() > 1e-5 or not audit.LocalPeakEqualsFullProbe.all():
        raise ValueError(f"Waveform correction validation failed: {audit.to_string(index=False)}")
    waves -= waves[..., :8].mean(axis=-1, keepdims=True)
    return contacts, waves, audit


def psth_input(ephys, rat):
    b = pd.read_csv(ephys / "Behavior.csv", dtype={"SessionName": str})
    valid_events = (b.PressTime < b.TriggerTime) & (b.TriggerTime < b.ReleaseTime)
    b = b.loc[b.RatName.eq(rat) & b.Performance.eq("Correct") & b.Cue.eq(1)
              & b.FP.gt(0) & np.isfinite(b[EVENTS]).all(axis=1) & valid_events].copy()
    # Preserve the protocol and extra-tone condition when comparing across days.
    b["ExtraToneTimes"] = b.ExtraToneTimes.astype("string").fillna("none")
    b["ExtraToneVolume"] = b.ExtraToneVolume.fillna(-1)
    b = b.sort_values("PressTime")
    fields = ["SessionName", "Task", "TaskFamily", "CueTypes", "FP", "ExtraToneTimes", "ExtraToneVolume"]
    groups = defaultdict(dict)
    for (session, *condition), group in b.groupby(fields, sort=False):
        if len(group) >= MIN_TRIALS:
            groups[session][tuple(condition)] = group[EVENTS].to_numpy()
    return groups


def standardize(x):
    x = x - x.mean(axis=-1, keepdims=True)
    norms = np.linalg.norm(x, axis=-1, keepdims=True)
    # Flat PSTHs have undefined shape similarity.
    return np.divide(x, norms, out=np.full_like(x, np.nan), where=norms > 1e-10)


def read_spikes(row, spike_file):
    offset, count = int(row.OffsetBytes), int(row.NumSpikes)
    if offset < 0 or offset % 8 or offset // 8 + count > len(spike_file):
        raise ValueError(f"Invalid spike offset for {row.UnitName}")
    spikes = spike_file[offset // 8:offset // 8 + count]
    return np.sort(spikes) if (np.diff(spikes) < 0).any() else spikes


def psth_for_session(units, group, spike_file):
    rates = {}
    for condition, events in group.items():
        edges = events.T[..., None] + EDGES
        curves = []
        reliability = []
        for row in units.itertuples(index=False):
            spikes = read_spikes(row, spike_file)
            counts = np.diff(np.searchsorted(spikes, edges), axis=-1)
            halves = np.stack([counts[:, split::2, :].mean(axis=1) for split in (0, 1)])
            summary = np.concatenate([counts.mean(axis=1)[None], halves], axis=0)
            smoothed = gaussian_filter1d(summary * (1000 / BIN_MS), SIGMA_MS / BIN_MS, axis=-1)
            curves.append(smoothed[0])
            reliability.append((standardize(smoothed[1]) * standardize(smoothed[2])).sum(axis=-1))
        curve = np.asarray(curves, dtype=np.float32)
        rates[condition] = (curve, standardize(curve), np.asarray(reliability), len(events))
    return rates


def combined_psth(left, right, a, b):
    keys = sorted(left.keys() & right.keys(), key=lambda k: (k[3], str(k)))
    z = np.full((len(a), 3, len(keys)), np.nan)
    rel = np.full((len(a), 2, 3, len(keys)), np.nan)
    na = nb = 0
    for k, key in enumerate(keys):
        _, va, ra, n_a = left[key]
        _, vb, rb, n_b = right[key]
        z[..., k] = np.clip(np.einsum("iet,iet->ie", va[a], vb[b]), -1, 1)
        rel[:, 0, :, k] = ra[a]
        rel[:, 1, :, k] = rb[b]
        na += n_a
        nb += n_b
    return np.column_stack([nanmean(z, axis=(1, 2)), nanmean(z, axis=2),
                            nanmean(rel, axis=(2, 3)), np.full(len(a), len(keys)),
                            np.isfinite(z).sum(axis=(1, 2)), np.full(len(a), na), np.full(len(a), nb)])


def nanmean(x, axis):
    count = np.isfinite(x).sum(axis=axis)
    return np.divide(np.nansum(x, axis=axis), count, out=np.full(count.shape, np.nan), where=count > 0)


def waveform_score(a, b, contacts, waves, energy):
    # Each call compares a single representation on the shared physical contacts.
    n, nt = len(a), waves.shape[1]
    per_template = np.full((n, nt), np.nan)
    details = np.full((n, nt, 5), np.nan)
    for t in range(nt):
        match = contacts[a, t, :, None] == contacts[b, t, None, :]
        use = match.any(axis=2)
        j = match.argmax(axis=2)
        total = use.sum(axis=1)
        a_energy = (energy[a, t] * use).sum(axis=1) / np.maximum(energy[a, t].sum(axis=1), 1e-10)
        b_energy = (np.take_along_axis(energy[b, t], j, axis=1) * use).sum(axis=1)
        b_energy /= np.maximum(energy[b, t].sum(axis=1), 1e-10)
        eligible = (total >= MIN_CONTACTS) & (a_energy >= MIN_ENERGY) & (b_energy >= MIN_ENERGY)
        if not eligible.any():
            continue
        take = np.flatnonzero(eligible)
        ua, ub = a[take], b[take]
        mask = use[take, :, None]
        other = np.take_along_axis(waves[ub, t], j[take, :, None], axis=1)
        width = waves.shape[-1]
        wa = waves[ua, t, :, MAX_LAG:width - MAX_LAG]
        samples = mask.sum(axis=1).ravel() * wa.shape[-1]

        def normalize(v):
            centered = (v - (v * mask).sum(axis=(1, 2))[:, None, None] / samples[:, None, None]) * mask
            den = np.sqrt(np.sum(centered ** 2, axis=(1, 2)))[:, None, None]
            return np.divide(centered, den, out=np.zeros_like(centered), where=den > 0)

        va = normalize(wa)
        scores = np.column_stack([
            (va * normalize(other[:, :, MAX_LAG + lag:width - MAX_LAG + lag])).sum(axis=(1, 2))
            for lag in range(-MAX_LAG, MAX_LAG + 1)
        ])
        best = scores.argmax(axis=1)
        per_template[take, t] = np.clip(scores[np.arange(len(take)), best], -1, 1)
        details[take, t] = np.column_stack([best - MAX_LAG, total[take], a_energy[take],
                                            b_energy[take], np.full(len(take), t + 1)])
    safe = np.where(np.isfinite(per_template), per_template, -np.inf)
    best_t = safe.argmax(axis=1)
    r = np.arange(n)
    return np.column_stack([per_template[r, best_t], details[r, best_t], per_template])


def make_pairs(units, psths, contacts, waves, args, forced_pair=False):
    groups = units.groupby("SessionName", sort=True).indices
    sessions = list(groups)
    energy = np.ptp(waves, axis=-1) ** 2
    location = units[["XCorrected_um", "YCorrected_um"]].to_numpy()
    raw = units[["XRaw_um", "YRaw_um"]].to_numpy()
    ids = units.DANT_ID.to_numpy()
    names = units.UnitName.to_numpy()
    peaks = np.ptp(waves, axis=-1).max(axis=2)
    sessions_out = []
    table_out = []
    for prev, after in zip(sessions, sessions[1:]):
        gap = (date.fromisoformat(after) - date.fromisoformat(prev)).days
        if args.max_gap_days and gap > args.max_gap_days and not forced_pair:
            continue
        ia, ib = groups[prev], groups[after]
        distance = np.linalg.norm(location[ia, None] - location[ib], axis=2)
        i, j = np.where(distance < args.radius if not forced_pair else np.ones(distance.shape, bool))
        if not len(i):
            continue
        a, b = ia[i], ib[j]
        def score_variant(variant):
            sl = slice(variant, variant + 1)
            return np.concatenate([
                waveform_score(a[k:k + 1024], b[k:k + 1024], contacts[:, sl], waves[:, sl], energy[:, sl])
                for k in range(0, len(a), 1024)
            ])[:, :5]

        waveform, uncorrected = score_variant(0), score_variant(1)
        psth = combined_psth(psths[prev], psths[after], i, j)
        m = pd.DataFrame({
            "UnitA": names[a], "UnitB": names[b], "A": a, "B": b, "SessionGapDays": gap,
            "DANT_A": ids[a], "DANT_B": ids[b], "SameDANT": ids[a] == ids[b],
            "CorrectedDistance_um": distance[i, j], "RawDistance_um": np.linalg.norm(raw[a] - raw[b], axis=1),
        })
        wcols = ["Waveform_r", "Lag_samples", "SharedContacts", "EnergyFractionA", "EnergyFractionB"]
        m[wcols] = waveform
        m[["Raw" + col for col in wcols]] = uncorrected
        m["WaveformCorrectionDelta_r"] = m.Waveform_r - m.RawWaveform_r
        m["AmplitudeA_uV"] = args.waveform_scale * peaks[a, 0]
        m["AmplitudeB_uV"] = args.waveform_scale * peaks[b, 0]
        m["AmplitudeB_over_A"] = m.AmplitudeB_uV / m.AmplitudeA_uV
        m[["PSTH_r", "Press_r", "Trigger_r", "Release_r", "SplitHalfA_r", "SplitHalfB_r",
           "MatchedConditions", "ScoredTraces", "MatchedTrialsA", "MatchedTrialsB"]] = psth
        m["ReviewScore"] = .65 * m.Waveform_r + .35 * m.PSTH_r
        m["PassPilotScreen"] = ~m.SameDANT & m.Waveform_r.ge(args.waveform_min_r) & m.PSTH_r.ge(args.psth_min_r)
        table_out.append(m)
        sessions_out.append((prev, after, gap, len(m), int(m.Waveform_r.notna().sum()), int(m.PSTH_r.notna().sum())))
    if not table_out:
        raise ValueError("No cross-session pairs. Check dates, radius, and recording-gap limit.")
    return pd.concat(table_out, ignore_index=True), pd.DataFrame(sessions_out, columns=[
        "SessionA", "SessionB", "GapDays", "Pairs", "WaveformScored", "PSTHScored"])


def cross_session_ranks(pairs, units):
    """Rank endpoint competitors within the same opposing session."""
    eligible = pairs.ReviewScore.notna() & ~pairs.SameDANT
    m = pairs.loc[eligible].copy()
    for direction, other in (("A", "B"), ("B", "A")):
        opposing_session = units.SessionName.to_numpy()[m[other]]
        ranks = m.groupby([m[direction], opposing_session]).ReviewScore.rank(ascending=False, method="min")
        pairs.loc[ranks.index, f"RankFor{direction}"] = ranks
    return pairs


def format_value(value, digits=2):
    return f"{value:.{digits}f}" if np.isfinite(value) else "n/a"


def plot_overview(pairs, anchors, path, args):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), layout="constrained")
    fig.suptitle(f"{args.rat} | Cross-session duplicate-neuron screen", x=.02, ha="left", weight="bold")
    ax = axes[0]
    q = pairs.loc[~pairs.SameDANT & pairs.Waveform_r.notna() & pairs.PSTH_r.notna()]
    points = ax.scatter(q.Waveform_r, q.PSTH_r, c=q.CorrectedDistance_um, s=5, cmap="viridis",
                        alpha=.20, rasterized=True)
    linked = pairs.loc[pairs.SameDANT & pairs.Waveform_r.notna() & pairs.PSTH_r.notna()]
    ax.scatter(linked.Waveform_r, linked.PSTH_r, color="0.27", marker="+", s=10, alpha=.25,
               label="Same DANT ID", rasterized=True)
    ax.axvline(args.waveform_min_r, color="0.35", linestyle=":", lw=1)
    ax.axhline(args.psth_min_r, color="0.35", linestyle=":", lw=1)
    colorbar = fig.colorbar(points, ax=ax, pad=.02, shrink=.82)
    colorbar.set_label("Corrected distance (µm)")
    colorbar.solids.set_alpha(1)
    ax.set(xlabel="Corrected waveform correlation", ylabel="Matched PSTH correlation",
           title="Nearby pairs with both scores", xlim=(-1.02, 1.07), ylim=(-1.03, 1.04))
    ax = axes[1]
    raw = pairs.loc[pairs.RawWaveform_r.notna() & pairs.Waveform_r.notna()]
    for same, col in [(False, "#4b85a3"), (True, "#ac7935")]:
        q = raw.loc[raw.SameDANT.eq(same)]
        ax.scatter(q.RawWaveform_r, q.Waveform_r, color=col, s=4, alpha=.14, rasterized=True,
                   label="Same DANT ID" if same else "Different DANT IDs")
    ax.plot([-1, 1], [-1, 1], color="0.32", linestyle=":", lw=1)
    ax.set(xlabel="Raw waveform correlation", ylabel="Corrected waveform correlation",
           title="Effect of reapplying DANT drift", xlim=(-1.03, 1.04), ylim=(-1.03, 1.07))
    for k, (_, p) in enumerate(anchors.iterrows()):
        mark = "*" if k == 0 else "D"
        col = "#b32241" if k == 0 else "#141541"
        label = "Anchor" if k == 0 else f"Alternative {k}"
        axes[0].scatter(p.Waveform_r, p.PSTH_r, s=100 if k == 0 else 35, marker=mark,
                        color=col, edgecolors="white", linewidth=.6, zorder=5, label=label)
        axes[1].scatter(p.RawWaveform_r, p.Waveform_r, s=100 if k == 0 else 35, marker=mark,
                        color=col, edgecolors="white", linewidth=.6, zorder=5)
    if len(linked) or len(anchors):
        axes[0].legend(loc="lower right", frameon=False, fontsize=8, markerscale=1.3)
    axes[1].legend(loc="lower right", frameon=False, fontsize=8, markerscale=2)
    save_figure(fig, path)


def save_figure(fig, path):
    for extension, dpi in [("png", 250), ("pdf", 250)]:
        fig.savefig(path.with_suffix(f".{extension}"), dpi=dpi, facecolor="white")
    plt.close(fig)


def plot_pair(p, units, sites, contacts, waves, psths, args, path):
    a, b = int(p.A), int(p.B)
    u, v = units.iloc[a], units.iloc[b]
    left, right = psths[u.SessionName], psths[v.SessionName]
    keys = sorted(left.keys() & right.keys(), key=lambda k: (k[3], str(k)))
    row_a = a - units.index[units.SessionName.eq(u.SessionName)][0]
    row_b = b - units.index[units.SessionName.eq(v.SessionName)][0]
    nrows = 2 + max(1, len(keys))
    fig, axes = plt.subplots(nrows, 3, figsize=(10, 2.0 + 1.48 * nrows), layout="constrained")
    fig.suptitle(
        f"{u.UnitName}  /  {v.UnitName}\n"
        f"DANT {p.DANT_A} / {p.DANT_B}   ·   Distance {p.RawDistance_um:.1f} → {p.CorrectedDistance_um:.1f} µm"
        f"   ·   PSTH r {format_value(p.PSTH_r)}\n"
        f"Applied drift {u.MotionShift_um:.1f} / {v.MotionShift_um:.1f} µm"
        f"   ·   Split-half r {format_value(p.SplitHalfA_r)} / {format_value(p.SplitHalfB_r)}",
        fontsize=11, weight="bold"
    )
    for plot_row, variant, label, r, raw_lag in [
        (0, 1, "Raw", p.RawWaveform_r, p.RawLag_samples),
        (1, 0, "Kriged", p.Waveform_r, p.Lag_samples),
    ]:
        common, ia, ib = np.intersect1d(contacts[a, variant], contacts[b, variant], return_indices=True)
        wa, wb = waves[a, variant, ia], waves[b, variant, ib]
        power = np.ptp(wa, axis=1) + np.ptp(wb, axis=1) if len(common) else np.array([])
        show = np.argsort(-power)[:3]
        lag = int(raw_lag) if np.isfinite(raw_lag) else 0
        time = (np.arange(waves.shape[-1]) - waves.shape[-1] // 2) / (args.sample_rate / 1000)
        vmax = max(1, float(np.max(np.abs([wa[show], wb[show]]))) * args.waveform_scale) if len(show) else 1
        for cell, ax in enumerate(axes[plot_row]):
            if cell >= len(show):
                ax.set_axis_off()
                if cell == 0:
                    ax.text(.05, .5, f"{label} · no shared contacts", transform=ax.transAxes)
                continue
            j = show[cell]
            for x, y, col in [(time, wa[j], COLORS[0]),
                              (time - lag / (args.sample_rate / 1000), wb[j], COLORS[1])]:
                ax.plot(x, y * args.waveform_scale, color=col, lw=1.1)
            xy = sites[common[j]]
            ax.set(title=f"Site x={xy[0]:g}, y={xy[1]:g} µm", ylim=(-1.05 * vmax, 1.05 * vmax))
            if cell == 0:
                ax.set_ylabel(f"{label} (µV)\nr = {format_value(r)}")
            if plot_row == 1:
                ax.set_xlabel("Waveform time (ms)")
    for k, condition in enumerate(keys):
        fa, _, _, na = left[condition]
        fb, _, _, nb = right[condition]
        for j, ax in enumerate(axes[k + 2]):
            ax.plot(MID, fa[row_a, j], color=COLORS[0], lw=1.4)
            ax.plot(MID, fb[row_b, j], color=COLORS[1], lw=1.4)
            ax.axvline(0, color="0.55", lw=.7, linestyle=":")
            ax.set(title=f"{EVENT_LABELS[j]} · FP {condition[3]:g} ms", xlim=(EDGES[0], EDGES[-1]))
            if j == 0:
                ax.set_ylabel(f"Rate (Hz)\n{na} / {nb} trials")
            if k == len(keys) - 1:
                ax.set_xlabel("Time from event (ms)")
    if not keys:
        for ax in axes[2]:
            ax.set_axis_off()
        axes[2, 0].text(.05, .5, "No shared condition met the trial-count cutoff")
    for ax in axes.flat:
        for spine in ("top", "right"):
            ax.spines[spine].set_visible(False)
    save_figure(fig, path)
    path.with_suffix(".md").write_text(
        f"# {u.UnitName} and {v.UnitName}\n\n"
        "Blue is the earlier session and orange is the later session. Waveform panels show the three highest-amplitude "
        "shared contacts per representation. Both scores use all eligible shared contacts and choose a time lag of at "
        "most two samples. PSTHs show full-trial means for shared conditions. The pair has no identity decision.\n\n"
        f"Inputs and analysis are documented in [README](../README.md). Outputs are `{path.name}.png` and "
        f"`{path.name}.pdf`. Reproduce this pair with: \n\n"
        f"```sh\n{args.command} --pair {u.UnitName} {v.UnitName} --out <new-directory>\n```\n",
        encoding="utf-8",
    )


def audit_anchor_alternatives(anchors, units, ephys):
    rows = []
    with (ephys / "SpikeTimes.bin").open("rb") as binary:
        spikes = np.memmap(binary, mode="r", dtype="<f8")
        target = units.iloc[int(anchors.iloc[0].B)]
        primary = read_spikes(target, spikes)
        for p in anchors.iloc[1:].itertuples():
            other = units.iloc[int(p.B)]
            alternate = read_spikes(other, spikes)
            result = {
                "UnitA": target.UnitName, "UnitB": other.UnitName, "SpikesA": len(primary),
                "SpikesB": len(alternate), "UniqueExactSharedTimes": len(np.intersect1d(primary, alternate)),
            }
            for width in (0.1, 0.5, 1.0, 2.0):
                close = np.searchsorted(alternate, primary + width, side="right") - np.searchsorted(alternate, primary - width)
                result[f"Pairs_abs_lag_le_{width:g}_ms"] = int(close.sum())
            rows.append(result)
    return pd.DataFrame(rows)


def write_browser(rows, path, summary, overview):
    records = []
    for p in rows.itertuples():
        kind = "Anchor" if p.ReviewLabel == "anchor" else "Anchor alternative" if p.ReviewLabel == "anchor alternative" else "Screen"
        values = [kind, p.UnitA, p.UnitB, f"{p.DANT_A} / {p.DANT_B}"]
        values += [format_value(x) for x in (p.CorrectedDistance_um, p.RawWaveform_r, p.Waveform_r, p.PSTH_r,
                                            p.SplitHalfA_r, p.SplitHalfB_r, p.RankForA, p.RankForB)]
        records.append("<tr>" + "".join(f"<td>{html.escape(v)}</td>" for v in values)
                       + f'<td><a href="{p.Figure}">Inspect</a></td></tr>')
    heading = ["Group", "Earlier recording", "Later recording", "DANT IDs", "Distance (µm)", "Raw r",
               "Kriged r", "PSTH r", "Split A", "Split B", "Rank A", "Rank B", "Figure"]
    href = '<p><a href="pairwise_similarity.png">Pairwise scatter</a> · <a href="ranked_candidates.csv">Ranked CSV</a></p>' if overview else ""
    body = f"""<!doctype html>
<meta charset="utf-8">
<title>Duplicate-neuron review</title>
<style>
body {{ font: 15px system-ui; max-width: 1450px; margin: 32px auto; padding: 0 20px; color: #172633 }}
table {{ border-collapse: collapse; font-size: 13px; width: 100% }}
th, td {{ padding: 8px; border-bottom: 1px solid #dbe3e9; text-align: left }}
th {{ background: #eaf1f6 }} a {{ color: #135a80 }} input {{ padding: 8px; width: 300px }}
</style>
<h1>{html.escape(summary["Rat"])} duplicate-neuron review</h1>
<p>{summary["Pairs"]:,} nearby pairs. {summary["PilotCandidates"]:,} meet the provisional screen. Ranks compare different-ID pairs for the same opposing session. {len(rows)} pair figures are shown here.</p>
{href}
<label>Filter by unit <input id="query" type="search" placeholder="e.g. Ch285"></label>
<table><thead><tr>{''.join(f'<th>{s}</th>' for s in heading)}</tr></thead><tbody>{''.join(records)}</tbody></table>
<script>
const query = document.getElementById('query');
query.addEventListener('input', () => {{
  const term = query.value.toLowerCase().trim();
  for (const row of document.querySelectorAll('tbody tr')) row.hidden = !row.textContent.toLowerCase().includes(term);
}});
</script>
"""
    path.write_text(body, encoding="utf-8")


def get_anchor_rows(pairs, anchor_names):
    if not anchor_names:
        return pairs.iloc[:0].copy()
    u, v = sorted(anchor_names)
    hit = pairs.UnitA.eq(u) & pairs.UnitB.eq(v)
    if hit.sum() != 1:
        raise ValueError("Anchor missing from the requested session and distance search")
    # Show the competing recording on the anchor channel, if present, even outside the score cutoffs.
    prefix = v.rsplit("_Unit", 1)[0] + "_Unit"
    alternatives = pairs.loc[pairs.UnitA.eq(u) & pairs.UnitB.str.startswith(prefix) & ~hit]
    out = pd.concat([pairs.loc[hit], alternatives.sort_values("ReviewScore", ascending=False)])
    out["ReviewLabel"] = ["anchor"] + ["anchor alternative"] * len(alternatives)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ephys", type=Path, required=True)
    parser.add_argument("--dant", type=Path, required=True)
    parser.add_argument("--rat", required=True)
    parser.add_argument("--out", type=Path, required=True, help="New or empty output directory")
    parser.add_argument("--anchor", nargs=2, metavar=("UNIT_A", "UNIT_B"))
    parser.add_argument("--pair", nargs=2, metavar=("UNIT_A", "UNIT_B"), help="Inspect one specified cross-session pair")
    parser.add_argument("--radius", type=float, default=500, help="Strict cutoff in micrometers")
    parser.add_argument("--max-gap-days", type=int, default=0, help="0 permits all adjacent recording dates")
    parser.add_argument("--shortlist-figures", type=int, default=16)
    parser.add_argument("--waveform-min-r", type=float, default=WAVE_THRESHOLD)
    parser.add_argument("--psth-min-r", type=float, default=PSTH_THRESHOLD)
    parser.add_argument("--waveform-scale", type=float, required=True, help="Raw source units to µV")
    parser.add_argument("--sample-rate", type=float, default=30000, help="Waveform sample rate in Hz")
    args = parser.parse_args()
    if args.radius <= 0 or args.shortlist_figures < 0 or args.max_gap_days < 0 or args.waveform_scale <= 0 or args.sample_rate <= 0:
        parser.error("Radius, scaling and sample rate must be positive and counts must be nonnegative")
    if not (-1 <= args.waveform_min_r <= 1 and -1 <= args.psth_min_r <= 1):
        parser.error("Correlation cutoffs must be within [-1, 1]")
    if args.out.exists() and any(args.out.iterdir()):
        parser.error("Choose a new or empty output directory")
    args.out.mkdir(parents=True, exist_ok=True)
    command = ["python", "audit_duplicates.py", "--ephys", str(args.ephys), "--dant", str(args.dant),
               "--rat", args.rat, "--waveform-scale", str(args.waveform_scale), "--sample-rate", str(args.sample_rate)]
    args.command = shlex.join(command)
    units = read_units(args.ephys, args.dant, args.rat)
    if args.pair:
        units = units.loc[units.UnitName.isin(args.pair)].reset_index(drop=True)
        if len(units) != 2 or units.SessionName.nunique() != 2:
            parser.error("Both names must be present and from different sessions")
    sites, template_refs = read_locations(units, args.dant)
    print(f"{len(units):,} units across {units.SessionName.nunique()} sessions; reapplying drift correction", flush=True)
    contacts, waves, validation = read_waveforms(units, args.dant, sites, template_refs)
    validation.to_csv(args.out / "correction_validation.csv", index=False)
    np.savez_compressed(
        args.out / "waveform_review_features.npz",
        UnitName=units.UnitName.to_numpy(str), Variant=np.array(["kriged", "raw"]),
        SiteXY_um=sites, ContactIndex=contacts, Waveform_uV=waves * args.waveform_scale,
        Time_ms=(np.arange(waves.shape[-1]) - waves.shape[-1] // 2) * (1000 / args.sample_rate),
    )
    behavior = psth_input(args.ephys, args.rat)
    with (args.ephys / "SpikeTimes.bin").open("rb") as binary:
        spike_file = np.memmap(binary, mode="r", dtype="<f8")
        psths = {session: psth_for_session(group, behavior[session], spike_file)
                 for session, group in units.groupby("SessionName", sort=False)}
        del spike_file
    print("Comparing pairs and ranking different-ID candidates", flush=True)
    pairs, session_pairs = make_pairs(units, psths, contacts, waves, args, forced_pair=bool(args.pair))
    pairs = cross_session_ranks(pairs, units)
    anchors = get_anchor_rows(pairs, args.pair or args.anchor)
    rank = pairs.loc[pairs.PassPilotScreen].sort_values(
        ["ReviewScore", "CorrectedDistance_um", "UnitA", "UnitB"], ascending=[False, True, True, True])
    review = pd.concat([anchors, rank.loc[~rank.index.isin(anchors.index)].head(args.shortlist_figures)
                        .assign(ReviewLabel="screen")])
    stats = {
        "Rat": args.rat, "Units": len(units), "Sessions": units.SessionName.nunique(),
        "SessionPairs": len(session_pairs), "MaxObservedGapDays": int(session_pairs.GapDays.max()),
        "Pairs": len(pairs), "WaveformScored": int(pairs.Waveform_r.notna().sum()),
        "PSTHScored": int(pairs.PSTH_r.notna().sum()), "BothScored": int(pairs[["Waveform_r", "PSTH_r"]].notna().all(axis=1).sum()),
        "SameDANT": int(pairs.SameDANT.sum()), "DifferentDANT": int((~pairs.SameDANT).sum()),
        "PilotCandidates": len(rank), "BothScoredDifferentDANT": int(
            ((~pairs.SameDANT) & pairs[["Waveform_r", "PSTH_r"]].notna().all(axis=1)).sum()),
        "CorrectionChecks": len(validation),
        "MaxSavedTemplateError_source_units": float(validation.MaxSavedTemplateError_source_units.max()),
        "Settings": {"radius_um": args.radius, "max_gap_days": args.max_gap_days,
                     "waveform_threshold": args.waveform_min_r, "psth_threshold": args.psth_min_r,
                     "sample_rate": args.sample_rate, "waveform_scale": args.waveform_scale,
                     "max_lag_samples": MAX_LAG, "min_shared_contacts": MIN_CONTACTS,
                     "min_shared_energy_fraction": MIN_ENERGY, "min_condition_trials": MIN_TRIALS,
                     "psth_bin_ms": BIN_MS, "psth_sigma_ms": SIGMA_MS, "psth_window_ms": [int(EDGES[0]), int(EDGES[-1])],
                     "kriging_reference_motion_um": 0, "saved_template_reference_motion_um": list(template_refs),
                     "ephys": str(args.ephys), "dant": str(args.dant)},
    }
    for name, subset in (("SameDANT", pairs.loc[pairs.SameDANT]), ("DifferentDANT", pairs.loc[~pairs.SameDANT])):
        paired = subset.dropna(subset=["WaveformCorrectionDelta_r"])
        stats[f"{name}_RawAndCorrectedPairs"] = len(paired)
        stats[f"{name}_MedianChange_r"] = None if paired.empty else float(paired.WaveformCorrectionDelta_r.median())
    (args.out / "run_summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    units.drop(columns=["OffsetBytes"]).to_csv(args.out / "unit_provenance.csv", index=False, float_format="%.7g")
    session_pairs.to_csv(args.out / "session_pairs.csv", index=False)
    pairs.drop(columns=["A", "B"]).to_csv(args.out / "all_nearby_pairs.csv.gz", index=False, float_format="%.7g",
                                        compression={"method": "gzip", "mtime": 0})
    rank.drop(columns=["A", "B"]).to_csv(args.out / "ranked_candidates.csv", index=False, float_format="%.7g")
    anchors.drop(columns=["A", "B"]).to_csv(args.out / "anchor_comparison.csv", index=False, float_format="%.7g")
    if len(anchors) > 1:
        audit_anchor_alternatives(anchors, units, args.ephys).to_csv(args.out / "anchor_same_session_spikes.csv", index=False)
    pd.DataFrame(columns=["UnitA", "UnitB", "DANT_A", "DANT_B", "Decision", "Reviewer", "Evidence", "ReviewDate"]).to_csv(
        args.out / "identity_review_template.csv", index=False)
    if not args.pair:
        plot_overview(pairs, anchors, args.out / "pairwise_similarity", args)
        command = args.command
        if args.anchor:
            command += " --anchor " + shlex.join(args.anchor)
        if args.radius != 500:
            command += f" --radius {args.radius}"
        if args.max_gap_days:
            command += f" --max-gap-days {args.max_gap_days}"
        command += f" --waveform-min-r {args.waveform_min_r} --psth-min-r {args.psth_min_r}"
        (args.out / "pairwise_similarity.md").write_text(
            f"# {args.rat} cross-session pairwise similarity\n\n"
            "Left, Pearson correlation of freshly kriged waveforms versus mean condition-matched PSTH correlation. "
            "Color is corrected probe-plane distance. Crosses indicate existing DANT matches. The dotted lines mark "
            "provisional review cutoffs. Right, raw versus corrected waveform correlations for pairs with both scores. "
            "The Ch285 anchor and available same-channel alternative are highlighted.\n\n"
            "Sources, analysis settings, and interpretation are in [README](README.md). Output is "
            "`pairwise_similarity.pdf` and `pairwise_similarity.png`. Reproduce with:\n\n"
            f"```sh\n{command} --out <new-directory>\n```\n",
            encoding="utf-8",
        )
    (args.out / "pairs").mkdir()
    figures = []
    for p in review.itertuples():
        base = f"pairs/{p.UnitA}__{p.UnitB}"
        plot_pair(p, units, sites, contacts, waves, psths, args, args.out / base)
        figures.append(base + ".pdf")
    review["Figure"] = figures
    review.drop(columns=["A", "B"]).to_csv(args.out / "review_gallery.csv", index=False, float_format="%.7g")
    write_browser(review, args.out / "index.html", stats, overview=not args.pair)
    (args.out / "README.md").write_text(
        f"# {args.rat} duplicate-neuron audit outputs\n\n"
        f"Screened {stats['Pairs']:,} pairs from {stats['Units']:,} units in {stats['Sessions']} sessions. "
        f"{stats['PilotCandidates']:,} different-ID pairs pass the provisional review cutoffs. "
        "See [methods and usage](../README.md) for the inputs, correction, comparison and reproduction command. "
        "[Review page](index.html) links to the previewed pairs. `run_summary.json` records the run settings. "
        "`all_nearby_pairs.csv.gz` preserves all scoreable and unscoreable pairs, with blanks for unavailable scores. "
        "Use `identity_review_template.csv` for manual decisions.\n", encoding="utf-8"
    )
    print(json.dumps(stats, indent=2))
    if len(anchors):
        print(anchors[["UnitA", "UnitB", "DANT_A", "DANT_B", "CorrectedDistance_um", "RawWaveform_r",
                       "Waveform_r", "PSTH_r", "RankForA", "RankForB"]].to_string(index=False))


if __name__ == "__main__":
    main()
