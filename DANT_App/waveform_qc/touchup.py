"""Audit and optionally reconstruct isolated suppressed traces in a DANT input."""

import csv
import hashlib
import json
from pathlib import Path
import shutil

import h5py
import numpy as np

from .kriging import PARAMETERS, RULE, local_support, estimate

VERSION = "0.2.0"
FIELDS = (
    "row_1based animal date session_index unit_id sorter_unit peak_channel shank "
    "site_1based channel x_um y_um below_site above_site below_channel above_channel "
    "original_ptp predicted_ptp below_ptp above_ptp observed_fraction neighbor_r "
    "suppression_score session_units twin_site twin_channel twin_error evidence "
    "n_donors donor_sites donor_channels kriging_weights action reason png"
).split()


def sha(path):
    with Path(path).open("rb") as f:
        h = hashlib.sha256()
        for data in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(data)
        return h.hexdigest()


def write_table(path, fields, rows):
    with path.open("x", newline="", encoding="utf-8") as stream:
        w = csv.DictWriter(stream, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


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


def field(h, refs, key, i, default=""):
    if key not in refs:
        return default
    ds = h[refs[key][i]]
    x = ds[()].ravel()
    if ds.attrs.get("MATLAB_class") == b"char":
        return "".join(map(chr, x))
    if len(x) == 1:
        return str(int(x[0])) if float(x[0]).is_integer() else str(x[0])
    return default


def scan(path, site_path, shank, selected_sessions, inspector=None):
    detector = inspector or inspect
    rows, arrays = [], {}
    pitch_map = {}
    if site_path:
        with site_path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if "pitch_um" in row:
                    pitch_map.setdefault(int(row["session_index"]), {})[int(row["site_1based"]) - 1] = (
                        float(row["pitch_um"])
                    )
    with h5py.File(path, "r") as h:
        s = h["spikeInfo"]
        names = "Waveform Xcoords Ycoords Kcoords SessionIndex Session RatName ChannelR Channel Unit NumInChannel".split()
        refs = {k: s[k][()].ravel() for k in names if k in s}
        for k in names[:5]:
            require(
                k in refs and h5py.check_dtype(ref=refs[k].dtype),
                f"Expected v7.3 spikeInfo.{k} references",
            )
        count = len(refs["Waveform"])
        require(
            count > 0 and all(len(x) == count for x in refs.values()),
            "Empty or inconsistent spikeInfo",
        )

        def geo(i):
            return np.column_stack([h[refs[k][i]][()].ravel() for k in names[1:4]])

        xyz = geo(0)
        require(
            np.isfinite(xyz).all() and len(np.unique(xyz, axis=0)) == len(xyz),
            "Invalid geometry",
        )
        sites = mapping(site_path, len(xyz), xyz)
        groups = {}
        rats = set()
        seen = set()
        for k, ref in enumerate(refs["Waveform"]):
            require(h[ref].file.id == h.id, "External waveform link")
            if "RatName" in refs:
                rats.add(field(h, refs, "RatName", k))
            addr = h5py.h5o.get_info(h[ref].id).addr
            require(
                addr not in seen,
                "Aliased Waveform references. Re-export independent arrays.",
            )
            seen.add(addr)
            session = int(field(h, refs, "SessionIndex", k))
            groups.setdefault(session, []).append(k)
        require(len(rats) <= 1, "Use one animal per input")
        sessions = sorted(set(selected_sessions) if selected_sessions else groups)
        require(set(sessions) <= groups.keys(), "Session index absent from input")
        nchecked = 0
        for session in sessions:
            ix = groups[session]
            if site_path is not None:
                require(session in sites, f"No active map for session {session}")
                ids = sites[session]
            else:
                ids = {k: "" for k in range(len(xyz))}
            data = []
            for k in ix:
                ds = h[refs["Waveform"][k]]
                require(
                    ds.ndim == 2
                    and ds.shape[1] == len(xyz)
                    and ds.dtype.kind == "f"
                    and not ds.is_virtual
                    and not ds.external,
                    f"Expected local float sample by channel matrix at row {k+1}",
                )
                require(np.array_equal(xyz, geo(k)), f"Geometry changed at row {k+1}")
                data.append(ds[()].T)
            W = np.stack(data)
            days = {(field(h, refs, "RatName", k), field(h, refs, "Session", k)) for k in ix}
            require(len(days) == 1, "Process one animal and one session per session index")
            animal, date = days.pop()
            strength = np.ptp(W, axis=2)
            major = np.where(np.isfinite(strength), strength, 0).argmax(axis=1)
            for sh in sorted(set(xyz[:, 2])):
                if shank is not None and sh != shank:
                    continue
                active = [k for k in ids if xyz[k, 2] == sh]
                if len(active) < 3:
                    continue
                # Use the original template peak to assign each unit to a shank.
                which = np.flatnonzero(xyz[major, 2] == sh)
                if not len(which):
                    continue
                nchecked += len(which)
                for j, i, lo, hi, pred, info in detector(W[which], xyz, active, pitch_map.get(session)):
                    k = ix[which[j]]
                    peak = field(h, refs, "ChannelR", k, ids.get(int(major[which[j]]), ""))
                    num = field(h, refs, "NumInChannel", k)
                    unit = field(h, refs, "Unit", k)
                    uid = (
                        f"{animal}_{date}_Ch{peak}_Unit{num}"
                        if animal and date and peak and num
                        else f"row_{k+1}"
                    )
                    ok = info["reason"] == "supported"
                    row = dict(
                        row_1based=k + 1,
                        animal=animal,
                        date=date,
                        session_index=session,
                        unit_id=uid,
                        sorter_unit=unit,
                        peak_channel=peak,
                        shank=int(sh),
                        site_1based=i + 1,
                        channel=ids[i],
                        x_um=xyz[i, 0],
                        y_um=xyz[i, 1],
                        below_site=lo + 1,
                        above_site=hi + 1,
                        below_channel=ids[lo],
                        above_channel=ids[hi],
                        twin_channel=ids.get((info["twin_site"] or 0) - 1, ""),
                        donor_channels=json.dumps([ids[m - 1] for m in json.loads(info["donor_sites"])]),
                        **info,
                        action="proposed" if ok else "review",
                        png="",
                    )
                    rows.append(row)
                    if ok:
                        arrays[k, i] = np.stack([W[which[j], i], pred, W[which[j], lo], W[which[j], hi]])
    for row in rows:
        if row["action"] == "proposed":
            require(
                all(
                    (row["row_1based"] - 1, s - 1) not in arrays for s in json.loads(row["donor_sites"])
                ),
                "Repair used as donor",
            )
    require(nchecked > 0, "No units in scope")
    return rows, arrays, count, nchecked, sessions


def apply(source, dest, arrays):
    """Copy safely, replace only proposed vectors and re-read every Waveform."""
    shutil.copyfile(source, dest)
    repairs = {}
    for (k, i), v in arrays.items():
        repairs.setdefault(k, {})[i] = v
    with h5py.File(dest, "r+") as f:
        refs = f["spikeInfo/Waveform"][()].ravel()
        for k, items in repairs.items():
            ds = f[refs[k]]
            require(
                ds.file.id == f.id and not ds.external and not ds.is_virtual,
                "External waveform target",
            )
            for i, v in items.items():
                require(np.array_equal(ds[:, i], v[0], equal_nan=True), "Input changed")
                ds[:, i] = v[1]
    with h5py.File(source, "r") as a, h5py.File(dest, "r") as b:
        for k, (r, t) in enumerate(
            zip(
                a["spikeInfo/Waveform"][()].ravel(),
                b["spikeInfo/Waveform"][()].ravel(),
                strict=True,
            )
        ):
            expected = a[r][()]
            for i, v in repairs.get(k, {}).items():
                expected[:, i] = v[1]

            require(
                np.array_equal(expected, b[t][()], equal_nan=True), f"Verification failed at row {k+1}"
            )
