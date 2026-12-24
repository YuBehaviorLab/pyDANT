"""Expand prepared DANT audit catalogs from r arrays. Original inputs are read only."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import numpy as np
import pandas as pd
from scipy.linalg import cho_factor, cho_solve

from sources import HERE, Recording, geometry_r, waves_r, path_r, au


def digest(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(folder, target, rat):
    u = pd.read_csv(folder / "units.csv", dtype={"SessionName": str})
    with np.load(folder / "waves.npz", allow_pickle=False) as old:
        sites, contacts, templates = old["sites"], old["contacts"], old["waves"]
        if not u.UnitName.is_unique or not np.array_equal(u.UnitName, old["unit"]):
            raise ValueError("Unit order changed")
    shanks = u.ShankID.to_numpy()
    groups = {sh: np.flatnonzero(sites[:, 2] == sh) for sh in np.unique(shanks)}
    width = max(map(len, groups.values()))
    if set(u.RatName) != {rat} or not np.isfinite(sites).all() or not np.isfinite(u.MotionShift_um).all():
        raise ValueError("Missing animal, site or motion data")
    if not np.allclose(u.YRaw_um - u.MotionShift_um, u.YCorrected_um, atol=0.002, rtol=0):
        raise ValueError("Position mismatch")
    shape = (len(u), width, templates.shape[-1])
    arrays = [np.lib.format.open_memmap(target / (k + ".npy"), mode="w+", dtype="f4", shape=shape)
              for k in ("corrected", "raw")]
    errors = np.zeros((len(u), 2))
    counts = np.zeros_like(errors, dtype=int)
    scale = 1.25 if u.Probe.iloc[0].endswith("2.0") else .25
    log = []
    for date, df in u.groupby("SessionName"):
        filename = path_r(rat, date)
        with Recording(filename) as r:
            geom = geometry_r(r)
            for sh, part in df.groupby("ShankID"):
                idx = groups[sh]
                xy = sites[idx, :2]
                same = np.flatnonzero(geom[:, 2] == sh)
                known = geom[same, :2]
                lookup = {tuple(pt): k for k, pt in enumerate(known)}
                if len(lookup) != len(known) or not len(known):
                    raise ValueError("Invalid channel map")
                take = np.array([lookup.get(tuple(pt), -1) for pt in xy])
                actual = take >= 0
                # Krig on the recorded shank, using the original DANT displacement.
                ridge = cho_factor(au.spatial_kernel(known, known, 0) + .01 * np.eye(len(known)))
                local = {int(g): j for j, g in enumerate(idx)}
                for row in part.itertuples():
                    j, name = row.Index, row.UnitName
                    unit = r._row(name)
                    if unit != int(row.Unit) - 1:
                        raise ValueError("Raw identity mismatch " + name)
                    raw = waves_r(r, unit)
                    if raw.shape != (len(geom), shape[-1]) or not np.isfinite(raw).all():
                        raise ValueError("Invalid waveform " + name)
                    raw = raw[same] * scale
                    coeff = cho_solve(ridge, raw, check_finite=False)
                    dy = float(row.MotionShift_um)
                    shifted = xy[:, 1] + dy
                    supported = (shifted >= known[:, 1].min()) & (shifted <= known[:, 1].max())
                    # No extrapolation beyond the recorded depth range. A genuinely
                    # unrecorded raw site stays absent, never a zero-padded waveform.
                    for frame, mask in enumerate((supported, actual)):
                        w = arrays[frame][j]
                        w[:] = np.nan
                        signal = (au.spatial_kernel(xy[mask], known, dy) @ coeff if not frame
                                  else raw[take[mask]])
                        w[:len(xy)][mask] = signal - signal[:, :8].mean(1, keepdims=True)
                        legacy = np.array([local[int(g)] for g in contacts[j, frame]])
                        use = mask[legacy]
                        counts[j, frame] = int(use.sum())
                        if use.any():
                            errors[j, frame] = np.max(abs(w[legacy[use]] - templates[j, frame, use]))
                        if not np.isfinite(w[:len(xy)][mask]).all():
                            raise ValueError("Nonfinite projected waveform " + name)
            log.append((date, filename.stat().st_size, filename.stat().st_mtime_ns))
    for a in arrays:
        a.flush()
    report = pd.DataFrame(dict(UnitName=u.UnitName, CorrectedChecked=counts[:, 0], RawChecked=counts[:, 1],
                               CorrectedMaxAbsUV=errors[:, 0], RawMaxAbsUV=errors[:, 1]))
    report.to_csv(target / "validation.csv", index=False)
    print(rat, "rows", len(u), "checks", counts.min(0), "maximum errors", errors.max(0),
          "above .001 uV", (errors > .001).sum(0), "zero support", (counts == 0).sum(0), flush=True)
    if not np.isfinite(errors).all() or errors.max() >= .001:
        raise ValueError("Expanded templates disagree with the reference")
    np.savez(target / "index.npz", names=u.UnitName.to_numpy(str), sites=sites, shanks=shanks)
    meta = dict(version=1, rat=rat, rows=len(u), units=digest(folder / "units.csv"),
                templates=digest(folder / "waves.npz"), scale=scale, sessions=log,
                max_error_uv=errors.max(0).tolist())
    (target / "metadata.json").write_text(json.dumps(meta, indent=2) + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("rats", nargs="+")
    p.add_argument("--cache", type=Path, default=HERE / "cache")
    p.add_argument("--output", type=Path, help="Separate cache root, with subfolders per rat")
    args = p.parse_args()
    for rat in args.rats:
        if Path(rat).name != rat or not rat or rat == "..":
            raise ValueError("Choose a rat name")
        folder = args.cache / rat
        dest = (args.output or args.cache) / rat / "windows_v1"
        if dest.exists():
            raise FileExistsError(f"{dest} exists. Use --output to create a separate version.")
        dest.parent.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as td:
            work = Path(td) / "build"
            work.mkdir()
            build(folder, work, rat)
            work.rename(dest)


if __name__ == "__main__":
    main()
