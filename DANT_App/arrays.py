"""Read-only RTarray adapters shared in design with DANT_ChainAudit/sources.py."""

from pathlib import Path
import re
import h5py
import numpy as np
import pandas as pd
from scipy.io import loadmat
from scipy.signal.windows import gaussian


def required(test, message):
    if not test:
        raise ValueError(message)


def vector(x):
    return np.asarray(x, float).ravel()


def spike_train(x):
    t = vector(x)
    required(np.isfinite(t).all(), "Nonfinite spike time")
    return np.sort(t) if np.any(t[1:] < t[:-1]) else t


def chars(ds):
    return "".join(map(chr, ds[()].ravel().astype(int))).strip("\0 ")


def scalar_field(x, key, default=None):
    return x.get(key, default) if isinstance(x, dict) else getattr(x, key, default)


class Raw:
    """One RTarray file per session, v7.3 references or ordinary MATLAB structs."""

    def __init__(self, path):
        self.path = path
        self.f = None

    def __enter__(self):
        try:
            if h5py.is_hdf5(self.path):
                self.f = h5py.File(self.path, "r")
                self.r = self.f["r"]
                self.notes = self.r["Units/SpikeNotes"][()].T
                self.table = self.r["Units/SpikeTimes"]
            else:
                self.r = loadmat(self.path, simplify_cells=True, variable_names=["r"])["r"]
                self.notes = np.atleast_2d(self.r["Units"]["SpikeNotes"])
                self.table = np.atleast_1d(self.r["Units"]["SpikeTimes"]).ravel()
            required(self.notes.ndim == 2 and self.notes.shape[1] >= 2, "Expected r.Units.SpikeNotes")
            return self
        except Exception:
            self.__exit__()
            raise

    def __exit__(self, *args):
        if self.f is not None:
            self.f.close()

    def field(self, key, i):
        if self.f is None:
            return np.asarray(scalar_field(self.table[i], key), float)
        d = self.table[key]
        if d.dtype.kind == "O":
            required(d.size == len(self.notes), "SpikeTimes and SpikeNotes disagree")
            d = self.f[d[np.unravel_index(i, d.shape)]]
        else:
            required(len(self.notes) == 1, "Unsupported r.SpikeTimes layout")
        return np.empty(0) if d.attrs.get("MATLAB_empty", 0) else d[()].T.astype(float)


FIELDS = ("Press", "Release", "Reward")
PATTERN = re.compile(r"RTarray_(.+)_(\d{8})\.mat$", re.I)


def discover(folder):
    root = Path(folder).expanduser().resolve()
    required(root.is_dir() and str(folder).strip(), "Choose a folder containing RTarray files.")
    files = {}
    for path in sorted(root.rglob("*.mat")):
        m = PATTERN.fullmatch(path.name)
        if m and path.is_file():
            files.setdefault(m[1], {}).setdefault(m[2], []).append(str(path.resolve()))
    required(files, "No RTarray_<rat>_<YYYYMMDD>.mat files found.")
    return files


def values(container, key):
    d = container.get(key)
    if d is None or (isinstance(d, h5py.Dataset) and d.attrs.get("MATLAB_empty", 0)):
        return np.array([], float)
    return vector(d[()] if isinstance(d, h5py.Dataset) else d)


def metadata(raw, key):
    d = raw.r.get("Meta", {}).get(key)
    if d is None:
        return ""
    if isinstance(d, h5py.Dataset):
        if d.attrs.get("MATLAB_class") == b"char":
            return chars(d)
        return str(d[()].ravel()[0]) if d.size == 1 else ""
    return str(d).strip()


def raw_map(raw):
    q = raw.r.get("ChanMap", raw.r["Units"].get("ChanMap"))
    if q is None:
        p = raw.path.parent / "catgt_Exp_g0" / "chanMap.mat"
        required(p.is_file(), f"Missing ChanMap for {raw.path.name}")
        q = loadmat(p, simplify_cells=True)
    return q


def geometry(raw):
    q = raw_map(raw)
    x, y, k, active = [values(q, key) for key in ("xcoords", "ycoords", "kcoords", "connected")]
    if not k.size:
        k = np.ones_like(x)
    if not active.size:
        active = np.ones_like(x)
    required(0 < len(x) == len(y) == len(k) == len(active), "Check ChanMap vector lengths")
    required(np.isfinite([x, y, k]).all() and np.all(k == k.astype(int)), "Invalid probe coordinates")
    mask = active == 1
    keys = list(zip(x[mask].tolist(), y[mask].tolist(), k[mask].astype(int).tolist()))
    required(len(set(keys)) == len(keys) > 0, f"Missing or duplicate probe sites in {raw.path.name}")
    return keys, mask


def common_sites(maps, low=None, high=None, shank=None):
    shared = set.intersection(*(set(sites) for sites in maps))
    return [
        (x, y, k)
        for x, y, k in maps[0]
        if (x, y, k) in shared
        and (low is None or y >= low)
        and (high is None or y <= high)
        and (shank is None or k == shank)
    ]


def probe_sessions(paths, rat):
    rows, maps = [], []
    for date, path in paths.items():
        with Raw(Path(path)) as raw:
            ident = metadata(raw, "Subject")
            required(
                not ident or ident.casefold() == rat.casefold(), f"Subject mismatch in {raw.path.name}"
            )
            required(raw.notes.shape[1] >= 3, "SpikeNotes must have a quality column.")
            sites, _ = geometry(raw)
            maps.append(sites)
            rows.append(
                dict(
                    date=date,
                    good=int((raw.notes[:, 2] == 1).sum()),
                    sites=len(sites),
                    correct=len(values(raw.r.get("Behavior", {}), "CorrectIndex")),
                )
            )
    return rows, maps


def trials_csv(path, rat, dates):
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    needed = {"RatName", "SessionName", "Performance", "PressTime", "ReleaseTime", "RewardTime"}
    required(needed <= set(df), "Missing behavior columns " + ", ".join(sorted(needed - set(df))))
    df = df[(df.RatName == rat) & df.SessionName.isin(dates)].copy()
    required(
        set(dates) == set(df.SessionName), "Behavior CSV does not cover all selected dates for this rat."
    )
    if "TrialID" in df:
        required(not df.duplicated(["SessionName", "TrialID"]).any(), "Duplicate trial in behavior CSV.")
    return df


def event_arrays(raw, trials=None):
    if trials is not None:
        ok = trials.Performance.str.strip().str.casefold() == "correct"

        def column(name):
            selected = trials[name + "Time"] if name == "Reward" else trials.loc[ok, name + "Time"]
            return pd.to_numeric(
                selected.replace(["", "NaN", "nan", "NA"], np.nan), errors="raise"
            ).to_numpy(float)

        press, release, reward = map(column, FIELDS)
        both = np.isfinite(press) & np.isfinite(release)
        press, release = press[both], release[both]
    else:
        b = raw.r.get("Behavior", {})
        t, marker = values(b, "EventTimings"), values(b, "EventMarkers")
        required(len(t) == len(marker), "Event timings and markers differ in length.")
        lookup = {"LeverPress": 3, "LeverRelease": 5, "ValveOnset": 6}
        if "Labels" in b and "LabelMarkers" in b:
            labels = (
                [chars(raw.f[d]) for d in b["Labels"][()].ravel()]
                if raw.f is not None
                else [str(x) for x in np.atleast_1d(b["Labels"]).ravel()]
            )
            lookup = dict(zip(labels, values(b, "LabelMarkers")))
        press, release, reward = [
            t[marker == lookup.get(label, np.nan)]
            for label in ("LeverPress", "LeverRelease", "ValveOnset")
        ]
        ix = values(b, "CorrectIndex")
        required(
            np.isfinite(ix).all() and np.all(ix == np.floor(ix)) and np.all(ix >= 1),
            "CorrectIndex should contain one-based trial numbers.",
        )
        ix = ix[ix <= min(len(press), len(release))].astype(int) - 1
        press, release = press[ix], release[ix]
    required((press <= release).all(), "A correct release precedes its press. Check event indexing.")
    return [t[np.isfinite(t) & (np.floor(t + 0.5) > 500)] for t in (press, release, reward)]


# Step8 / Spikes.jpsth uses binary occupancy in integer ms. The final bin spans two samples.
# Measured with a central impulse in smoothdata(..., "gaussian", 250) on R2024a.
WINDOW = gaussian(251, 50)[1:]
DENOM = np.convolve(np.ones(1000), WINDOW, mode="same")


def response(times, events):
    spikes = np.unique(np.floor(vector(times) + 0.5).astype(np.int64))
    blocks = []
    for event in events:
        if not len(event):
            blocks.append(np.full(1000, np.nan))
            continue
        centers = np.floor(event + 0.5).astype(np.int64)
        hist = np.zeros(1001)
        for center, a, b in zip(
            centers, spikes.searchsorted(centers - 500), spikes.searchsorted(centers + 501)
        ):
            hist[spikes[a:b] - center + 500] += 1
        hist[-2] += hist[-1]
        rate = hist[:-1] * (1000 / 1.001 / len(centers))
        blocks.append(np.convolve(rate, WINDOW, mode="same") / DENOM)
    return np.concatenate(blocks)


def observations(raw, sites, events, rat, day, session, region, excluded):
    local, active = geometry(raw)
    lookup = {site: i for i, site in enumerate(local)}
    take = [lookup[key] for key in sites]
    peaks = {v: i for i, v in enumerate(take)}
    xyz = np.asarray(sites, float)
    try:
        duration = float(metadata(raw, "fileTimeSecs"))
    except ValueError:
        duration = np.nan
    for j, note in enumerate(raw.notes):
        channel, number = map(int, note[:2])
        name = f"{rat}_{day}_Ch{channel}_Unit{number}"

        def skip(why):
            excluded.append(dict(UnitName=name, SessionName=day, Unit=j + 1, Reason=why))

        if note[2] != 1:
            skip("SpikeNotes quality is not 1")
            continue
        w = raw.field("wave_mean", j)
        if w.ndim == 2 and len(w) == len(active):
            w = w[active]
        required(
            w.ndim == 2 and len(w) == len(local) and w.shape[1] > 1,
            f"Waveform rows do not match connected sites for {name}",
        )
        # Keep missing traces through screening, with a peak defined only by measured sites.
        amplitudes = np.where(np.isfinite(w).all(axis=1), np.ptp(w, axis=1), 0)
        if amplitudes.max() <= 0:
            skip("Invalid waveform")
            continue
        peak = int(amplitudes.argmax())
        if peak not in peaks:
            skip("Peak outside shared selected sites")
            continue
        t = spike_train(raw.field("timings", j))
        if len(t) < 2:
            skip("Fewer than two spikes")
            continue
        peth = response(t, events)
        idx = peaks[peak]
        row = dict(
            RatName=rat,
            Region=region,
            SessionName=day,
            SessionIndex=session,
            Unit=j + 1,
            Channel=channel,
            NumInChannel=number,
            UnitName=name,
            NumSpikes=len(t),
            MeanFiringRate=len(t) / duration if duration > 0 else np.nan,
            PeakSite=idx + 1,
            PeakY_um=sites[idx][1],
            ShankID=sites[idx][2],
        )
        info = dict(
            RatName=rat,
            Session=day,
            SessionIndex=session,
            Unit=j + 1,
            SpikeTimes=t,
            PETH=peth,
            Waveform=w[take],
            Xcoords=xyz[:, 0, None],
            Ycoords=xyz[:, 1, None],
            Kcoords=xyz[:, 2, None],
            Channel=idx + 1,
            ChannelR=channel,
            NumInChannel=number,
            IsSingleUnit=1,
        )
        yield row, info
