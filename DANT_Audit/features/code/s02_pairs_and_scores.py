"""s02_pairs_and_scores: candidate duplicate pairs across sessions, their similarity, a calibrated score, and the
Suggested_Merge table (2026-12-14).

Pairs (from the s01 caches; same shank):
  screen   different sessions, session-order gap 1..MAX_GAP, different DANT ClusterID, corrected distance <= RADIUS
  linked   same, but the same DANT ClusterID (DANT's own links: reference for "same neuron")
  within   same session, different units, corrected distance <= WF_RADIUS (reference for "different neurons";
           can include rare Kilosort over-splits)
Features per pair:
  dist        distance between the PTP^2-weighted site centroids of the DANT-corrected waveforms (common frame, um)
  ddepth      |difference of Units.csv Depth| (motion-corrected y); draw = uncorrected peak-channel distance
  wf_r        Pearson r of the corrected waveforms concatenated over the shared sites (>= MIN_SHARED), best over
              time shifts of -3..+3 samples; wf_amp = log2 ratio of the largest shared-site PTP (B / A)
  acg_r       Pearson r of the ACGs
  psth_r      Pearson r of the PSTHs, mean (Fisher z) over the FP conditions both sessions have;
              psth_ceiling = sqrt(reliability A x reliability B) (split-half, Spearman-Brown); psth_norm = r / ceiling
Score: linear discriminant (as DANT) trained on linked vs within pairs, on atanh(wf_r), atanh(acg_r) and psth_r
("full"), or on the first two when the sessions share no FP condition ("wfacg"); in d' units (0 = midway).
Calibration and false discoveries:
  null       screen pairs between DANT tracks that co-occur in some session (known different neurons, cross-session,
             same gating); null_p = fraction of null pairs with a score >= this pair's
  q          estimated false-discovery rate among the candidate pairs (screen pairs whose tracks never co-occur)
             scoring >= this pair: N_candidates x null_p / N_candidates above (Benjamini-Hochberg style, monotone)
Suggested merges (liberal on purpose: for the pseudo-population, a missed duplicate costs more than a false merge):
  tier       screen pairs: strong (q < 0.01), likely (< 0.05), possible (< 0.20); within-session pairs scoring above the
             "likely" threshold: "within?" (possible Kilosort over-split, same neuron as two units in one session);
             screen pairs between co-occurring tracks with null_p < COOCCUR_P: "mixed?" (possibly a DANT track that
             mixes two neurons; review)
  groups     connected components of a unit graph whose edges are the DANT tracks plus the suggested pairs, at four
             levels: strong, likely, possible, liberal (= possible + within? + mixed?); one-to-many matches are
             allowed and counted
  Suggested_Merge_<rat>_<tag>.csv   every unit whose group joins >= 2 DANT tracks at the most liberal level, with
             its group at each level; cohort_duplicates.csv: groups with >= 2 cohort units, per level, with a
             suggested unit to keep (highest PSTH split-half reliability)
Usage:  python s02_pairs_and_scores.py --rat Rat01 [--tag 20261214] [--max-gap 3] [--radius 500]
"""
import argparse
import json
import numpy as np
import pandas as pd
from common import out_dir, load_cohort, ANCHORS

FPS = (750, 1500)
MAX_GAP, RADIUS, WF_RADIUS, MIN_SHARED, SHIFTS = 3, 500.0, 120.0, 6, range(-3, 4)
TIERS = ((0.01, "strong"), (0.05, "likely"), (0.20, "possible"))      # q thresholds
COOCCUR_P = 1e-4                                                     # "mixed?" flag: null tail of co-occurring tracks


def load(out):
    files = sorted((out / "cache").glob("features_*.npz"))
    assert files, "run s01_unit_features.py first"
    parts = []
    for si, f in enumerate(files):
        z = dict(np.load(f))
        z["sess"] = np.full(len(z["row"]), si)
        parts.append(z)
    keys = [k for k in parts[0] if k != "task" and np.ndim(parts[0][k]) >= 1]
    G = {k: np.concatenate([p[k] for p in parts]) for k in keys}
    G["sessions"] = np.array([f.stem.split("_")[1] for f in files])
    G["tasks"] = np.array([str(p["task"]) for p in parts])
    return G


def zrows(M):
    M = M - np.nanmean(M, 1, keepdims=True)
    sd = np.sqrt(np.nanmean(M ** 2, 1, keepdims=True))
    with np.errstate(invalid="ignore", divide="ignore"):
        return M / sd


def unit_tables(G):
    """Standardized ACG / PSTH rows and split-half reliability (Spearman-Brown) per unit and FP."""
    T = {"acg": zrows(G["acg"])}
    for fp in FPS:
        T[f"p{fp}"] = zrows(G[f"psth{fp}"])
        r = np.nanmean(zrows(G[f"psth{fp}_odd"]) * zrows(G[f"psth{fp}_even"]), 1)
        T[f"rel{fp}"] = np.where(np.isfinite(r), 2 * r / (1 + np.abs(r)), np.nan)
    return T


def rowcorr(Z, ia, ib, chunk=100000):
    out = np.empty(len(ia))
    for i in range(0, len(ia), chunk):
        out[i:i + chunk] = np.mean(Z[ia[i:i + chunk]] * Z[ib[i:i + chunk]], 1)
    return out


def wf_sim(wa, xa, wb, xb):
    ka = {(int(round(x)), int(round(y))): i for i, (x, y) in enumerate(xa)}
    pairs = [(ka[k], j) for j, k in enumerate((int(round(x)), int(round(y))) for x, y in xb) if k in ka]
    if len(pairs) < MIN_SHARED:
        return np.nan, len(pairs), np.nan
    A, B = wa[[p[0] for p in pairs]], wb[[p[1] for p in pairs]]
    best = -1.0
    for s in SHIFTS:
        a, b = (A[:, s:], B[:, :64 - s]) if s >= 0 else (A[:, :64 + s], B[:, -s:])
        a, b = a.ravel() - a.mean(), b.ravel() - b.mean()
        best = max(best, float(a @ b / np.sqrt((a @ a) * (b @ b))))
    amp = np.log2((B.max(1) - B.min(1)).max() / (A.max(1) - A.min(1)).max())
    return best, len(pairs), amp


def pair_features(G, T, ia, ib):
    D = pd.DataFrame({"ia": ia, "ib": ib})
    D["dist"] = np.hypot(G["cx"][ia] - G["cx"][ib], G["cy"][ia] - G["cy"][ib])
    D["ddepth"] = np.abs(G["depth"][ia] - G["depth"][ib])
    D["draw"] = np.hypot(G["raw_x"][ia] - G["raw_x"][ib], G["raw_y"][ia] - G["raw_y"][ib])
    D["acg_r"] = rowcorr(T["acg"], ia, ib)
    zs, ceil, nfp = np.zeros(len(ia)), np.zeros(len(ia)), np.zeros(len(ia))
    for fp in FPS:
        r = rowcorr(T[f"p{fp}"], ia, ib)
        ok = np.isfinite(r)
        zs[ok] += np.arctanh(np.clip(r[ok], -.999, .999)); nfp += ok
        c = np.sqrt(np.clip(T[f"rel{fp}"][ia], 0, 1) * np.clip(T[f"rel{fp}"][ib], 0, 1))
        ceil[ok] += np.nan_to_num(c[ok])
    with np.errstate(invalid="ignore", divide="ignore"):
        D["psth_r"] = np.where(nfp > 0, np.tanh(zs / nfp), np.nan)
        D["psth_ceiling"] = np.where(nfp > 0, ceil / nfp, np.nan)
        D["psth_norm"] = np.where(D.psth_ceiling > .1, D.psth_r / D.psth_ceiling, np.nan)
    D["n_fp"] = nfp.astype(int)
    wr, ns, amp = np.full(len(ia), np.nan), np.zeros(len(ia), int), np.full(len(ia), np.nan)
    for k in np.where(D.dist.values <= WF_RADIUS)[0]:
        a, b = ia[k], ib[k]
        wr[k], ns[k], amp[k] = wf_sim(G["wf"][a], G["xy"][a], G["wf"][b], G["xy"][b])
    D["wf_r"], D["n_shared"], D["wf_amp"] = wr, ns, amp
    return D


def build_pairs(G):
    sess, shank = G["sess"], G["shank"]
    ns = len(G["sessions"])
    by = [np.where(sess == s)[0] for s in range(ns)]
    I, J, K = [], [], []
    for s in range(ns):
        a = by[s]
        d = np.hypot(G["cx"][a][:, None] - G["cx"][a][None], G["cy"][a][:, None] - G["cy"][a][None])
        i, j = np.where(np.triu(d <= WF_RADIUS, 1) & (shank[a][:, None] == shank[a][None]))
        I.append(a[i]); J.append(a[j]); K.append(np.zeros(len(i), int))
        for g in range(1, MAX_GAP + 1):
            if s + g >= ns:
                break
            b = by[s + g]
            d = np.hypot(G["cx"][a][:, None] - G["cx"][b][None], G["cy"][a][:, None] - G["cy"][b][None])
            i, j = np.where((d <= RADIUS) & (shank[a][:, None] == shank[b][None]))
            I.append(a[i]); J.append(b[j]); K.append(np.full(len(i), g))
    ia, ib, gap = np.concatenate(I), np.concatenate(J), np.concatenate(K)
    same = G["cluster"][ia] == G["cluster"][ib]
    typ = np.where(gap == 0, "within", np.where(same, "linked", "screen"))
    return ia, ib, gap, typ


def lda(X1, X0):
    m1, m0 = X1.mean(0), X0.mean(0)
    S = (np.cov(X1.T) * (len(X1) - 1) + np.cov(X0.T) * (len(X0) - 1)) / (len(X1) + len(X0) - 2)
    w = np.linalg.solve(S, m1 - m0)
    sd = np.sqrt(w @ S @ w)
    return w / sd, (w @ (m1 + m0) / 2) / sd


def score(D):
    X = {"full": np.c_[np.arctanh(np.clip(D.wf_r, -.999, .999)), np.arctanh(np.clip(D.acg_r, -.999, .999)), D.psth_r],
         "wfacg": np.c_[np.arctanh(np.clip(D.wf_r, -.999, .999)), np.arctanh(np.clip(D.acg_r, -.999, .999))]}
    fit = {}
    for v, M in X.items():
        ok = np.isfinite(M).all(1)
        w, c = lda(M[ok & (D.type == "linked").values], M[ok & (D.type == "within").values])
        D[f"score_{v}"] = np.where(ok, M @ w - c, np.nan)
        fit[v] = dict(weights=w.round(4).tolist(), n_linked=int((ok & (D.type == "linked")).sum()),
                      n_within=int((ok & (D.type == "within")).sum()))
    D["score_variant"] = np.where(D.score_full.notna(), "full", np.where(D.score_wfacg.notna(), "wfacg", ""))
    D["score"] = D.score_full.fillna(D.score_wfacg)
    D["null_p"], D["same_pct"] = np.nan, np.nan
    for v in ("full", "wfacg"):
        m = (D.score_variant == v).values
        null = np.sort(D[f"score_{v}"][(D.type == "within") & D[f"score_{v}"].notna()].values)
        same = np.sort(D[f"score_{v}"][(D.type == "linked") & D[f"score_{v}"].notna()].values)
        s = D.score.values[m]
        D.loc[m, "null_p"] = (len(null) - np.searchsorted(null, s, "left")) / len(null)
        D.loc[m, "same_pct"] = np.searchsorted(same, s, "right") / len(same)
        fit[v]["null_99pct"] = float(np.percentile(null, 99)); fit[v]["linked_median"] = float(np.median(same))
    return fit


def qvalues(D):
    """Empirical false-discovery estimate for screen pairs. Null = screen pairs between DANT tracks that co-occur in
    some session (known different neurons, if DANT tracks are right; true matches hidden in mixed tracks make it
    conservative). q(s) = N_screen x P_null(score >= s) / N_screen(score >= s), made monotone."""
    D["null_p"], D["q"] = np.nan, np.nan
    for v in ("full", "wfacg"):
        base = (D.type == "screen").values & (D.score_variant == v).values
        null = np.sort(D.score.values[base & D.tracks_cooccur.values])
        allp = (len(null) - np.searchsorted(null, D.score.values[base], "left")) / len(null)
        D.loc[base, "null_p"] = allp
        scr = base & ~D.tracks_cooccur.values               # candidates: tracks that never co-occur
        s = D.score.values[scr]
        p = (len(null) - np.searchsorted(null, s, "left")) / len(null)
        order = np.argsort(-s)
        n_above = np.empty(len(s)); n_above[order] = np.arange(1, len(s) + 1)
        q = np.minimum(1, len(s) * p / n_above)
        q[order] = np.minimum.accumulate(q[order][::-1])[::-1]
        D.loc[scr, "q"] = q


def components(n, edges):
    parent = np.arange(n)

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]; x = parent[x]
        return x
    for a, b in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return np.array([find(x) for x in range(n)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rat", required=True); ap.add_argument("--tag", default="20261214")
    ap.add_argument("--max-gap", type=int, default=MAX_GAP); ap.add_argument("--radius", type=float, default=RADIUS)
    a = ap.parse_args()
    globals().update(MAX_GAP=a.max_gap, RADIUS=a.radius)
    out = out_dir(a.rat, a.tag)
    G = load(out); T = unit_tables(G)
    cohort = load_cohort()
    ia, ib, gap, typ = build_pairs(G)
    D = pair_features(G, T, ia, ib)
    D["gap"], D["type"] = gap, typ
    for s, i in (("a", ia), ("b", ib)):
        D[f"unit_{s}"] = G["unit"][i]; D[f"cluster_{s}"] = G["cluster"][i]; D[f"sess_{s}"] = G["sess"][i]
        D[f"session_{s}"] = G["sessions"][G["sess"][i]]; D[f"cohort_{s}"] = np.isin(G["unit"][i], list(cohort))
        D[f"ptp_{s}"] = G["ptp"][i]
    fit = score(D)
    trk = pd.DataFrame({"cluster": G["cluster"], "sess": G["sess"]}).groupby("cluster").sess.apply(frozenset).to_dict()
    D["tracks_cooccur"] = [bool(trk[x] & trk[y]) for x, y in zip(D.cluster_a, D.cluster_b)]
    qvalues(D)
    D["tier"] = ""
    for thr, name in TIERS[::-1]:
        D.loc[(D.type == "screen") & (D.q < thr), "tier"] = name
    # within-session pairs scoring above the cross-session "likely" level: possible Kilosort over-splits
    thr_likely = D.score[(D.type == "screen") & (D.q < .05)].min()
    D.loc[(D.type == "within") & (D.score >= thr_likely), "tier"] = "within?"
    # co-occurring tracks with a pair far in the null tail: possibly a mixed DANT track (review)
    D.loc[(D.type == "screen") & D.tracks_cooccur & (D.null_p < COOCCUR_P), "tier"] = "mixed?"
    # one-to-many: suggested partners of each unit in the same other session
    S = D[D.tier.isin(["strong", "likely", "possible"])]
    D["n_partners_a"] = S.groupby(["ia", "sess_b"]).size().reindex(list(zip(D.ia, D.sess_b))).fillna(0).astype(int).values
    D["n_partners_b"] = S.groupby(["ib", "sess_a"]).size().reindex(list(zip(D.ib, D.sess_a))).fillna(0).astype(int).values
    D.to_csv(out / "tables" / "pairs_all.csv.gz", index=False, float_format="%.4g")
    C = D[(D.type == "screen") & (D.q < .2)].sort_values("score", ascending=False)
    C.to_csv(out / "tables" / "candidates_ranked.csv", index=False, float_format="%.4g")

    # unit graph: DANT tracks + suggested edges, at three levels
    n = len(G["unit"])
    first = pd.Series(np.arange(n)).groupby(G["cluster"]).transform("min").values      # DANT track -> one node
    dant = list(zip(np.arange(n), first))
    U = pd.DataFrame({"UnitName": G["unit"], "Session": G["sessions"][G["sess"]], "ClusterID": G["cluster"],
                      "InCohort": np.isin(G["unit"], list(cohort)),
                      "PSTHReliability": np.nanmean(np.c_[T["rel750"], T["rel1500"]], 1)})
    levels = {"strong": ["strong"], "likely": ["strong", "likely"], "possible": ["strong", "likely", "possible"],
              "liberal": ["strong", "likely", "possible", "within?", "mixed?"]}
    for lev, tiers in levels.items():
        E = D[D.tier.isin(tiers)]
        comp = components(n, dant + list(zip(E.ia, E.ib)))
        U[f"Group_{lev}"] = comp
        U[f"NClusters_{lev}"] = U.groupby(f"Group_{lev}").ClusterID.transform("nunique")
        U[f"NCohort_{lev}"] = U.groupby(f"Group_{lev}").InCohort.transform("sum")
    keep = U.NClusters_liberal > 1
    M = U[keep].copy()
    ids = {g: f"{a.rat}_M{k + 1:04d}" for k, g in enumerate(sorted(M.Group_liberal.unique()))}
    for lev in levels:
        M[f"Group_{lev}"] = np.where(M[f"NClusters_{lev}"] > 1, M[f"Group_{lev}"].map(lambda g: f"{a.rat}_U{g:05d}"), "")
    M.insert(0, "MergeGroup", U.loc[keep, "Group_liberal"].map(ids).values)
    M = M.sort_values(["MergeGroup", "Session", "UnitName"])
    M.to_csv(out / "tables" / f"Suggested_Merge_{a.rat}_{a.tag}.csv", index=False, float_format="%.3g")
    ev = D[D.tier != ""][["tier", "unit_a", "unit_b", "type", "gap", "dist", "wf_r", "wf_amp", "acg_r", "psth_r",
                          "psth_norm", "score", "null_p", "q", "tracks_cooccur", "n_partners_a", "n_partners_b"]]
    ev.to_csv(out / "tables" / f"Suggested_Merge_{a.rat}_{a.tag}_evidence.csv", index=False, float_format="%.4g")
    # cohort duplicates per level: groups with >= 2 cohort units; suggested representative = most reliable PSTH
    rows = []
    for lev in levels:
        g = U[U.InCohort & (U[f"NCohort_{lev}"] >= 2)]
        for gid, grp in g.groupby(f"Group_{lev}"):
            rep = grp.sort_values("PSTHReliability", ascending=False).UnitName.iloc[0]
            for r in grp.itertuples():
                rows.append(dict(Level=lev, Group=f"{a.rat}_U{gid:05d}", UnitName=r.UnitName, Session=r.Session,
                                 ClusterID=r.ClusterID, PSTHReliability=r.PSTHReliability, KeepSuggested=r.UnitName == rep))
    CD = pd.DataFrame(rows)
    CD.to_csv(out / "tables" / "cohort_duplicates.csv", index=False, float_format="%.3g")
    coh_summary = {lev: dict(groups=int(CD[CD.Level == lev].Group.nunique()) if len(CD) else 0,
                             units=int((CD.Level == lev).sum()) if len(CD) else 0,
                             drop=int(((CD.Level == lev) & ~CD.KeepSuggested).sum()) if len(CD) else 0) for lev in levels}
    gsize = {lev: U[U[f"NClusters_{lev}"] > 1].groupby(f"Group_{lev}").ClusterID.nunique().describe().round(1).to_dict()
             for lev in levels}

    # anchors: features even when outside the gating
    rows = []
    name2i = {u: k for k, u in enumerate(G["unit"])}
    for ua, ub, note in ANCHORS.get(a.rat, []):
        hit = D[(D.unit_a == ua) & (D.unit_b == ub)]
        if len(hit):
            r = hit.iloc[0].to_dict()
            scr = D[(D.type == "screen") & D.score.notna()].score
            r["rank_among_screen"] = int((scr > r["score"]).sum() + 1); r["n_screen"] = int(len(scr))
        else:
            r = pair_features(G, T, np.array([name2i[ua]]), np.array([name2i[ub]])).iloc[0].to_dict()
            r["type"] = "outside gating"
        r.update(unit_a=ua, unit_b=ub, note=note)
        rows.append(r)
    A = pd.DataFrame(rows)
    A.to_csv(out / "tables" / "anchors.csv", index=False, float_format="%.4g")

    summ = dict(rat=a.rat, units=int(n), sessions=int(len(G["sessions"])), max_gap=MAX_GAP, radius=RADIUS,
                wf_radius=WF_RADIUS, pairs=D.type.value_counts().to_dict(), lda=fit,
                screen_scored=int(((D.type == "screen") & D.score.notna()).sum()),
                null_known_different=int(((D.type == "screen") & D.score.notna() & D.tracks_cooccur).sum()),
                tiers=D.tier.value_counts().to_dict(), score_threshold_likely=float(thr_likely),
                clusters_joined={lev: int((U[f"NClusters_{lev}"] > 1).groupby(U[f"Group_{lev}"]).any().sum()) for lev in levels},
                group_size_clusters=gsize, cohort_units_rat=int(U.InCohort.sum()), cohort_duplicates=coh_summary)
    json.dump(summ, open(out / "tables" / "summary.json", "w"), indent=1, default=str)
    print(json.dumps(summ, indent=1, default=str))
    cols = ["unit_a", "unit_b", "type", "gap", "dist", "ddepth", "draw", "n_shared", "wf_r", "wf_amp", "acg_r", "psth_r",
            "psth_norm", "score", "null_p", "q", "tier", "tracks_cooccur", "n_partners_a", "n_partners_b",
            "rank_among_screen", "cluster_a", "cluster_b"]
    print(A[[c for c in cols if c in A]].T.to_string())


if __name__ == "__main__":
    main()
