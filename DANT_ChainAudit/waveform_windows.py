"""Two peak-centered correlations on a common probe grid, independent of the UI.
Same module in both standalone audits. Arrays store real µV and NaN outside support.
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path

import numpy as np

METHOD = "Two windows · 38 sites · mean r"
LAG = 2
MIN_SHARED = 4
MIN_FRACTION = 0.5
OPTIONS = ("38", "14", "40", "strong14")
PREF = np.array([2, 1, 3, 0, 4])


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


@lru_cache(maxsize=32)
def _digest(path, size, mtime):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def digest(path):
    st = path.stat()
    return _digest(path, st.st_size, st.st_mtime_ns)


def directional(wa, wb, sites, anchor):
    """Compute at the SAME coordinates in A and B. Invalid sites contribute no samples.

    The caller has ordered pairs by stable recording ID. A stays fixed and B moves.
    Return the five correlations, available count and fraction of the anchor's
    squared peak-to-peak amplitudes on actually comparable sites.
    """
    ok = sites >= 0
    peak = np.ptp(anchor, axis=-1)
    power = np.where(ok, peak * peak, 0.)
    use = ok & np.isfinite(wa[..., 0]) & np.isfinite(wb[..., 0])
    count = use.sum(1)
    frac = np.where(use, power, 0.).sum(1) / np.maximum(power.sum(1), 1e-20)
    eligible = (count >= MIN_SHARED) & (frac >= MIN_FRACTION)
    x = np.where(use[..., None], wa[..., LAG:-LAG], 0.).astype(np.float64)
    y = np.where(use[..., None], wb, 0.).astype(np.float64)
    n = np.maximum(1, count * x.shape[-1])
    def dot(u, v):
        return np.einsum("ijk,ijk->i", u, v)
    sx = x.sum((1, 2))
    xx = dot(x, x) - sx*sx / n
    corr = np.full((len(wa), 2*LAG+1), np.nan)
    for k in range(corr.shape[1]):
        b = y[..., k:k+x.shape[-1]]
        sy = b.sum((1, 2))
        yy = dot(b, b) - sy*sy / n
        denom = np.sqrt(np.maximum(0., xx) * np.maximum(0., yy))
        np.divide(dot(x, b) - sx*sy/n, denom, out=corr[:, k],
                  where=eligible & (denom > 1e-10))
    return np.clip(corr, -1, 1), count, frac


class Windows:
    """A memory-mapped full-shank library. Window sizes are independent of plot limits."""
    def __init__(self, reference, names, shanks, root=None):
        reference = Path(reference)
        root = Path(root) if root else reference / "windows_v1"
        self.root = root
        meta = json.loads((root / "metadata.json").read_text())
        check(meta["version"] == 1 and max(meta["max_error_uv"]) < .001, "Unverified site templates")
        check(meta["units"] == digest(reference / "units.csv") and
              meta["templates"] == digest(reference / "waves.npz"), "Stale site cache. Rebuild it.")
        with np.load(root / "index.npz", allow_pickle=False) as z:
            unit, sh, self.grid = z["names"], z["shanks"], z["sites"]
        ix = {n: i for i, n in enumerate(unit)}
        check(len(ix) == len(unit) == meta["rows"] and set(names) <= ix.keys(), "Site ID mismatch")
        self.order = np.array([ix[k] for k in names], int)
        self.sh = sh[self.order]
        check(np.array_equal(self.sh, shanks), "Site shank mismatch")
        self.site_ids = {s: np.flatnonzero(self.grid[:, 2] == s) for s in np.unique(self.sh)}
        self.arrays = tuple(np.load(root / (v + ".npy"), mmap_mode="r", allow_pickle=False)
                            for v in ("corrected", "raw"))
        check(self.arrays[0].shape == self.arrays[1].shape and self.arrays[0].shape[0] == len(unit)
              and self.arrays[0].shape[-1] > 2*LAG, "Invalid site cache")
        self._neighborhood = {}
        self._windows = {}

    def sites(self, a, raw=False, mode="38"):
        """Select only on the anchor. Fixed order of distance ties comes from the probe grid."""
        check(mode in OPTIONS, "Unexpected site count")
        a = np.asarray(a, dtype=int)
        res = np.full((len(a), 14 if mode == "strong14" else int(mode)), -1, dtype=int)
        for code in np.unique(self.sh[a]):
            rows = np.flatnonzero(self.sh[a] == code)
            if code not in self._neighborhood:
                xy = self.grid[self.site_ids[code], :2]
                squared = ((xy[:, None] - xy[None]) ** 2).sum(2)
                self._neighborhood[code] = np.argsort(squared, axis=1, kind="stable")
            near = self._neighborhood[code]
            bank = self.arrays[int(raw)]
            for pos in rows:
                i = self.order[a[pos]]
                key = (i, raw)
                if key not in self._windows:
                    w = bank[i, :len(near)]
                    ptp = np.ptp(w, axis=1)
                    good = np.isfinite(ptp) & (ptp > 0)
                    order = near[np.where(good, ptp, -1.).argmax()]
                    local = order[good[order]][:40]
                    strongest = local[:38][np.argsort(-ptp[local[:38]], kind="stable")[:14]]
                    self._windows[key] = local, strongest
                ids = self._windows[key][int(mode == "strong14")][:res.shape[1]]
                res[pos, :len(ids)] = ids
        return res

    def metrics(self, a, b, mode="38", raw=False):
        """Both windows use the same physical lag. Swapping inputs swaps directional r."""
        a, b = np.asarray(a, int), np.asarray(b, int)
        reverse = self.order[a] > self.order[b]
        x, y = np.where(reverse, b, a), np.where(reverse, a, b)
        arr = self.arrays[int(raw)]
        def one(anchor, first):
            ids = self.sites(anchor, raw, mode)
            wa, wb = (arr[self.order[i, None], ids] for i in (x, y))
            return directional(wa, wb, ids, wa if first else wb)
        left = one(x, True)
        right = one(y, False)
        mean = (left[0] + right[0]) / 2.
        mean[self.sh[a] != self.sh[b]] = np.nan
        mean[reverse] = mean[reverse, ::-1]
        widths = np.where(reverse[:, None], right[0][:, ::-1], left[0])
        other = np.where(reverse[:, None], left[0][:, ::-1], right[0])
        def orient(j):
            return np.where(reverse, right[j], left[j]), np.where(reverse, left[j], right[j])
        return mean, widths, other, orient(1), orient(2)

    def correlations(self, a, b):
        return self.metrics(a, b)[0]

    def pair(self, i, j, mode="38", raw=False):
        check(self.sh[i] == self.sh[j], "Different shanks")
        mean, ra, rb, counts, support = self.metrics([i], [j], mode, raw)
        best = PREF[np.argmax(np.where(np.isfinite(mean[0, PREF]), mean[0, PREF], -np.inf))]
        def num(v):
            return float(v) if np.isfinite(v) else None
        score = num(mean[0, best])
        return dict(w=score, a=num(ra[0, best]), b=num(rb[0, best]), zeroR=num(mean[0, LAG]),
                    shiftB=int(LAG-best) if score is not None else None,
                    counts=[int(t[0]) for t in counts], energy=[float(t[0]) for t in support])

    def view(self, ids, mode="38", raw=False, full=False):
        """Union of requested windows. Fetch both traces even outside the other unit's window."""
        check(len(set(self.sh[ids])) == 1, "Different shanks")
        grid = self.grid[self.site_ids[self.sh[ids[0]]]]
        selected = self.sites(ids, raw, mode)
        cols = np.arange(len(grid)) if full else np.unique(selected[selected >= 0])
        data = []
        for k, i in enumerate(ids):
            w = self.arrays[int(raw)][self.order[i], cols]
            traces = [[float(x), float(y), trace.astype(float).round(4).tolist()]
                      for (x, y), trace in zip(grid[cols, :2], w) if np.isfinite(trace).all()]
            data.append(traces)
        return data

    def describe(self, i, j, mode="38", raw=False, full=False):
        check(0 <= i < len(self.sh) and 0 <= j < len(self.sh) and i != j, "Invalid unit")
        scores = self.pair(i, j, mode, raw)
        grid = self.grid[self.site_ids[self.sh[i]]]
        ids = self.sites([i,j], raw, mode)
        scores["windows"] = [grid[v[v >= 0], :2].tolist() for v in ids]
        scores["sites"] = self.view([i, j], mode, raw, full)
        return scores
