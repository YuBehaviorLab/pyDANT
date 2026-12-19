"""Read-only probe coordinates and display templates. Never used by the classifier."""

import json
from pathlib import Path
from zipfile import BadZipFile

import numpy as np
import pandas as pd

from sources import path_for, required

XY = ["XRaw_um", "YRaw_um", "XCorrected_um", "YCorrected_um"]
BAD_DATA = (OSError, KeyError, TypeError, ValueError, IndexError, EOFError, BadZipFile)


def project_cache(units):
    return Path(units).parent.parent.parent / "docs/8_dant_qc/DANT_Audit/browser/cache"


def align_table(path, df, *, prepared=False):
    """Join by UnitName. Never assume that CSV and template row orders match."""
    table = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    table = table.set_index("UnitName")
    required(table.index.is_unique, "Repeated position unit")
    present = df.UnitName.isin(table.index)
    if prepared:
        required(present.all(), "Incomplete DANT catalog")
        required(
            {"RatName", "SessionName", "ClusterID", "ShankID", "Depth"} <= set(table),
            "Incomplete DANT identity fields",
        )
    table = table.reindex(df.UnitName).reset_index()
    for key in ("RatName", "Region", "ProbeID", "SessionName", "ClusterID"):
        if key in df and key in table:
            required(table.loc[present, key].equals(df.loc[present, key]), f"{key} mismatch")
    for key in ("Channel", "NumInChannel", "Unit", "ShankID", "Depth"):
        if key in df and key in table:
            a, b = (pd.to_numeric(f.loc[present, key], errors="coerce") for f in (table, df))
            required(np.allclose(a, b, atol=0.002, rtol=0, equal_nan=True), f"{key} mismatch")
    return table


def paired_positions(table, *, prepared=False):
    required(set(XY) <= set(table), "Both XY frames are required")
    coords = table[XY].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    valid = np.isfinite(coords).all(axis=1)
    if prepared:
        # In the lab's DANT export Depth is minus the motion-corrected probe Y.
        depth = pd.to_numeric(table.Depth, errors="coerce").to_numpy(float)
        valid &= np.isclose(coords[:, 3], -depth, rtol=0, atol=0.002)
    if "MotionShift_um" in table:
        shift = pd.to_numeric(table.MotionShift_um, errors="coerce").to_numpy(float)
        valid &= np.isclose(coords[:, 1] - shift, coords[:, 3], rtol=0, atol=0.002)
    elif prepared:
        raise ValueError("Missing DANT motion shifts")
    # Only show paired estimates. Missing values must never become points at the origin.
    return [
        dict(raw=row[:2].tolist(), corrected=row[2:].tolist()) if ok else None
        for row, ok in zip(coords, valid)
    ]


class ProbeView:
    def __init__(self, bank, ref):
        self.positions = [None] * len(bank.df)
        self.source = ""
        self.note = ""
        self.grid = np.empty((0, 3))
        self.templates = None
        self.template_root = None
        sidecar = bank.folder / "positions.csv"
        try:
            if set(XY) <= set(ref):
                self.positions = paired_positions(ref)
                self.source = "Prepared coordinates" if bank.ref else "Units.csv"
            elif sidecar.is_file():
                self.positions = paired_positions(align_table(sidecar, bank.df))
                self.source = "positions.csv"
            elif not bank.ref:
                root = path_for(project_cache(bank.cfg["units"]), bank.rows[0].RatName)
                if not (root / "units.csv").is_file():
                    return
                summary = json.loads((root / "summary.json").read_text())
                required(summary.get("inferred") is False, "No verified DANT motion")
                table = align_table(root / "units.csv", bank.df, prepared=True)
                self.positions = paired_positions(table, prepared=True)
                self.source = "DANT motion"
                if any(self.positions) and (root / "waves.npz").is_file():
                    self.template_root = root
        except BAD_DATA as exc:
            self.note = f"Optional probe data unavailable ({exc})."

    def load_view_templates(self, bank):
        if self.template_root is None:
            return
        try:
            self._load_templates(self.template_root, bank)
        except BAD_DATA as exc:
            self.note = f"Optional display templates unavailable ({exc})."

    def _load_templates(self, root, bank):
        """Read common-frame displays, independently of peak-channel scoring."""
        with np.load(root / "waves.npz", allow_pickle=False) as z:
            grid = z["sites"]
            required(
                grid.ndim == 2 and grid.shape[1] == 3 and np.isfinite(grid).all(), "Invalid probe grid"
            )
            units = pd.Index(z["unit"])
            required(units.is_unique, "Repeated template unit")
            order = units.get_indexer(bank.names)
            required((order >= 0).all(), "Missing template unit")
            self.grid = grid
            if bank.cfg["source"] == "r":
                return  # Use the native ChanMap and amplitudes of the selected recording.
            self.attach_views(bank, order, z["contacts"], z["waves"])

    def attach_views(self, bank, order, contacts, waves):
        self.templates = None
        grid = self.grid
        if (
            contacts.ndim == 3
            and contacts.shape[1] == 2
            and contacts.shape[0] > order.max()
            and np.issubdtype(contacts.dtype, np.integer)
            and waves.ndim == 4
            and waves.shape[:3] == contacts.shape
            and waves.shape[3] == bank.wave.shape[1]
            and (contacts >= 0).all()
            and (contacts < len(grid)).all()
            and (grid[contacts[order], 2] == bank.shank[:, None, None]).all()
            and np.isfinite(waves).all()
        ):
            self.templates = order, contacts, waves
            self.note = ""
        else:
            self.note = "Optional raw and corrected templates are incompatible."

    def frames(self, i):
        if self.templates is None:
            return None
        order, contacts, waves = self.templates
        k = order[i]
        return {
            name: [
                [float(x), float(y), v.round(3).tolist()]
                for (x, y), v in zip(self.grid[contacts[k, j], :2], waves[k, j])
            ]
            for j, name in enumerate(("corrected", "raw"))
        }

    def metadata(self, shanks):
        rows = self.grid[np.isin(self.grid[:, 2], shanks) & np.isfinite(self.grid).all(axis=1)]
        return dict(source=self.source, note=self.note, grid=rows.tolist())
