"""Pre-tracking waveform quality control using the DANT_touchup 0.2.0 rule.

The DANT_App MAT workflow can use this same detector before it exports
the array inputs. No app, graphical interface or pandas dependency here.
"""

import csv
import json
from pathlib import Path
import numpy as np

# Match Spikes.krigWaveform(..., 0, 'TargetSites', xy) at the selected sites.
PARAMETERS = dict(sigma_x_um=20.0, sigma_y_um=30.0, ridge=0.01)
RULE = dict(
    min_units=8,
    max_twin_error=0.01,
    min_separation_pitches=3,
    neighbor_r=0.90,
    min_balance=0.35,
    min_relative_amplitude=0.20,
    max_fraction=0.20,
    review_fraction=0.40,
    max_x_um=45.0,
    max_y_pitches=3,
    min_donors=3,
)


def krig_waveform(waves, sites, target, sigma_x_um=20.0, sigma_y_um=30.0, ridge=0.01):
    """Return the prediction and spatial weights. Inputs are measured donors only.

    The same weights apply at all time samples. No motion shift, intercept,
    baseline subtraction, or post-hoc gain adjustment is applied.
    """
    xy = np.asarray(sites, float)
    q = np.asarray(target, float).reshape(1, 2)
    w = np.asarray(waves, float)
    if (
        w.ndim != 2
        or xy.shape != (len(w), 2)
        or not len(w)
        or not np.isfinite(w).all()
        or not np.isfinite(xy).all()
        or not np.isfinite(q).all()
        or (xy == q).all(axis=1).any()
        or min(sigma_x_um, sigma_y_um) <= 0
        or ridge < 0
    ):
        raise ValueError("Supply finite donor traces and distinct target coordinates")

    def kernel(a, b):
        dx, dy = np.abs(a[:, None, :] - b[None, :, :]).transpose(2, 0, 1)
        return np.exp(-dx / sigma_x_um - dy / sigma_y_um)

    system = kernel(xy, xy) + ridge * np.eye(len(xy))
    weights = np.linalg.solve(system, kernel(q, xy)[0])
    return weights @ w, weights


def local_support(xyz, target, pitch, reliable):
    """Limit donors to acquired, unflagged sites of this shank. Remove the target."""
    x, y, shank = xyz[target]
    selected = (xyz[:, 2] == shank) & (np.abs(xyz[:, 0] - x) <= RULE["max_x_um"])
    selected &= np.abs(xyz[:, 1] - y) <= RULE["max_y_pitches"] * pitch
    selected[target] = False
    return np.array([k for k in np.flatnonzero(selected) if k in reliable], int)


def estimate(w, xyz, triple, nearby, magnitude, peak):
    """Interpolate *inside* measured signal. The target trace is never consulted.

    triple comes from geometry() and names the contacts one native pitch below
    and above the target, in its own column. No fallback for an absent flank.
    """
    lo, i, hi = triple
    if not np.isfinite(peak) or peak <= 0 or lo not in nearby or hi not in nearby:
        return None
    if (
        not np.all(xyz[[lo, hi], 0] == xyz[i, 0])
        or not np.all(xyz[[lo, hi], 2] == xyz[i, 2])
        or not xyz[lo, 1] < xyz[i, 1] < xyz[hi, 1]
    ):
        return None
    a, b = magnitude[[lo, hi]]
    floor = peak * RULE["min_relative_amplitude"]
    if not np.isfinite([a, b]).all() or min(a, b) < max(floor, RULE["min_balance"] * max(a, b)):
        return None
    ids = nearby[
        np.isfinite(magnitude[nearby])
        & (magnitude[nearby] >= floor)
        & (xyz[nearby, 2] == xyz[i, 2])
        & (nearby != i)
    ]
    if len(ids) < RULE["min_donors"]:
        return None
    ids = np.sort(ids)
    centered = w[ids].astype(float)
    centered -= centered.mean(axis=1, keepdims=True)
    centered /= np.linalg.norm(centered, axis=1, keepdims=True)
    left, right = np.searchsorted(ids, [lo, hi])
    corr = centered @ centered[[left, right]].T
    flank_r = float(np.clip(corr[left, 1], -1, 1))
    if flank_r < RULE["neighbor_r"]:
        return None
    # Additional donors must resemble at least one of the two strong flanks.
    donors = ids[corr.max(axis=1) >= RULE["neighbor_r"]]
    if len(donors) < RULE["min_donors"]:
        return None
    pred, weights = krig_waveform(w[donors], xyz[donors, :2], xyz[i, :2], **PARAMETERS)
    if not np.isfinite(pred).all() or np.ptp(pred) <= 0:
        return None
    return pred, donors, weights, flank_r


def require(ok, message):
    if not ok:
        raise ValueError(message)


def mapping(path, n, xyz):
    """Session acquisition channel to one-based DANT geometry site."""
    out = {}
    if path is None:
        return out
    with path.open(encoding="utf-8-sig", newline="") as f:
        for a in csv.DictReader(f):
            j, k, ch = (int(a[x]) for x in ("session_index", "site_1based", "channel"))
            table = out.setdefault(j, {})
            require(
                1 <= k <= n and k - 1 not in table and ch not in table.values(),
                f"Invalid or duplicate channel at session {j}, site {k}",
            )
            for key, actual in zip(("x_um", "y_um", "shank"), xyz[k - 1]):
                if a.get(key):
                    require(
                        float(a[key]) == actual,
                        f"Site coordinate mismatch on session {j}, site {k}",
                    )
            table[k - 1] = ch
    return out


def geometry(xyz):
    """Nearest flanking contacts at the native pitch. Never bridge a gap."""
    triples, pitches = [], np.zeros(len(xyz))
    for sh in np.unique(xyz[:, 2]):
        for x in np.unique(xyz[xyz[:, 2] == sh, 0]):
            ix = np.flatnonzero((xyz[:, 2] == sh) & (xyz[:, 0] == x))
            ix = ix[np.argsort(xyz[ix, 1])]
            if len(ix) < 3:
                continue
            step = np.diff(xyz[ix, 1])
            require(step.min() > 0, "Duplicate site coordinates")
            pitch = np.min(step)
            pitches[ix] = pitch
            for a, b, c in zip(ix, ix[1:], ix[2:]):
                if np.allclose(np.diff(xyz[[a, b, c], 1]), pitch):
                    triples.append((int(a), int(b), int(c)))
    return triples, pitches


def twins(w, xyz, pitches):
    """Find near-identical centered traces on nonadjacent sites across a whole session."""
    m, n, _ = w.shape
    other = np.full(n, -1)
    error = np.full(n, np.inf)
    if m < RULE["min_units"]:
        return other, error
    x = w.transpose(1, 0, 2).astype(float)
    ok = np.isfinite(x).all(axis=(1, 2))
    x[~ok] = 0
    x -= x.mean(axis=2, keepdims=True)
    x = x.reshape(n, -1)
    gram = x @ x.T
    v = np.diag(gram)
    d2 = np.maximum(0, v[:, None] + v[None, :] - 2 * gram) / np.maximum(
        (v[:, None] + v[None, :]) / 2, 1.0e-30
    )
    far = np.abs(xyz[:, 1, None] - xyz[None, :, 1]) >= RULE["min_separation_pitches"] * np.maximum(
        pitches[:, None], pitches[None, :]
    )
    good = far & (xyz[:, 2, None] == xyz[None, :, 2]) & (v[:, None] > 0) & (v[None, :] > 0)
    np.fill_diagonal(good, False)
    d2[~good] = np.inf
    idx = np.argmin(d2, axis=1)
    error = np.sqrt(d2[np.arange(n), idx])
    match = error <= RULE["max_twin_error"]
    other[match] = idx[match]
    return other, error


def inspect(w, xyz, active, native=None):
    """Yield candidates only. Every prediction uses the original recordings."""
    require(w.ndim == 3 and w.shape[1] == len(xyz), "Expected unit by site by sample")
    triples, pitches = geometry(xyz)
    active = np.array(sorted(active), dtype=int)
    twin = np.full(len(xyz), -1)
    errs = np.full(len(xyz), np.inf)
    links, errs[active] = twins(w[:, active], xyz[active], pitches[active])
    good = links >= 0
    twin[active[good]] = active[links[good]]
    mag = np.ptp(w, axis=2)
    peak = np.max(np.where(np.isfinite(mag[:, active]), mag[:, active], 0), axis=1)
    valid = set(active)
    reliable = set(active[twin[active] < 0])
    for lo, i, hi in triples:
        if native is not None and not np.isclose(pitches[i], native[i]):
            # Shared masks can remove alternate rows. Never step over a missing native flank.
            continue
        if not {lo, i, hi} <= valid:
            continue
        p, q = mag[:, lo], mag[:, hi]
        low, high = np.minimum(p, q), np.maximum(p, q)
        if twin[lo] >= 0 or twin[hi] >= 0:
            continue
        nearby = local_support(xyz, i, pitches[i], reliable)
        eligible = (
            (peak > 0)
            & (low >= peak * RULE["min_relative_amplitude"])
            & (low >= high * RULE["min_balance"])
            & np.isfinite(high)
        )
        for j in np.flatnonzero(eligible):
            fit = estimate(w[j], xyz, (lo, i, hi), nearby, mag[j], peak[j])
            if fit is None:
                continue
            pred, donors, weights, r = fit
            amp = float(np.ptp(pred))
            original = float(mag[j, i])
            absent = bool(np.isnan(w[j, i]).all())
            ratio = 0.0 if absent else original / amp
            if not np.isfinite(ratio) or ratio > RULE["review_fraction"]:
                continue
            evidence = (
                "all_nan"
                if absent
                else ("flat" if original == 0 else "session_twin" if twin[i] >= 0 else "local_only")
            )
            if ratio > RULE["max_fraction"]:
                reason = "weak_attenuation"
            elif evidence == "local_only":
                reason = "no_independent_site_evidence"
            else:
                reason = "supported"
            yield int(j), i, lo, hi, pred, dict(
                n_donors=len(donors),
                donor_sites=json.dumps((donors + 1).tolist()),
                kriging_weights=json.dumps(weights.tolist()),
                original_ptp="" if absent else original,
                predicted_ptp=amp,
                below_ptp=float(p[j]),
                above_ptp=float(q[j]),
                observed_fraction=ratio,
                neighbor_r=r,
                suppression_score=max(0.0, r) * (1.0 - ratio),
                session_units=len(w),
                twin_site=int(twin[i]) + 1 if twin[i] >= 0 else "",
                twin_error=float(errs[i]) if twin[i] >= 0 else "",
                evidence=evidence,
                reason=reason,
            )


def badChannelMode(settings):
    """Resolve the pre-tracking rule independently of spatial motion correction."""
    mode = settings["waveformCorrection"].get("bad_channel_mode", "repair")
    require(
        mode in ("repair", "check", "off"),
        "waveformCorrection.bad_channel_mode must be repair, check or off",
    )
    return mode


def _site_maps(path, xyz):
    if not path.exists():
        return None, {}
    channels = mapping(path, len(xyz), xyz)
    native = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("pitch_um"):
                s = int(row["session_index"])
                native.setdefault(s, np.zeros(len(xyz)))[int(row["site_1based"]) - 1] = float(
                    row["pitch_um"]
                )
    return channels, native


def _table(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=columns.split())
        writer.writeheader()
        writer.writerows(rows)


def screenWaveforms(settings, waves, xy, shanks, sessions):
    """Screen a private in-memory working array before localization.

    Read-only inputs on disk are never rewritten. Row and site numbers in CSV
    output use MATLAB conventions. Sparse NPZ indices are zero-based.
    """
    mode = badChannelMode(settings)
    if mode == "off":
        require(np.isfinite(waves).all(), "Nonfinite waveforms with bad-channel screening off")
        return
    xyz = np.column_stack((xy, shanks)).astype(float)
    require(
        waves.ndim == 3
        and waves.shape[:2] == (len(sessions), len(xyz))
        and xyz.shape[1] == 3
        and np.isfinite(xyz).all()
        and len(np.unique(xyz, axis=0)) == len(xyz),
        "Invalid waveform geometry",
    )
    require(
        waves.dtype.kind == "f" and waves.flags.writeable,
        "Screen a writable floating-point copy of the waveform data",
    )
    folder = Path(settings["output_folder"]) / "WaveformQC"
    folder.mkdir(exist_ok=True, parents=True)
    site_file = Path(settings["path_to_data"]) / "SiteChannels.csv"
    maps, pitches = _site_maps(site_file, xyz)
    sessions = np.asarray(sessions).reshape(-1)
    rows, edits, estimates = [], [], []
    for session in np.unique(sessions):
        s = int(session)
        require(maps is None or s in maps, f"Missing acquisition map for session {s}")
        channels = maps[s] if maps is not None else dict.fromkeys(range(len(xyz)), "")
        ix = np.flatnonzero(sessions == s)
        w = waves[ix]
        mag = np.ptp(w, axis=2)
        peaks = np.where(np.isfinite(mag), mag, 0).argmax(axis=1)
        for sh in np.unique(xyz[:, 2]):
            active = [k for k in channels if xyz[k, 2] == sh]
            group = np.flatnonzero(xyz[peaks, 2] == sh)
            if len(active) < 3 or not len(group):
                continue
            for j, target, lo, hi, pred, info in inspect(w[group], xyz, active, pitches.get(s)):
                unit = int(ix[group[j]])
                supported = info["reason"] == "supported"
                action = ("filled" if mode == "repair" else "proposed") if supported else "review"
                rows.append(
                    dict(
                        row_1based=unit + 1,
                        session_index=s,
                        shank=int(sh),
                        site_1based=target + 1,
                        channel=channels[target],
                        x_um=xyz[target, 0],
                        y_um=xyz[target, 1],
                        below_site=lo + 1,
                        above_site=hi + 1,
                        action=action,
                        **info,
                    )
                )
                if action == "filled":
                    edits.append((unit, target))
                    estimates.append(pred)
    # No cascading fills. Validate the donor sets before applying any edits.
    applied = [row for row in rows if row["action"] == "filled"]
    targets = set(edits)
    for row in applied:
        require(
            all(
                (row["row_1based"] - 1, i - 1) not in targets
                for i in json.loads(row["donor_sites"])
            ),
            "A proposed repair would use another repair as a donor",
        )
    units, sites = np.asarray(edits, dtype=np.int64).reshape(-1, 2).T
    original = waves[units, sites]
    filled = np.asarray(estimates, dtype=waves.dtype).reshape(-1, waves.shape[2])
    waves[units, sites] = filled
    np.savez_compressed(
        folder / "repairs.npz", units=units, sites=sites, original=original, filled=filled
    )
    fields = (
        "row_1based session_index shank site_1based channel x_um y_um below_site above_site "
        "original_ptp predicted_ptp below_ptp above_ptp observed_fraction neighbor_r "
        "suppression_score session_units twin_site twin_error evidence n_donors donor_sites "
        "kriging_weights action reason"
    )
    _table(folder / "candidates.csv", fields, rows)
    _table(folder / "repairs.csv", fields, applied)
    bad = np.argwhere(~np.isfinite(waves).all(axis=2))
    _table(
        folder / "unresolved.csv",
        "row_1based session_index site_1based",
        (dict(row_1based=i + 1, session_index=sessions[i], site_1based=k + 1) for i, k in bad),
    )
    eligible = sum(r["reason"] == "supported" for r in rows)
    report = dict(
        mode=mode,
        screened=len(waves),
        eligible=eligible,
        repaired=len(applied),
        units=len(set(units)),
        review=len(rows) - eligible,
        unresolved=len(bad),
        site_map=site_file.name if maps is not None else None,
        rule=RULE,
        interpolation=dict(method="Laplacian kriging", **PARAMETERS),
    )
    (folder / "run.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(
        f"Pre-tracking waveform QC ({mode}): {eligible} eligible, {len(applied)} filled, "
        f"{len(rows)-eligible} review-only, {len(bad)} unresolved"
    )
    require(
        len(bad) == 0, "Nonfinite traces remain. Inspect WaveformQC/unresolved.csv before tracking."
    )


def loadTrackingWaveforms(settings, indices=None):
    """Replay only this run's sparse edits before motion or a shank split."""
    source = np.load(Path(settings["path_to_data"]) / "waveform_all.npy", mmap_mode="r")
    # Advanced indexing copies just this shank. Never write through the source.
    waves = np.array(source) if indices is None else source[np.asarray(indices)]
    if waves.dtype.kind in "iu":
        waves = waves.astype(float)
    file = Path(settings["output_folder"]) / "WaveformQC" / "repairs.npz"
    if badChannelMode(settings) != "repair":
        return waves
    if not file.exists() and "bad_channel_mode" not in settings["waveformCorrection"]:
        return waves  # legacy low-level motionEstimation without preprocess
    with np.load(file, allow_pickle=False) as data:
        units, sites = data["units"], data["sites"]
        if indices is not None:
            lookup = np.full(len(source), -1, dtype=int)
            lookup[indices] = np.arange(len(indices))
            units = lookup[units]
        valid = units >= 0
        pick = (units[valid], sites[valid])
        require(
            np.array_equal(waves[pick], data["original"][valid], equal_nan=True),
            "Input waveforms no longer match the pre-tracking QC report",
        )
        waves[pick] = data["filled"][valid]
    return waves
