"""Score links without training on either of the original clusters under comparison."""

from collections import defaultdict
import numpy as np
from scipy.spatial import cKDTree
import rat_bayes as nb
from psth_guard import guard, matched_psth

FOLDS = 5
WEAK = 0.20
RADIUS = nb.RADIUS
LAG = 2
# B window starting at k aligns to sample LAG of A. Prefer zero on exact ties.
SHIFTS = np.arange(LAG, -LAG - 1, -1)
PREFERENCE = np.argsort(np.abs(SHIFTS), kind="stable")


def standard(x):
    y = x - x.mean(axis=-1, keepdims=True)
    scale = np.linalg.norm(y, axis=-1, keepdims=True)
    return np.divide(y, scale, out=np.full_like(y, np.nan), where=scale > 1e-10)


def pair_indices(groups):
    ix = []
    for k in groups.values():
        if len(k) < 2:
            continue
        a, b = np.triu_indices(len(k), 1)
        ix.append(np.stack((np.take(k, a), np.take(k, b))))
    return np.concatenate(ix, axis=1) if ix else np.empty((2, 0), int)


def grouped(keys):
    groups = defaultdict(list)
    for i, k in enumerate(keys):
        groups[k].append(i)
    return groups


def shared_correlations(i, j, patches):
    """Compare common sites in a verified, single probe frame, following DANT_Audit."""
    ids, w, e = patches
    match = ids[i, :, None] == ids[j, None, :]
    mask = match.any(2)
    idx = match.argmax(2)
    denom = np.maximum(e.sum(1), 1e-12)
    eligible = (
        (mask.sum(1) >= 4)
        & ((mask * e[i]).sum(1) >= 0.5 * denom[i])
        & ((mask * np.take_along_axis(e[j], idx, 1)).sum(1) >= 0.5 * denom[j])
    )
    scores = np.full((len(i), len(SHIFTS)), np.nan)
    x = w[i[eligible]]
    y = np.take_along_axis(w[j[eligible]], idx[eligible, :, None], 1)
    m = mask[eligible, :, None]

    def norm(z):
        z = (z - (m * z).sum((1, 2), keepdims=True) / (m.sum(1, keepdims=True) * z.shape[-1])) * m
        den = np.sqrt((z * z).sum((1, 2), keepdims=True))
        return np.divide(z, den, out=np.full_like(z, np.nan), where=den > 1e-10)

    x = norm(x[:, :, LAG:-LAG])
    scores[eligible] = np.column_stack(
        [(x * norm(y[:, :, k : k + x.shape[2]])).sum((1, 2)) for k in range(2 * LAG + 1)]
    )
    return scores


class Model:
    def __init__(self, bank, progress):
        self.b = bank
        self.original = grouped(bank.tracks)
        self.sessions = grouped(bank.date)
        self.z = standard(bank.acg)
        n = bank.wave.shape[1] - 2 * LAG
        self.shift = [standard(bank.wave[:, k : k + n]) for k in range(2 * LAG + 1)]
        self.xy = bank.xy
        self.sh = bank.shank
        self.ok = np.isfinite(self.xy).all(1) & np.isfinite(self.sh)
        self.models = {}
        self.lookup = {}
        self.train(progress)

    def near(self, i, j):
        return (
            self.ok[i]
            & self.ok[j]
            & (self.sh[i] == self.sh[j])
            & (np.linalg.norm(self.xy[i] - self.xy[j], axis=1) < RADIUS)
        )

    def measure(self, i, j):
        """Normalized cross-correlation over equal windows. One lag for all shared sites."""
        cols = np.empty((len(i), 3))
        alignment = np.empty((len(i), 2))
        for start in range(0, len(i), 512):
            sl = slice(start, start + 512)
            # Canonical order keeps the fixed central window identical in either direction.
            a, b = np.minimum(i[sl], j[sl]), np.maximum(i[sl], j[sl])
            if getattr(self.b, "windows", None) is not None:
                corr = self.b.windows.correlations(a, b)
            elif self.b.patches is not None:
                corr = shared_correlations(a, b, self.b.patches)
            else:
                x = self.shift[LAG][a]
                corr = np.column_stack([np.einsum("ij,ij->i", x, y[b]) for y in self.shift])
            best = PREFERENCE[np.nan_to_num(corr[:, PREFERENCE], nan=-np.inf).argmax(axis=1)]
            wave = corr[np.arange(len(best)), best]
            alignment[sl, 0] = np.clip(corr[:, LAG], -1, 1)
            alignment[sl, 1] = SHIFTS[best]
            acg = np.einsum("ij,ij->i", self.z[a], self.z[b])
            cols[sl] = np.c_[
                np.clip(wave, -1, 1),
                np.clip(acg, -1, 1),
                np.linalg.norm(self.xy[a] - self.xy[b], axis=1),
            ]
        return cols, alignment

    def train(self, progress):
        progress("Fitting within-animal model · holding out whole clusters")
        # A deterministic fold assignment permits repeated queries without retraining.
        track, inv = np.unique(self.b.tracks, return_inverse=True)
        self.fold = (np.random.default_rng(20261218).permutation(len(track)) % FOLDS)[inv]
        ip, jp = pair_indices(self.original)
        ic, jc = pair_indices(self.sessions)
        i = np.r_[ip, ic]
        j = np.r_[jp, jc]
        ok = self.near(i, j)
        i, j = i[ok], j[ok]
        f, alignment = self.measure(i, j)
        valid = np.isfinite(f).all(1)
        y = self.b.tracks[i] == self.b.tracks[j]
        # A cluster with a repeated session cannot safely label positives or controls.
        invalid = set()
        for t, ids in self.original.items():
            if len(np.unique(self.b.date[ids])) != len(ids):
                invalid.add(t)
        clean = ~np.isin(self.b.tracks, list(invalid))
        valid &= clean[i] & clean[j]
        baseline = valid.copy()
        self.training = None
        if getattr(self.b, "windows", None) is not None:
            progress("Screening within-chain training examples by matched PSTH")
            positive = valid & y
            psth = matched_psth(self.b.ref, self.b.names, i[positive], j[positive])
            valid, self.training = guard(valid, y, psth)
        self.totals = [int((valid & y).sum()), int((valid & ~y).sum())]
        # Prior denominator counts nearby cross-session opportunities, including links.
        # Fold-by-fold tree counts avoid allocating all possible unit pairs.
        geo = np.zeros((FOLDS, FOLDS), np.int64)
        available = clean & self.ok & np.isfinite(self.z).all(1) & np.isfinite(self.shift[LAG]).all(1)
        for shank in np.unique(self.sh[available]):
            trees = [
                cKDTree(self.xy[available & (self.sh == shank) & (self.fold == k)]) for k in range(FOLDS)
            ]
            for a, t in enumerate(trees):
                for c in range(a, FOLDS):
                    size = t.count_neighbors(trees[c], np.nextafter(RADIUS, 0))
                    geo[a, c] += (size - t.n) // 2 if a == c else size
        for a in range(FOLDS):
            for c in range(a, FOLDS):
                keep = ~np.isin(self.fold, [a, c])
                base = baseline & keep[i] & keep[j]
                use = valid & base
                total = geo[
                    np.ix_(
                        [k for k in range(FOLDS) if k not in (a, c)],
                        [k for k in range(FOLDS) if k not in (a, c)],
                    )
                ].sum()
                background = int(total - base.sum())
                if not use.any():
                    continue
                try:
                    fit = nb.fit(f[use], y[use], background)
                    if self.training is not None:
                        # Thinning trustworthy labels must not redefine match prevalence.
                        n = int((base & y).sum())
                        fit.update(prior=(n + .5) / (n + background + 1),
                                   unfilteredChain=n, psthMin=self.training['threshold'])
                    self.models[a, c] = fit
                except ValueError:
                    continue
        self.record(i[y], j[y], f[y], alignment[y])
        self.prime([(a, b) for ids in self.original.values() for a, b in zip(ids, ids[1:])])

    def record(self, i, j, f, alignment):
        p = np.full(len(i), np.nan)
        keys = np.minimum(self.fold[i], self.fold[j]) * FOLDS + np.maximum(self.fold[i], self.fold[j])
        valid = np.isfinite(f).all(1) & self.near(i, j)
        for (a, b), model in self.models.items():
            sel = (keys == a * FOLDS + b) & valid
            if sel.any():
                p[sel] = nb.predict(model, f[sel])
        for a, b, x, score, (zero, shift) in zip(i, j, f, p, alignment):
            wf, acg, d = [float(k) if np.isfinite(k) else None for k in x]
            reason = ""
            if self.b.date[a] == self.b.date[b]:
                reason = "Same session"
                score = np.nan
            elif not np.isfinite(self.sh[[a, b]]).all():
                reason = "Unknown shank"
            elif self.sh[a] != self.sh[b]:
                reason = "Different shanks"
                d = None
            elif d is None:
                reason = "Position missing"
            elif d >= RADIUS:
                reason = "Outside model radius"
            elif wf is None:
                reason = ("Incomplete recording coverage on one or both windows"
                          if getattr(self.b, "windows", None) is not None else "Waveform coverage insufficient")
            elif acg is None:
                reason = "ACG unavailable"
            elif not np.isfinite(score):
                reason = "Too few independent training pairs"
            self.lookup[min(a, b), max(a, b)] = dict(
                zeroR=float(zero) if np.isfinite(zero) else None,
                shiftB=int(shift) if wf is not None else None,
                w=wf,
                r=acg,
                d=d,
                p=float(score) if np.isfinite(score) else None,
                reason=reason,
            )

    def prime(self, pairs):
        todo = sorted(
            {(min(a, b), max(a, b)) for a, b in pairs if (min(a, b), max(a, b)) not in self.lookup}
        )
        if todo:
            i, j = np.asarray(todo, int).T
            self.record(i, j, *self.measure(i, j))

    def pair(self, a, b):
        result = self.lookup[min(a, b), max(a, b)]
        if a > b and result["shiftB"] is not None:
            return dict(result, shiftB=-result["shiftB"])
        return result

    def targets(self, ids, window):
        """All vacant dates inside a chain, plus the requested number at each end."""
        dates = self.b.date[ids]
        rows = []
        keys = []
        for day in range(max(0, dates[0] - window), min(len(self.b.days), dates[-1] + 1 + window)):
            k = int(np.searchsorted(dates, day))
            if k < len(ids) and dates[k] == day:
                continue
            anchors = ids[max(0, k - 1) : k + 1]
            kind = "before" if k == 0 else "after" if k == len(ids) else "gap"
            ix = np.asarray(self.sessions.get(day, []), int)
            near = np.zeros(len(ix), bool)
            for a in anchors:
                have = np.isfinite(self.sh[ix]) & np.isfinite(self.sh[a])
                same = np.where(have, self.sh[ix] == self.sh[a], self.b.chan[ix] == self.b.chan[a])
                delta = np.linalg.norm(self.xy[ix] - self.xy[a], axis=1)
                # Keep unpositioned units available for visual review on a known channel.
                near |= same & (
                    (delta < RADIUS) | (~np.isfinite(delta) & (self.b.chan[ix] == self.b.chan[a]))
                )
            ix = ix[near].tolist()
            keys.extend((a, b) for b in ix for a in anchors)
            rows.append((day, kind, anchors, ix))
        return rows, keys

    def scan(self, ids, window):
        rows, keys = self.targets(ids, window)
        self.prime(keys)
        return rows

    def strongest(self, members, window):
        """Rank the best candidate at each vacancy. Discard bulk comparisons after each block."""
        results = []
        batch = []
        pairs = []

        def score_batch():
            saved = self.lookup
            self.lookup = {}
            try:
                self.prime(pairs)
                for track, rows in batch:
                    for day, kind, anchors, ix in rows:
                        best = None
                        for i in ix:
                            ps = [self.pair(i, a)["p"] for a in anchors]
                            if None in ps:
                                continue
                            support = min(ps)
                            if best is None or best["score"] < support:
                                best = dict(track=track, day=int(day), kind=kind, unit=i, score=support)
                        if best:
                            results.append(best)
            finally:
                self.lookup = saved
                batch.clear()
                pairs.clear()

        for track, ids in members.items():
            if not ids or len(set(self.b.date[ids])) != len(ids):
                continue
            rows, keys = self.targets(ids, window)
            batch.append((track, rows))
            pairs.extend(keys)
            if len(pairs) > 30000:
                score_batch()
        if pairs:
            score_batch()
        return sorted(results, key=lambda r: -r["score"])
