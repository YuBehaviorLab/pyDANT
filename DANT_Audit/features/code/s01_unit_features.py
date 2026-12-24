"""s01_unit_features: per-unit features for the duplicate audit, one cache file per session (2026-12-14).

For every unit of a rat (all sessions, or --sessions):
  waveform   DANT-corrected mean waveform on 14 sites (baseline = mean of the first 10 samples, subtracted), the sites'
             (x, y), peak-to-peak (PTP) per site; position = PTP^2-weighted centroid of the sites (corrected frame)
  ACG        spike-train autocorrelogram, lags 0-300 ms in 1-ms bins, Gaussian smoothing SD 5 ms, max = 1
             (as DANT's ACG feature)
  PSTHs      correct trials (cued or self-timed), separately for FP 0.75 s and 1.5 s (>= MIN_TRIALS trials): rate in
             10-ms bins, Gaussian SD 25 ms within each segment, segments press -500 ms..FP+250 ms, release -500..+500 ms;
             also odd- and even-trial halves for the split-half reliability
Writes <pilot>/cache/features_<session>.npz. Existing session files are skipped (delete one to recompute it).
Usage:  python s01_unit_features.py --rat Rat01 [--sessions 20241002 20241003] [--tag 20261214] [--max-sessions N]
"""
import argparse
import time
import numpy as np
from scipy.ndimage import gaussian_filter1d
from common import Ephys, load_behavior, out_dir, np1_xy

FPS = (750, 1500)
BIN, SIG_MS = 10, 25
SEGS = (("press", -500, 250), ("release", -500, 500))   # press: -500 ms to FP + 250 ms (the FP is added)
MIN_TRIALS = 10
ACG_MAX, ACG_SIG, ACG_NSPK = 300, 5, 200000


def seg_edges(fp):
    return [(name, lo, hi + (fp if name == "press" else 0)) for name, lo, hi in SEGS]


def psth_trials(st, B, fp):
    """trials x bins spike counts for one FP (concatenated segments) and the segment lengths in bins."""
    cols = {"press": B.PressTime.values, "release": B.ReleaseTime.values}
    mats, lens = [], []
    for name, lo, hi in seg_edges(fp):
        nb = (hi - lo) // BIN
        M = np.zeros((len(B), nb))
        for k, e in enumerate(cols[name]):
            a, b = np.searchsorted(st, e + lo), np.searchsorted(st, e + hi)
            if b > a:
                M[k] = np.bincount(((st[a:b] - e - lo) // BIN).astype(int), minlength=nb)[:nb]
        mats.append(M); lens.append(nb)
    return np.hstack(mats), lens


def smooth_rate(C, lens):
    """mean counts -> rate (Hz), smoothed within each segment."""
    r = C.mean(0) * 1000.0 / BIN
    out, i = [], 0
    for n in lens:
        out.append(gaussian_filter1d(r[i:i + n], SIG_MS / BIN, mode="nearest")); i += n
    return np.concatenate(out)


def acg(st):
    st = st[:ACG_NSPK]
    h = np.zeros(ACG_MAX)
    for k in range(1, 5000):
        d = st[k:] - st[:-k]
        d = d[d < ACG_MAX]
        if d.size == 0:
            break
        h += np.bincount(d.astype(int), minlength=ACG_MAX)[:ACG_MAX]
    h = gaussian_filter1d(h, ACG_SIG)
    return h / h.max() if h.max() > 0 else h


def session_features(E, U, B, session):
    rows = U.index.values
    trials = B[(B.SessionName == session) & (B.Performance == "Correct") & B.PressTime.notna() & B.ReleaseTime.notna()]
    tr = {fp: trials[trials.FP == fp] for fp in FPS}          # all correct trials of this FP, cued or not
    n = len(rows)
    F = dict(row=rows, unit=U.UnitName.values.astype(str), cluster=U.ClusterID.values, depth=U.Depth.values,
             shank=U.ShankID.values, channel=U.Channel.values, rate=U.MeanFiringRate.values,
             wf=np.full((n, 14, 64), np.nan), xy=np.full((n, 14, 2), np.nan), cx=np.full(n, np.nan),
             cy=np.full(n, np.nan), ptp=np.full(n, np.nan), acg=np.zeros((n, ACG_MAX)))
    F["raw_x"], F["raw_y"] = np1_xy(U.Channel.values)
    for fp in FPS:
        L = sum((hi - lo) // BIN for _, lo, hi in seg_edges(fp))
        for s in ("", "_odd", "_even"):
            F[f"psth{fp}{s}"] = np.full((n, L), np.nan)
        F[f"n{fp}"] = np.full(n, len(tr[fp]))
    for k, r in enumerate(rows):
        w, xy = E.corrected(r)
        if w is not None and w.shape[0] == 14:
            w = w - w[:, :10].mean(1, keepdims=True)
            p = w.max(1) - w.min(1)
            F["wf"][k], F["xy"][k], F["ptp"][k] = w, xy, p.max()
            wt = p ** 2
            F["cx"][k], F["cy"][k] = (xy * wt[:, None]).sum(0) / wt.sum()
        st = E.spike_times(r)
        F["acg"][k] = acg(st)
        for fp in FPS:
            if len(tr[fp]) >= MIN_TRIALS:
                C, lens = psth_trials(st, tr[fp], fp)
                F[f"psth{fp}"][k] = smooth_rate(C, lens)
                F[f"psth{fp}_odd"][k] = smooth_rate(C[0::2], lens)
                F[f"psth{fp}_even"][k] = smooth_rate(C[1::2], lens)
    F["task"] = np.array(trials.Task.mode().iloc[0] if len(trials) else "")
    return F


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rat", required=True); ap.add_argument("--tag", default="20261214")
    ap.add_argument("--sessions", nargs="*"); ap.add_argument("--max-sessions", type=int, default=0)
    a = ap.parse_args()
    out = out_dir(a.rat, a.tag)
    E = Ephys()
    U = E.units[E.units.RatName == a.rat]
    B = load_behavior(a.rat)
    sessions = a.sessions or sorted(U.SessionName.unique())
    chk = E.check_mapping(U.index.values[:: max(1, len(U) // 40)])
    assert np.nanmin(chk) > 0.90, f"corrected-waveform index does not line up with Units.csv (min r {np.nanmin(chk):.3f})"
    done = 0
    for s in sessions:
        f = out / "cache" / f"features_{s}.npz"
        if f.exists():
            continue
        t = time.time()
        F = session_features(E, U[U.SessionName == s], B, s)
        np.savez_compressed(f, **F)
        print(f"{s}: {len(F['row'])} units, n750 {F['n750'][0]}, n1500 {F['n1500'][0]}, {time.time() - t:.1f} s", flush=True)
        done += 1
        if a.max_sessions and done >= a.max_sessions:
            break
    left = [s for s in sessions if not (out / "cache" / f"features_{s}.npz").exists()]
    print(f"mapping check r min {np.nanmin(chk):.4f}; sessions left: {len(left)}")


if __name__ == "__main__":
    main()
