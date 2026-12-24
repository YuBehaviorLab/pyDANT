"""Rebuild the M2 Step 6 cross-validated time-warped firing rates from SDF MAT files."""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import os

import h5py
import numpy as np
import pandas as pd
from scipy.io import loadmat
from scipy.ndimage import convolve1d

HERE = Path(__file__).resolve().parent
_base = HERE.parents[1] if (HERE.parent / "study_input.py").exists() else HERE.parent
DATA = Path(os.environ.get("SRT_DATA", _base / "Results/Fig_M2Ephys_SRTST/Data"))
PREFIX = "Step6_SRT_population_"
SEED = 20260929
BIN = 5
SIGMA = 25
FPS = (750, 1500)
TIMES = {750: np.arange(-1000, 3001, BIN), 1500: np.arange(-1750, 2001, BIN)}
KERNEL = np.exp(-.5 * (np.arange(-4*SIGMA, 4*SIGMA+1, BIN)/SIGMA)**2)
KERNEL /= KERNEL.sum()
RATES = ("fp750_ranking", "fp750_heldout", "fp1500_all")
COUNTS = ("FP750ValidTrials", "FP750RankingTrials", "FP750HeldoutTrials", "FP1500ValidTrials")
MEDIANS = tuple(f"FP{fp}Median{m}Ms" for fp in FPS for m in ("ReactionTime", "RetrievalDuration"))


def require(test, message):
    if not test:
        raise ValueError(message)


def scope_table(data=DATA):
    unit = pd.read_csv(data / "Population" / (PREFIX+"unit_timing.csv"), dtype={"SessionName": str})
    step4 = pd.read_csv(data / "Units_M2_SRT_selected.csv")
    require(unit.UnitID.is_unique and np.array_equal(unit.UnitID, step4.UnitID)
            and np.array_equal(unit.ClusterID, step4.ClusterID)
            and np.array_equal(unit.PopulationRow, 1+np.arange(len(unit))), "Step 4 and Step 6 rows disagree.")
    return unit


def landmarks(medians):
    """Step 6 averages session medians once per selected unit, separately by FP."""
    means = np.nanmean(np.asarray(medians, dtype=float), axis=0).reshape(2, 2)
    targets = {}
    for fp, (rt, retrieval) in zip(FPS, means):
        require(0 < rt < rt+retrieval <= TIMES[fp][-1],
                f"FP {fp} subset landmarks fall outside the Step 6 window. Use original landmarks.")
        targets[fp] = np.array([-fp, 0., rt, rt+retrieval])
    return targets


def split_rows(valid, rng):
    if len(valid) < 2:
        return valid[:0], valid[:0]
    # MATLAB randperm(n) with rng(seed,'twister'), in stable session order.
    shuffled = valid[np.argsort(rng.random_sample(len(valid)), kind="stable")]
    return np.split(shuffled, [len(valid)//2])


def plans(table, data=DATA, seed=SEED):
    """Recover the original random draw for each session and check all trial identities."""
    keys = table.RatName+"|"+table.SessionName
    splits = pd.read_csv(data / "Population" / (PREFIX+"trial_split.csv"))
    groups = splits.groupby("SessionKey", sort=False)
    rng = np.random.RandomState(seed)
    with h5py.File(data / "Population" / (PREFIX+"activity.mat"), "r") as mat:
        phase = mat["population/phase_warped"]
        saved = phase["session_plan"]
        refs = {fp: phase[f"landmarks_fp{fp}_ms"][()].ravel() for fp in FPS}
        require(keys.nunique()==saved["FP750ValidRows"].size==groups.ngroups, "Session inventory differs.")
        out = {}
        for i, key in enumerate(keys.unique()):
            def rows(field):
                return mat[saved[field][0,i]][()].astype(int).ravel()-1
            valid, long = rows("FP750ValidRows"), rows("FP1500ValidRows")
            ranking, held = split_rows(valid, rng)
            if seed == SEED:
                require(np.array_equal(ranking, rows("FP750RankingRows")) and
                        np.array_equal(held, rows("FP750HeldoutRows")), "Split mismatch in "+key)
            audit = groups.get_group(key)
            if seed == SEED:
                for role, idx in zip(("Ranking", "HeldOut", "All"), (ranking,held,long)):
                    recorded = audit.loc[audit.SplitRole==role, "EventTableRow"].to_numpy()-1
                    require(np.array_equal(np.sort(idx), recorded), "Split CSV mismatch in "+key)
            times = audit[["PressTimeMs","TriggerTimeMs","ReleaseTimeMs","PokeTimeMs"]].to_numpy()
            out[key] = (valid, ranking, held, long, times)
    return out, refs


def unit_data(file):
    # s.sdfs_trials exposes the events also stored in the opaque MATLAB table s.events.
    s = loadmat(file, simplify_cells=True, variable_names=["s"])["s"]
    require(s["unit_id"]==file.stem, "UnitID mismatch in "+str(file))
    spk = np.asarray(s["unit"]["spike_times_ms"], float).ravel()
    if np.any(np.diff(spk)<0):
        spk = np.sort(spk)
    require(np.isfinite(spk).all(), "Nonfinite spike time in "+file.name)
    trials = s["sdfs_trials"]
    if isinstance(trials, dict):
        trials = [trials]
    times = np.full((len(trials),4), np.nan)
    fp = np.zeros(len(trials))
    for i, trial in enumerate(trials):
        if str(trial["trial_type"]).lower()!="normal" or str(trial["outcome"]).lower()!="correct":
            continue
        fp[i] = trial["fp"]
        for j, name in enumerate(("press","trigger","release","poke")):
            event = trial.get(name)
            value = event.get("event_time") if isinstance(event, dict) else None
            if value is not None and np.size(value)==1:
                times[i,j] = float(value)
    rt = times[:,2]-times[:,1]
    get = times[:,3]-times[:,2]
    ok = np.isfinite(times).all(axis=1) & (rt>=0) & (rt<=1000) & (get>=0) & (get<=3000)
    return spk, [np.flatnonzero(ok & (fp==f)) for f in FPS], times


@dataclass
class Warp:
    triggers: np.ndarray
    edges: np.ndarray
    low: np.ndarray
    high: np.ndarray
    weight: np.ndarray


def warp_plan(events, fp, targets):
    """Index maps for one group of trials. Match warp_sdf.m's one-based bin scaling."""
    time = TIMES[fp]
    trg = events[:,1]
    real = events-trg[:,None]
    bounds = np.column_stack([real[:,0] + (time[0]-targets[0]), real,
                              real[:,-1] + (time[-1]-targets[-1])])
    target_bounds = np.r_[time[0], targets, time[-1]]
    start = np.floor(bounds[:,0].min()/BIN) * BIN
    end = np.ceil(bounds[:,-1].max()/BIN) * BIN
    grid = np.arange(start,end+BIN,BIN)
    pad = len(KERNEL)//2
    edges = np.arange(start-pad*BIN,end+(pad+2)*BIN,BIN)-BIN/2
    shape = (len(events), len(time))
    low, high = np.zeros(shape, np.int32), np.zeros(shape, np.int32)
    weight = np.full(shape,np.nan)
    for j in range(5):
        # Only the first segment includes its left boundary.
        side = "right" if j else "left"
        a = np.searchsorted(grid,bounds[:,j],side=side)
        b = np.searchsorted(grid,bounds[:,j+1],side="right")
        left = np.searchsorted(time,target_bounds[j],side=side)
        right = np.searchsorted(time,target_bounds[j+1],side="right")
        n = right-left
        if n < 2:
            continue
        valid = np.flatnonzero(b-a>=2)
        size = (b-a)[valid,None]
        w = (size/n)*np.arange(1,n+1)
        w[:,0],w[:,-1] = 1,size[:,0]
        base = a[valid,None] + pad - 1
        low[valid,left:right] = base+np.maximum(1,np.floor(w))
        high[valid,left:right] = base+np.minimum(size,np.ceil(w))
        weight[valid,left:right] = w-np.floor(w)
    return Warp(trg, edges, low, high, weight)


def mean_sdf(spikes, plan):
    """Bin in physical time, smooth each trial separately, then warp and average."""
    triggers, edges = plan.triggers, plan.edges
    start = spikes.searchsorted(triggers+edges[0])
    end = spikes.searchsorted(triggers+edges[-1])
    counts = np.zeros((len(triggers),len(edges)-1))
    for i, (lo,hi) in enumerate(zip(start,end)):
        rel = spikes[lo:hi]-triggers[i]
        # histcounts has left-closed bins and includes the final right edge.
        idx = edges.searchsorted(rel, side="right")-1
        idx[rel==edges[-1]] -= 1
        counts[i] = np.bincount(idx[(idx>=0)&(idx<counts.shape[1])], minlength=counts.shape[1])
    sdf = convolve1d(counts*(1000/BIN), KERNEL, axis=1, mode="constant")
    low = np.take_along_axis(sdf,plan.low,axis=1)
    high = np.take_along_axis(sdf,plan.high,axis=1)
    warped = (1-plan.weight)*low + plan.weight*high
    return np.nanmean(warped,axis=0).astype(np.float32)


def session_rates(task):
    data, ids, plan, refs = task
    valid, ranking, held, long, audit = plan
    arrays = [np.empty((len(ids),len(TIMES[f])),np.float32) for f in (750,750,1500)]
    reference = None
    for i, uid in enumerate(ids):
        spk, (short, full), events = unit_data(data/"SDFs"/(uid+".mat"))
        require(np.array_equal(short,valid) and np.array_equal(full,long),"Trial selection differs for "+uid)
        times = events[np.r_[short,full]]
        if reference is None:
            require(np.allclose(times,audit,rtol=0,atol=1e-6),"Event times differ from Step 6 for "+uid)
            reference = times
            durations = [np.median(np.diff(events[rows,1:],axis=1),axis=0) for rows in (short,full)]
            warps = [warp_plan(events[rows],fp,refs[fp]) if len(rows) else None
                     for fp,rows in zip((750,750,1500),(ranking,held,full))]
        else:
            require(np.array_equal(times,reference),"Session events changed for "+uid)
        for result,warp in zip(arrays,warps):
            result[i] = mean_sdf(spk,warp) if warp else np.nan
    return arrays, np.ravel(durations), [len(x) for x in (valid,ranking,held,long)]


def rebuild(table, plan, refs, data=DATA, workers=4):
    """One task per rat/session. Reuse the same random split for every unit in it."""
    keys = table.RatName+"|"+table.SessionName
    groups = table.groupby(keys, sort=False).indices
    tasks = [(data,table.UnitID.iloc[idx].tolist(),plan[key],refs) for key,idx in groups.items()]
    results = {k:np.empty((len(table),len(TIMES[fp])),np.float32)
               for k,fp in zip(RATES,(750,750,1500))}
    medians = np.empty((len(table),4))
    counts = np.empty((len(table),4),int)
    pool = ProcessPoolExecutor(max_workers=workers) if workers>1 else None
    try:
        batches = (pool.map if pool else map)(session_rates,tasks)
        for n,(idx,(arrays,med,count)) in enumerate(zip(groups.values(),batches),1):
            for k,a in zip(RATES,arrays):
                results[k][idx] = a
            medians[idx],counts[idx] = med,count
            if n%20==0 or n==len(tasks):
                print(f"Computed {n}/{len(tasks)} sessions",flush=True)
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    return dict(results,medians=medians,counts=counts)


def peak70(training):
    """Last upward 70% crossing leading to the first global maximum, with Step 6 edge handling."""
    t = TIMES[750]
    peak = np.full(len(training), np.nan)
    rise = peak.copy()
    threshold = peak.copy()
    for i,row in enumerate(training):
        candidates = np.flatnonzero(np.isfinite(row) & (t>=-1000) & (t<=3000))
        if not len(candidates):
            continue
        k = candidates[np.argmax(row[candidates])]
        peak[i] = t[k]
        if row[k] <= 0:
            continue
        h = threshold[i] = .70 * row[k]
        a,b = row[:k],row[1:k+1]
        cross = np.flatnonzero(np.isfinite(a) & np.isfinite(b) & (a<h) & (b>=h))
        if cross.size:
            j = cross[-1]
            rise[i] = t[j] + BIN * ((h-row[j]) / (row[j+1]-row[j]))
        elif np.isfinite(row[0]) and row[0]>=h:
            rise[i] = t[0]
    return peak, rise, threshold


def rank_normalize(raw):
    # Step 6 stores means in single precision before doing these operations in double.
    training = raw[RATES[0]].astype(float)
    center = np.nanmean(training,axis=1)
    spread = np.nanmax(training,axis=1)-np.nanmin(training,axis=1)
    denom = spread+5.
    peak,rise,h = peak70(training)
    good = np.isfinite(rise) & (raw["counts"][:,1:]>0).all(axis=1)
    idx = np.flatnonzero(good)
    order = idx[np.argsort(rise[idx],kind="stable")]
    norm = {k:((raw[k].astype(float)-center[:,None])/denom[:,None]).astype(np.float32) for k in RATES}
    return dict(**norm,CenterHz=center,RangeHz=spread,DenominatorHz=denom,
                RankingPeakTimeMs=peak,RankingPeak70RiseTimeMs=rise,RankingPeak70ThresholdHz=h,
                order=order, counts=raw["counts"], medians=raw["medians"])


def validate(table, raw, refs, data=DATA):
    """Check the entire independent reconstruction before allowing a subset."""
    z = rank_normalize(raw)
    errors = {}

    def check(label,actual,expected,tol=0):
        a,b = np.asarray(actual),np.asarray(expected)
        require(a.shape==b.shape,label+" shape mismatch")
        diff = np.abs(a.astype(float)-b.astype(float))
        errors[label] = float(np.nanmax(diff,initial=0.))
        require(np.allclose(a,b,rtol=0,atol=tol,equal_nan=True),
                f"{label} differs from MATLAB (max error {errors[label]:g})")

    check("trial_counts",raw["counts"],table[list(COUNTS)].to_numpy())
    check("session_medians_ms",raw["medians"],table[list(MEDIANS)].to_numpy(),1e-7)
    calculated = landmarks(raw["medians"])
    with h5py.File(data / "Population" / (PREFIX+"activity.mat"),"r") as mat:
        p = mat["population/phase_warped"]
        for fp in FPS:
            check(f"time_fp{fp}_ms", TIMES[fp],p[f"time_fp{fp}_ms"][()].ravel())
            check(f"landmarks_fp{fp}_ms",calculated[fp],refs[fp],1e-8)
        for k in RATES:
            check(k+"_mean_hz",raw[k],p[k+"_mean_hz"][()].T,1e-5)
            check(k+"_normalized",z[k],p[k+"_normalized"][()].T,1e-6)
        for k in ("CenterHz","RangeHz","DenominatorHz"):
            check(k,z[k],p["normalization"][k][()].ravel(),1e-9)
        for key,field in zip(("RankingPeakTimeMs","RankingPeak70RiseTimeMs","RankingPeak70ThresholdHz"),
                             ("ranking_peak_time_ms","ranking_peak70_rise_time_ms","ranking_peak70_threshold_hz")):
            check(key,z[key],p[field][()].ravel(),1e-7)
        check("sort_index",z["order"]+1,p["sort_index"][()].ravel())
        ranks = np.full(len(table),np.nan)
        ranks[z["order"]] = np.arange(1,len(z["order"])+1)
        check("heatmap_rank",ranks,table.HeatmapRank.to_numpy())
        check("heatmap_included",np.isfinite(ranks),p["heatmap_included"][()].ravel())
        for k in RATES[1:]:
            check("sorted_"+k,z[k][z["order"]],p["sorted_"+k+"_normalized"][()].T,1e-6)
    return z,errors


def source_key(table,data):
    """Invalidate the local Python result when code, selection, cache or SDF inputs change."""
    import hashlib
    h = hashlib.sha256(Path(__file__).read_bytes())
    files = [data/"Units_M2_SRT_selected.csv"]
    files.extend(data/"Population"/(PREFIX+suffix) for suffix in
                 ("activity.mat","trial_split.csv","unit_timing.csv"))
    files.extend(data/"SDFs"/(uid+".mat") for uid in table.UnitID)
    for file in files:
        stat = file.stat()
        h.update(f"{file.name}:{stat.st_size}:{stat.st_mtime_ns}\n".encode())
    return h.hexdigest()


def validated(cache, data=DATA, *, force=False, workers=4):
    """Return Python means only after whole-study validation. Never write to Data/."""
    from datetime import datetime, timezone
    import hashlib
    import json
    import tempfile
    cache = Path(cache)
    data = Path(data)
    require(not cache.resolve().is_relative_to(data.resolve()),"Choose a Python cache outside Data.")
    table = scope_table(data)
    sig = source_key(table,data)
    cache.mkdir(parents=True,exist_ok=True)
    arrays = cache/"python_step6.npz"
    report = cache/"validation.json"
    if not force and report.is_file() and arrays.is_file():
        info = json.loads(report.read_text())
        if info.get("inputs")==sig and info.get("arrays")==hashlib.sha256(arrays.read_bytes()).hexdigest():
            with np.load(arrays,allow_pickle=False) as f:
                z = dict(f)
            return table,z,{fp:z.pop("ref"+str(fp)) for fp in FPS},info
    draw,refs = plans(table,data)
    raw = rebuild(table,draw,refs,data,workers)
    z,errors = validate(table,raw,refs,data)
    require(source_key(table,data)==sig,"Source files changed during validation. Rerun.")
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        dest = Path(tmp)/arrays.name
        np.savez(dest,**z,**{"ref"+str(fp):v for fp,v in refs.items()})
        info = dict(validated_utc=datetime.now(timezone.utc).isoformat(), inputs=sig,
                    arrays=hashlib.sha256(dest.read_bytes()).hexdigest(), seed=SEED,
                    source=str(data/"Population"/(PREFIX+"activity.mat")),
                    units=len(table),sessions=len(draw),ranked=len(z["order"]),
                    omitted=table.UnitID[~table.index.isin(z["order"])].tolist(),
                    max_absolute_errors=errors)
        note = Path(tmp)/report.name
        note.write_text(json.dumps(info,indent=2,allow_nan=False)+"\n")
        dest.replace(arrays)
        note.replace(report)
    return table,z,refs,info
