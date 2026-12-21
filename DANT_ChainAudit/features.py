"""Extract a source-specific feature bank. Display SDFs independently of matching."""

from contextlib import nullcontext
from functools import lru_cache
from pathlib import Path
import os
import tempfile
import hashlib
import numpy as np
import pandas as pd
from scipy.ndimage import gaussian_filter1d

from probe import ProbeView
from waveform_windows import METHOD, Windows
from sources import (
    Binaries,
    Raw,
    behavior,
    existing_sdf,
    file_signature,
    path_for,
    raw_file,
    required,
    sdf,
    session_schedule,
)


def acg(t):
    """Positive lags, 1 ms bins, first 200k spikes. Exclude self pairs."""
    t = t[:200_000]
    hist = np.zeros(300)
    for lag in range(1, min(len(t), 5000)):
        d = t[lag:] - t[:-lag]
        d = d[d < 300]
        if not len(d):
            break
        hist += np.bincount(d.astype(int), minlength=len(hist))
    y = gaussian_filter1d(hist, 5)
    return y / max(y.max(), 1e-12)


def number_column(df, name):
    if name not in df:
        return np.full(len(df), np.nan)
    return pd.to_numeric(df[name], errors="coerce").to_numpy(dtype=float)


def choose_config(units="", source="binary", raw="", saved="", reference=""):
    def clean(p):
        return str(Path(p).expanduser().resolve()) if p else ""

    if not units:
        for parent in Path(__file__).resolve().parents:
            if (parent / "data/Ephys/Units.csv").is_file():
                units = str(parent / "data/Ephys/Units.csv")
                break
    if units:
        p = Path(clean(units))
        if p.is_dir():
            p = p / "Units.csv"
        units = str(p)
        if not raw and (p.parent.parent / "r_arrays").is_dir():
            raw = p.parent.parent / "r_arrays"
    required(source in ["binary", "r"], "Choose a recording source")
    return dict(
        units=units, source=source, raw=clean(raw), saved=clean(saved), reference=clean(reference)
    )


class Bank:
    def __init__(self, cfg, title, df, out):
        self.cfg, self.title, self.df, self.out = cfg, title, df, out
        self.folder = Path(cfg["units"]).parent
        self.names = df.UnitName.tolist()
        self.index = {s: i for i, s in enumerate(self.names)}
        self.rows = list(df.itertuples(index=False))
        self.days, self.session_info = session_schedule(self.folder, df)
        self.date = np.array([self.days.index(s) for s in df.SessionName])
        self.tracks = df.ClusterID.to_numpy(str)
        self.shank = number_column(df, "ShankID")
        self.chan = number_column(df, "Channel")
        self.xy = np.column_stack((np.zeros(len(df)), number_column(df, "Depth")))
        self.metric = "Depth only"
        self.ref = None
        self.alias = {}
        self.src = None
        self.beh = None
        self.patches = None
        self.windows = None
        self.method = "Peak channel"
        self.membership = hashlib.sha256(
            df[["RatName", "SessionName", "UnitName", "ClusterID"]].to_csv(index=False).encode()
        ).hexdigest()
        self.folder_id = hashlib.sha256((cfg["units"] + title + self.membership).encode()).hexdigest()[
            :20
        ]
        if cfg["reference"]:
            root = Path(cfg["reference"])
            if not (root / "units.csv").is_file():
                root = path_for(root, self.rows[0].RatName)
            ref = pd.read_csv(root / "units.csv", dtype=str, keep_default_na=False).set_index("UnitName")
            required(ref.index.is_unique, "Repeated reference unit")
            required(set(self.names) <= set(ref.index), "Reference lacks some of these units")
            ref = ref.loc[self.names].reset_index()
            for key in ["SessionName", "ClusterID", "RatName"]:
                required(ref[key].equals(df[key]), f"Reference mismatch in {key}")
            if "ShankID" in df:
                required(
                    np.array_equal(number_column(ref, "ShankID"), self.shank, equal_nan=True),
                    "Reference shanks changed",
                )
            if "Depth" in df:
                required(
                    np.allclose(number_column(ref, "Depth"), number_column(df, "Depth"), equal_nan=True),
                    "Reference depth changed",
                )
            self.ref = root
        else:
            ref = df
        if "DANT_ID" in ref:
            mapping = ref[["ClusterID", "DANT_ID"]].drop_duplicates()
            required(
                mapping.DANT_ID.is_unique and mapping.ClusterID.is_unique, "Ambiguous local track IDs"
            )
            self.alias = dict(mapping.to_numpy())
        if {"XCorrected_um", "YCorrected_um"} <= set(ref):
            self.xy = ref[["XCorrected_um", "YCorrected_um"]].astype(float).to_numpy()
            self.metric = "Corrected XY"
        self.probe = ProbeView(self, ref)
        self.scope = (
            "same shank" if np.isfinite(self.shank).all() else "unknown shank restricted to same channel"
        )

    def extract(self, progress):
        df = self.df
        israw = self.cfg["source"] == "r"
        if israw:
            required(self.cfg["raw"], "Choose a folder containing RTarray files")
            paths = [
                raw_file(self.cfg["raw"], self.rows[idx[0]])
                for idx in df.groupby("SessionName").indices.values()
            ]
            missing = [p.name for p in paths if not p.is_file()]
            required(
                not missing,
                f"Missing {len(missing)} r file(s), including {missing[:2]}. Try the binary source.",
            )
        else:
            self.src = Binaries(self.folder)
            paths = self.src.files
        sig = file_signature(paths + [Path(self.cfg["units"])]) + self.membership
        file = self.out / "cache" / f"{hashlib.sha256(sig.encode()).hexdigest()[:24]}.npz"
        if file.is_file():
            with np.load(file, allow_pickle=False) as z:
                required(np.array_equal(z["names"], self.names), "Stale unit cache")
                self.wave, self.acg, self.n = z["wave"], z["acg"], z["n"]
        else:
            waves = [None] * len(df)
            self.n = np.zeros(len(df), int)
            self.acg = np.zeros((len(df), 300), np.float32)
            for day, idx in df.groupby("SessionName", sort=False).indices.items():
                opened = (
                    Raw(raw_file(self.cfg["raw"], self.rows[idx[0]])) if israw else nullcontext(self.src)
                )
                with opened as src:
                    for i in idx:
                        if i % 50 == 0:
                            progress(f"Reading {day} · {i:,} of {len(df):,} recordings")
                        t, w = src.get(self.rows[i])
                        self.n[i] = len(t)
                        self.acg[i] = acg(t)
                        waves[i] = w
            widths = {len(w) for w in waves if len(w)}
            required(
                len(widths) == 1 and min(widths) > 8, "Use a consistent waveform length over 8 samples"
            )
            self.wave = np.array(
                [w if len(w) else np.full(next(iter(widths)), np.nan) for w in waves], np.float32
            )
            self.wave -= self.wave[:, :8].mean(axis=1, keepdims=True)
            file.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as fp:
                np.savez(fp, names=np.array(self.names), wave=self.wave, acg=self.acg, n=self.n)
            os.replace(fp.name, file)
        if self.ref:
            with np.load(self.ref / "waves.npz", allow_pickle=False) as z:
                ix = pd.Index(z["unit"])
                order = ix.get_indexer(self.names)
                required(ix.is_unique and (order >= 0).all(), "Template ID mismatch")
                all_contacts, all_waves, grid = z["contacts"], z["waves"], z["sites"]
                contacts = all_contacts[order, 0]
                w = all_waves[order, 0]
                required(
                    (contacts >= 0).all()
                    and (contacts < len(grid)).all()
                    and np.isfinite(w).all()
                    and (grid[contacts, 2] == self.shank[:, None]).all(),
                    "Invalid common template coordinates",
                )
                self.patches = (contacts, w, np.ptp(w, axis=2) ** 2)
                self.grid = grid
                self.method = "Shared corrected sites"
                # The corrected frame still supplies the model. The raw frame is optional.
                self.probe.grid = grid[:, :3]
                if all_contacts.shape[1] == 2:
                    self.probe.attach_views(self, order, all_contacts, all_waves)
            if self.cfg.get("windows", True) and (self.ref / "windows_v1").is_dir():
                progress("Checking the full-shank waveform library")
                self.windows = Windows(self.ref, self.names, self.shank)
                self.method = METHOD
        else:
            self.probe.load_view_templates(self)

    @lru_cache(maxsize=48)
    def trace(self, i):
        row = self.rows[i]
        binary = self.src is not None
        opened = nullcontext(self.src) if binary else Raw(raw_file(self.cfg["raw"], row))
        warnings = []
        result = None
        with opened as src:
            t, _ = src.get(row)
            if self.cfg["saved"]:
                path = path_for(self.cfg["saved"], row.UnitName + ".mat")
                if path.is_file():
                    try:
                        result = existing_sdf(path, row.UnitName, spikes=t)
                    except (
                        OSError,
                        ValueError,
                        KeyError,
                        TypeError,
                        NotImplementedError,
                        IndexError,
                    ) as exc:
                        warnings.append(f"Saved SDF unavailable ({exc}). Recomputed if possible.")
                else:
                    warnings.append("No saved SDF for this unit. Using the recording.")
            try:
                sites = src.sites(row) if self.patches is None and self.probe.templates is None else []
            except (OSError, ValueError, KeyError, IndexError) as exc:
                sites = []
                warnings.append(f"Multichannel view unavailable ({exc})")
            if result is None:
                events = {}
                if not binary:
                    try:
                        events, label = src.events()
                    except (KeyError, IndexError, TypeError, ValueError) as exc:
                        warnings.append(f"Unable to match r events ({exc})")
                if not events or not any(len(v) for v in events.values()):
                    if self.beh is None:
                        self.beh = behavior(self.folder, row.RatName)
                    events, label = self.beh.get(row.SessionName, ({}, "No event times"))
                result = sdf(t, events, label)
        frames = self.probe.frames(i)
        if self.windows is not None:
            frames = dict(corrected=self.windows.view([i])[0], raw=self.windows.view([i], raw=True)[0])
        if frames:
            sites = frames["corrected"]
        elif self.patches is not None:
            ids, w, _ = self.patches
            sites = [
                [float(x), float(y), v.round(3).tolist()]
                for (x, y), v in zip(self.grid[ids[i], :2], w[i])
            ]
        return dict(
            id=i,
            name=row.UnitName,
            day=row.SessionName,
            wave=self.wave[i].round(4).tolist() if np.isfinite(self.wave[i]).all() else [],
            acg=self.acg[i].round(5).tolist(),
            count=int(self.n[i]),
            sdf=result,
            sites=sites,
            rawSites=frames["raw"] if frames else None,
            rate=getattr(row, "MeanFiringRate", ""),
            channel=getattr(row, "Channel", ""),
            shank=getattr(row, "ShankID", ""),
            depth=getattr(row, "Depth", ""),
            warnings=warnings,
        )
