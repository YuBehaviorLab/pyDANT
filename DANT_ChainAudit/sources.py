"""Read-only lab data adapters. Times are ms. A UnitName is a key, never a row number."""

import hashlib
import re
from pathlib import Path
import h5py
import numpy as np
import pandas as pd
from scipy.io import loadmat
from scipy.ndimage import gaussian_filter1d

EVENTS = ("Press", "Trigger", "Release", "Reward")
DISPLAY_WINDOW = (-300, 500)  # ms, left-inclusive and right-exclusive
VERSION = "sources-4"


def required(test, message):
    if not test:
        raise ValueError(message)


def vector(x):
    return np.asarray(x, float).ravel()


def path_for(folder, name):
    required(bool(name) and Path(name).name == name and "\\" not in name, "Invalid filename in table")
    return Path(folder) / name


def file_signature(paths):
    h = hashlib.sha256(VERSION.encode())
    for path in paths:
        h.update(str(path.resolve()).encode())
        if path.is_file():
            stat = path.stat()
            h.update(f"{stat.st_size}/{stat.st_mtime_ns}".encode())
        else:
            h.update(b"absent")
    return h.hexdigest()


def catalog(path):
    frame = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    if "UnitName" not in frame and "UnitID" in frame:
        frame = frame.rename(columns={"UnitID": "UnitName"})
    for key in ["RatName", "SessionName", "UnitName", "ClusterID"]:
        required(key in frame and frame[key].str.strip().ne("").all(), f"Units.csv needs nonempty {key}")
    required(frame.UnitName.is_unique, "UnitName must be unique across the input table")
    keys = ["RatName"] + [k for k in ("Region", "ProbeID") if k in frame]
    return [
        (
            " · ".join(str(x) for x in key if x),
            df.sort_values(["SessionName", "UnitName"]).reset_index(drop=True),
        )
        for key, df in frame.groupby(keys, sort=True)
    ]


def session_schedule(folder, units):
    """Read all dates, including vacant ones. Task metadata never affects eligibility."""
    days = set(units.SessionName)
    info = {}

    def add(frame):
        columns = [c for c in ("TaskFamily", "SessionType", "Task", "CueTypes") if c in frame]
        if not columns:
            return
        # Some studies have one row per task, others store a semicolon-separated list.
        for day, rows in frame.drop_duplicates(["SessionName", *columns]).groupby(
            "SessionName", sort=False
        ):
            if not day:
                continue
            item = info.setdefault(day, {})
            for key in columns:
                values = dict.fromkeys(
                    v.strip()
                    for field in rows[key]
                    for v in str(field).split(";")
                    if v.strip().lower() not in ("", "na", "nan", "none")
                )
                if values:
                    item[key] = ";".join(values)

    add(units)
    if (folder / "Sessions.csv").is_file():
        s = pd.read_csv(folder / "Sessions.csv", dtype=str, keep_default_na=False)
        for key in ["RatName", "Region", "ProbeID"]:
            if key in s and key in units:
                s = s[s[key] == units[key].iat[0]]
        if "RatName" in s and "SessionName" in s:
            days.update(s.SessionName[s.SessionName != ""])
            add(s)
    ordered = sorted(days, key=lambda s: [int(i) if i.isdigit() else i for i in re.split(r"(\d+)", s)])
    return ordered, [info.get(day, {}) for day in ordered]


def matlab_keys(f, count):
    # MATLAB string vectors live in the MCOS string heap. Verify the header,
    # lengths and padding. Never infer a missing index by dropping early rows.
    if "keys" in f and f["keys"].dtype.kind in "OS":
        if f["keys"].dtype.kind == "S":
            return [s.decode() for s in f["keys"][()].ravel()]
        return [chars(f[r]) for r in f["keys"][()].ravel()]
    for d in f.get("#refs#", {}).values():
        if not isinstance(d, h5py.Dataset) or d.dtype != np.dtype("<u8") or d.size < count + 4:
            continue
        v = d[()].ravel()
        if list(v[:2]) != [1, 2] or int(v[2]) * int(v[3]) != count:
            continue
        lengths = v[4 : count + 4].astype(np.int64)
        if (lengths <= 0).any() or (lengths > 16384).any():
            continue
        data = v[count + 4 :].tobytes()
        offsets = np.r_[0, np.cumsum(lengths) * 2]
        if not (0 <= len(data) - offsets[-1] < 8):
            continue
        return [data[i:j].decode("utf-16-le") for i, j in zip(offsets, offsets[1:])]
    raise ValueError("Cannot verify MAT index names. Provide a matching UnitName CSV index.")


def read_index(folder, stem, fields):
    csv = folder / (stem + "Index.csv")
    mat = folder / (stem + "Index.mat")
    if csv.is_file():
        idx = pd.read_csv(csv, dtype={"UnitName": str})
        required("UnitName" in idx, f"{csv.name} requires UnitName")
        names = idx.UnitName.tolist()
        columns = [idx[col if col in idx else alt].to_numpy() for col, alt in fields]
    elif mat.is_file():
        with h5py.File(mat, "r") as f:
            columns = [f[alt][()].ravel() for _, alt in fields]
            names = matlab_keys(f, len(columns[0]))
    else:
        raise FileNotFoundError(f"Provide {csv.name} or {mat.name} in {folder}")
    required(
        len(set(names)) == len(names) and all(isinstance(s, str) and s for s in names),
        f"Invalid or repeated name in {stem} index",
    )
    for x in columns:
        required(
            len(x) == len(names)
            and np.isfinite(x).all()
            and (x >= 0).all()
            and (x.astype(np.int64) == x).all(),
            f"Invalid {stem} index",
        )
    return dict(zip(names, zip(*(x.astype(int).tolist() for x in columns))))


def binary(path):
    required(path.stat().st_size % 8 == 0, f"Truncated {path.name}")
    return np.memmap(path, dtype="<f8", mode="r") if path.stat().st_size else np.empty(0)


def block(buf, offset, size):
    required(
        offset >= 0 and offset % 8 == 0 and 0 <= size <= len(buf) - offset // 8,
        "Binary offset is unaligned or out of bounds",
    )
    return np.array(buf[offset // 8 : offset // 8 + size])


def spike_train(x):
    t = vector(x)
    required(np.isfinite(t).all(), "Nonfinite spike time")
    return np.sort(t) if np.any(t[1:] < t[:-1]) else t


class Binaries:
    def __init__(self, folder):
        self.folder = folder
        sfile = next(
            (folder / k for k in ["SpikeTimes.bin", "Spiketimes.bin"] if (folder / k).is_file()),
            folder / "SpikeTimes.bin",
        )
        self.files = [sfile, folder / "Waveforms.bin"] + [
            folder / (k + "Index." + ext) for k in ("SpikeTimes", "Waveforms") for ext in ("csv", "mat")
        ]
        self.spikes = binary(sfile)
        self.wave = binary(folder / "Waveforms.bin")
        self.si = read_index(
            folder, "SpikeTimes", [("OffsetBytes", "offset_bytes"), ("NumSpikes", "len")]
        )
        self.wi = read_index(
            folder, "Waveforms", [("OffsetBytes", "offset_bytes"), ("NumSamples", "len")]
        )
        self.multi = None

    def get(self, row):
        name = row.UnitName
        required(name in self.si and name in self.wi, f"{name} missing from binary index")
        return spike_train(block(self.spikes, *self.si[name])), block(self.wave, *self.wi[name])

    def sites(self, row):
        if not (self.folder / "CorrectedWaveforms.bin").exists():
            return []
        if self.multi is None:
            self.multi = (
                read_index(
                    self.folder,
                    "CorrectedWaveforms",
                    [
                        ("OffsetBytes", "offset_bytes_corrected"),
                        ("NumValues", "len_corrected"),
                        ("LocationOffsetBytes", "offset_bytes_locations"),
                        ("NumLocations", "len_locations"),
                        ("Channels", "n_channels"),
                    ],
                ),
                binary(self.folder / "CorrectedWaveforms.bin"),
                binary(self.folder / "ChannelLocations.bin"),
            )
        idx, waves, locs = self.multi
        if row.UnitName not in idx:
            return []
        o, n, p, m, c = idx[row.UnitName]
        if c == 0 or n == 0:
            return []
        required(m == 2 * c and n % c == 0, "Invalid corrected waveform geometry")
        w = block(waves, o, n).reshape(c, -1, order="F")
        xy = block(locs, p, m).reshape(c, 2, order="F")
        return site_rows(w, xy)


def site_rows(w, xy):
    good = np.isfinite(w).all(1) & np.isfinite(xy).all(1)
    if not good.any():
        return []
    w, xy = w[good], xy[good]
    peak = np.ptp(w, axis=1).argmax()
    use = np.argsort(np.linalg.norm(xy - xy[peak], axis=1))[:14]
    return [[float(xy[i, 0]), float(xy[i, 1]), (w[i] - w[i, :8].mean()).round(3).tolist()] for i in use]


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

    def read(self, row):
        if hasattr(row, "Channel") and hasattr(row, "NumInChannel"):
            ch, unit = int(float(row.Channel)), int(float(row.NumInChannel))
        else:
            tag = re.search(r"_Ch(\d+)_Unit(\d+)$", row.UnitName)
            required(tag is not None, "Need Channel and NumInChannel or a standard UnitName")
            ch, unit = map(int, tag.groups())
        hit = np.flatnonzero((self.notes[:, 0] == ch) & (self.notes[:, 1] == unit))
        required(len(hit) == 1, f"Expected exactly one SpikeNotes row for {row.UnitName}")
        i = int(hit[0])
        if getattr(row, "Unit", ""):
            required(i + 1 == int(float(row.Unit)), f"Unit row mismatch for {row.UnitName}")
        waves = np.atleast_2d(self.field("wave_mean", i))
        required(waves.shape[1] >= 8, f"Unsupported wave_mean for {row.UnitName}")
        return spike_train(self.field("timings", i)), waves

    def get(self, row):
        t, w = self.read(row)
        a = np.where(np.isfinite(w).all(1), np.ptp(w, axis=1), -1)
        return t, w[a.argmax()]

    def sites(self, row):
        _, w = self.read(row)
        cm = self.r.get("ChanMap", self.r["Units"].get("ChanMap"))
        if cm is None:
            return []

        def col(k):
            return vector(cm[k][()] if self.f is not None else cm[k])

        xy = np.c_[col("xcoords"), col("ycoords")]
        sh = col("kcoords") if "kcoords" in cm else np.ones(len(xy))
        if len(xy) != len(w) and "connected" in cm:
            live = col("connected").astype(bool)
            xy, sh = xy[live], sh[live]
        required(len(xy) == len(w), "r.ChanMap and wave_mean dimensions differ")
        same = sh == sh[np.nanargmax(np.ptp(w, axis=1))]
        return site_rows(w[same], xy[same])

    def events(self):
        b = self.r.get("Behavior")
        if b is None or not all(
            k in b for k in ("Labels", "LabelMarkers", "EventTimings", "EventMarkers")
        ):
            return {}, "No r event stream"

        def read(k):
            d = b[k]
            if self.f is not None:
                if d.attrs.get("MATLAB_empty", 0):
                    return np.empty(0)
                d = d[()]
            return vector(d)

        labels = (
            [chars(self.f[v]) for v in b["Labels"][()].ravel()]
            if self.f is not None
            else list(np.atleast_1d(b["Labels"]))
        )
        codes = dict(zip([str(x).strip().lower() for x in labels], read("LabelMarkers"), strict=True))
        times, markers = read("EventTimings"), read("EventMarkers")

        def select(*keys):
            return np.sort(times[np.isin(markers, [codes[k] for k in keys if k in codes])])

        press = select("leverpress", "press")
        raw = {
            "Press": press,
            "Trigger": select("trigger"),
            "Release": select("leverrelease", "release"),
            "Reward": select("valveonset") if "valveonset" in codes else select("reward"),
        }
        if not len(press) or "CorrectIndex" not in b:
            return raw, "r · all recorded events"
        ii = read("CorrectIndex").astype(int) - 1
        required(((ii >= 0) & (ii < len(press))).all(), "Invalid r CorrectIndex")
        lo = press[ii]
        hi = np.r_[press[1:], np.inf][ii]

        def first(arr, limit):
            t = np.r_[arr, np.inf][np.searchsorted(arr, lo)]
            return np.where(t < limit, t, np.nan)

        rel = first(raw["Release"], hi)
        trig = first(raw["Trigger"], np.where(np.isfinite(rel), rel, hi))
        paired = {"Press": lo, "Release": rel, "Trigger": trig, "Reward": first(raw["Reward"], hi)}
        return paired, "r · correct presses and their markers"


def raw_file(folder, row):
    return path_for(folder, f"RTarray_{row.RatName}_{row.SessionName}.mat")


def behavior(folder, rat):
    path = folder / "Behavior.csv"
    if not path.is_file():
        return {}
    table = pd.read_csv(
        path,
        dtype=str,
        usecols=lambda c: c in ("RatName", "SessionName", "Performance")
        or c in [k + "Time" for k in EVENTS],
    )
    if "RatName" not in table or "SessionName" not in table:
        return {}
    table = table[table.RatName == rat]
    scope = "all events"
    if "Performance" in table:
        table = table[table.Performance == "Correct"]
        scope = "correct trials"
    return {
        day: (
            {
                k: pd.to_numeric(g[k + "Time"], errors="coerce").to_numpy(float)
                for k in EVENTS
                if k + "Time" in g
            },
            "Behavior.csv · " + scope,
        )
        for day, g in table.groupby("SessionName")
    }


def spike_raster(spikes, times):
    """One row per contributing event. Keep silent trials and unbinned spike times in ms."""
    start, stop = DISPLAY_WINDOW
    times = vector(times)
    times = np.sort(times[np.isfinite(times)])
    left = np.searchsorted(spikes, times + start)
    right = np.searchsorted(spikes, times + stop)
    return [(spikes[a:b] - t).tolist() for a, b, t in zip(left, right, times)]


def sdf(spikes, event_map, label):
    curves = {}
    edges = np.arange(DISPLAY_WINDOW[0], DISPLAY_WINDOW[1] + 1, 10)
    for k, times in event_map.items():
        t = vector(times)
        t = t[np.isfinite(t)]
        if not len(t):
            continue
        counts = np.zeros(len(edges) - 1)
        for i in range(0, len(t), 256):
            counts += np.diff(np.searchsorted(spikes, t[i : i + 256, None] + edges), axis=1).sum(axis=0)
        curves[k] = dict(
            t=(edges[:-1] + 5).tolist(),
            v=gaussian_filter1d(counts * 100 / len(t), 2.5).round(4).tolist(),
            n=len(t),
            raster=spike_raster(spikes, t),
        )
    return dict(label=label + " · 10 ms bins, σ 25 ms", curves=curves, window=DISPLAY_WINDOW)


def existing_sdf(path, name, spikes=None):
    """Read the lab's per-trial SDF, on the time axis and bandwidth stored in the file."""
    s = loadmat(path, simplify_cells=True, variable_names=["s"])["s"]
    required(str(s["unit_id"]) == name, "SDF UnitID differs from Units.csv")
    trials = [
        t for t in np.atleast_1d(s["sdfs_trials"]).ravel() if scalar_field(t, "outcome") == "Correct"
    ]
    curves = {}
    # A stored poke is kept distinct from a valve marker.
    for event in (*EVENTS, "Poke"):
        values, times = [], []
        for t in trials:
            item = scalar_field(t, event.lower())
            if not isinstance(item, dict):
                continue
            onset = vector(item.get("event_time", []))
            if onset.size != 1 or not np.isfinite(onset[0]):
                continue
            grid, y = vector(item.get("t_sdf", [])), vector(item.get("data_sdf", []))
            if (
                not len(grid)
                or len(y) != len(grid)
                or not np.isfinite(grid).all()
                or not np.isfinite(y).all()
            ):
                continue
            if not values:
                axis = grid
                required(np.all(np.diff(axis) > 0), "SDF axis must increase")
            required(np.array_equal(axis, grid), "Inconsistent saved SDF grid")
            values.append(y)
            times.append(onset[0])
        if values:
            curves[event] = dict(
                t=axis.tolist(), v=np.mean(values, axis=0).round(4).tolist(), n=len(values)
            )
            if spikes is not None:
                curves[event]["raster"] = spike_raster(spikes, times)
    required(bool(curves), "No saved correct-trial SDF curves")
    sd = s.get("meta", {}).get("sdf_sigma_kernel")
    return dict(
        label="Saved SDF · correct trials" + (f" · σ {sd} ms" if sd is not None else ""),
        curves=curves,
        window=DISPLAY_WINDOW,
    )
