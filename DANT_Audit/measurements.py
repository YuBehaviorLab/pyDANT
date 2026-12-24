"""Read-only measurements. All names and indices come from a validated local catalog."""
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
import sys
import threading
import json

HERE = Path(__file__).resolve().parent
BROWSER = HERE / "browser"
sys.path.insert(0, str(BROWSER))
from dant_audit_agent import DEFAULT, read_subjects
from sources import ROOT, au, pd, np
import history
from s01_unit_features import acg
from scipy.ndimage import gaussian_filter1d
from scipy.io import loadmat

LOCK = threading.RLock()
SDF = ROOT / "Results/Fig_M2Ephys_SRTST/Data/SDFs"
EVENTS = ["press", "trigger", "release"]
VERSION = "0.1"
number = history.clean


def correlation(x, y):
    x, y = np.ravel(x), np.ravel(y)
    if len(x) < 2 or np.std(x) == 0 or np.std(y) == 0:
        return None
    return number(np.corrcoef(x, y)[0, 1])


@lru_cache(1)
def panel_rows():
    # The legacy filename still says G. This is an annotation, never a predictor.
    data = SDF.parent / "ToneModulation_20261209"
    try:
        panel = pd.read_csv(data / "Step7c_Fig2G_rows.csv", usecols=["UnitID", "Fig2GRow"])
        status = pd.read_csv(data / "Step7b_ToneModulation_AllUnits.csv", usecols=["UnitID", "Result"])
        if (not panel.UnitID.is_unique or not panel.Fig2GRow.is_unique or
                set(panel.UnitID) != set(status.loc[status.Result.eq("Positive"), "UnitID"])):
            return None
        return {row.UnitID: int(row.Fig2GRow) for row in panel.itertuples()}
    except (OSError, ValueError, TypeError, KeyError):
        return None


@lru_cache(2)
def waves(r):
    with np.load(r.folder / "waves.npz", allow_pickle=False) as f:
        if not np.array_equal(f["unit"], r.names):
            raise ValueError("Waveform names differ from this catalog.")
        w = f["waves"]
        return f["contacts"], w, np.ptp(w, axis=-1) ** 2


@lru_cache(2)
def trials(r):
    return au.psth_input(DEFAULT.parent, r.name)


@lru_cache(16)
def spikes(r, i):
    name = r.names[i]
    idx = r.spike_index.loc[name]
    if idx.NumSpikes != r.units[i]["spikes"]:
        raise ValueError("Spike count differs from catalog.")
    st = np.memmap(DEFAULT.parent / "SpikeTimes.bin", mode="r", dtype="<f8")
    return au.read_spikes(SimpleNamespace(UnitName=name, **idx.to_dict()), st)


@lru_cache(32)
def acg_and_isi(r, i):
    st = spikes(r, i)
    isi = np.diff(st)
    return acg(st), {label: number(np.mean(isi < ms)) if len(isi) else None
                     for ms, label in [(1, "under_1ms"), (2, "under_2ms"), (6, "under_6ms")]}


@lru_cache(1)
def poke_sources():
    return pd.read_csv(SDF / "SRT_SDF_manifest.csv", usecols=["RatName", "SessionName", "PokeTimeSource"],
                       dtype=str).drop_duplicates()


@lru_cache(16)
def poke_events(r, i):
    """Use only documented direct PokeOnset trials. Never alias reward-valve time."""
    u = r.units[i]
    try:
        table = poke_sources()
        source = set(table.loc[(table.RatName == r.name) &
                               (table.SessionName == u["date"]), "PokeTimeSource"])
        if source != {"PokeOnset"}:
            return {}, "Valve timing only" if source == {"ValveOnsetFallback"} else "No verified port marker"
        s = loadmat(SDF / (u["name"] + ".mat"), simplify_cells=True, variable_names=["s"])["s"]
        if str(s["unit_id"]) != u["name"]:
            return {}, "SDF unit mismatch"
        events = {}
        for t in s["sdfs_trials"]:
            if t["outcome"] != "Correct":
                continue
            press, release, poke = [t[k]["event_time"] for k in ("press", "release", "poke")]
            if np.isscalar(poke) and np.isfinite(poke) and poke > release:
                events[round(float(press), 3)] = (float(release), float(poke))
        return events, "PokeOnset"
    except (OSError, KeyError, ValueError, TypeError, NotImplementedError, IndexError):
        return {}, "Direct port timing unavailable"


@lru_cache(12)
def curves(r, i):
    name = r.names[i]
    frame = r.spike_index.loc[[name]].reset_index()
    ev = trials(r).get(r.units[i]["date"], {})
    return au.psth_for_session(frame, ev, np.memmap(DEFAULT.parent / "SpikeTimes.bin", mode="r", dtype="<f8"))


def port_curve(r, i, events):
    lookup, label = poke_events(r, i)
    ports = []
    for press, _, release in events:
        row = lookup.get(round(float(press), 3))
        if row and abs(row[0] - release) < .01:
            ports.append(row[1])
    if len(ports) < au.MIN_TRIALS:
        return None, len(ports), label
    counts = np.diff(np.searchsorted(spikes(r, i), np.array(ports)[:, None] + au.EDGES))
    return gaussian_filter1d(counts.mean(0) * 100, 2.5), len(ports), label


def response(x):
    """Descriptive extrema in the displayed window, with no significance claim."""
    baseline = x[au.MID < 0].mean()
    post = x[au.MID > 0]
    idx = np.argmax(np.abs(post - baseline))
    return dict(pre_Hz=number(baseline), largest_change_Hz=number(post[idx] - baseline),
                at_ms=int(au.MID[au.MID > 0][idx]))


def activity(r, i, j):
    left, right = curves(r, i), curves(r, j)
    blocks = []
    for key in sorted(left.keys() & right.keys(), key=lambda k: (k[3], str(k))):
        ev = [trials(r)[r.units[x]["date"]][key] for x in (i, j)]
        rt = [[round(float(n), 1) for n in np.percentile(v[:, 2] - v[:, 1], [25, 50, 75])] for v in ev]
        x, y = left[key][0][0], right[key][0][0]
        rates = dict(zip(EVENTS, zip(x, y)))
        p, q = [port_curve(r, k, e) for k, e in zip((i, j), ev)]
        if p[0] is not None and q[0] is not None:
            rates["poke"] = p[0], q[0]
        blocks.append(dict(fp_ms=key[3], task=key[0], family=key[1], cue=key[2],
                           extra_tone=[key[4], key[5]], n=[len(e) for e in ev], rt_quartiles_ms=rt,
                           r={k: correlation(*v) for k, v in rates.items()},
                           split_half_r=[[number(z) for z in w[key][2][0]] for w in (left, right)],
                           responses={k: [response(z) for z in v] for k, v in rates.items()},
                           port_source=[p[2], q[2]], port_trials=[p[1], q[1]]))
    (x, isi_x), (y, isi_y) = [acg_and_isi(r, n) for n in (i, j)]
    return dict(conditions=blocks, acg_r=correlation(x, y), acg_0_30ms_r=correlation(x[:30], y[:30]),
                acg_30_300ms_r=correlation(x[30:], y[30:]), isi_fractions=[isi_x, isi_y],
                note="Press, trigger and release use the matched screen. Poke, extrema and RT are descriptive only."
                if blocks else "No shared qualifying cued conditions. Check the screen source before interpreting PSTH r.")


def waveform(r, i, j, variant):
    updated = getattr(r, "window_model", None)
    if updated:
        data=updated.windows.describe(i,j,raw=bool(variant))
        frames=[{(x,y):np.asarray(v) for x,y,v in rows} for rows in data['sites']]
        common=sorted(frames[0].keys() & frames[1].keys())
        peaks=[max(d.values(),key=np.ptp) if d else None for d in frames]
        def width(trace):
            if trace is None or np.argmin(trace)==len(trace)-1:
                return None
            return number(trace[np.argmin(trace):].argmax()/30.)
        return dict(shared=len(common),energy_fraction=data["energy"],r=data["w"],lag_samples=data["shiftB"],
                    window_r=[data["a"],data["b"]], paired_sites=data["counts"], unaligned_r=data["zeroR"],
                    footprint_r=correlation(*[[np.ptp(f[k]) for k in common] for f in frames]) if len(common)>=4 else None,
                    peak_to_peak_uV=[number(np.ptp(v)) if v is not None else None for v in peaks],
                    trough_to_peak_ms=[width(v) for v in peaks])
    ids, w, energy = waves(r)
    a, b = ids[[i, j], variant]
    sites, ix, iy = np.intersect1d(a, b, return_indices=True)
    x, y = w[i, variant, ix], w[j, variant, iy]
    sl = slice(variant, variant + 1)
    score = au.waveform_score(np.array([i]), np.array([j]), ids[:, sl], w[:, sl], energy[:, sl])[0]
    pp = np.sqrt(energy[[i, j], variant])
    fracs = [number((v[t]**2).sum() / (v**2).sum()) if np.max(v) else None
             for v, t in zip(pp, [ix, iy])]
    def width(trace):
        trough = np.argmin(trace)
        return number(trace[trough:].argmax() / 30.) if trough < len(trace)-1 else None
    ts = [width(w[k, variant, p.argmax()]) for k, p in zip((i, j), pp)]
    return dict(shared=len(sites), energy_fraction=fracs, r=number(score[0]), lag_samples=number(score[1]),
                unaligned_r=correlation(x[:, 2:-2], y[:, 2:-2]) if np.isfinite(score[0]) else None,
                footprint_r=correlation(np.ptp(x, axis=1), np.ptp(y, axis=1)) if len(sites) >= 4 else None,
                peak_to_peak_uV=[number(max(z)) for z in pp], trough_to_peak_ms=ts)


def distance(r, i, j, mode=0):
    return float(np.linalg.norm(np.subtract(r.units[i]["xy"][mode], r.units[j]["xy"][mode])))


def local_motion(r, i, j):
    """Descriptive comparison with nearby DANT continuations, relative to the first recording."""
    a, b = r.units[i], r.units[j]
    v = {r.tracks[k]: k for k in r.catalog["sessions"][b["date"]]["ids"]}
    shifts = []
    for k in r.catalog["sessions"][a["date"]]["ids"]:
        u = r.units[k]
        if u["track"] in (a["track"], b["track"]) or u["shank"] != a["shank"]:
            continue
        if u["track"] in v and distance(r, k, i) < 100:
            shifts.append(r.units[v[u["track"]]]["xy"][1][1] - u["xy"][1][1])
    return dict(raw_dy_um=number(b["xy"][1][1] - a["xy"][1][1]),
                drift_delta_um=number(b["drift"] - a["drift"]), nearby_tracks_100um=len(shifts),
                nearby_raw_dy_quartiles_um=[number(x) for x in np.percentile(shifts, [25, 50, 75])] if shifts else None)


def describe(r, i):
    u = r.units[i]
    s = r.catalog["sessions"][u["date"]]
    return dict(unit=u["name"], track=u["track"], cluster=u["cluster"], shank=u["shank"],
                sessions=len(r.days[u["track"]]), spikes=u["spikes"], mean_Hz=number(u["hz"]),
                motion_um=number(u["drift"]), task=s["task"], stage=s["stage"])


def pair(r, i, j):
    x, y = r.units[i], r.units[j]
    screen = r.pair(dict(a=i, b=j))
    screen.pop("chain", None)  # This field always uses the default graph. See tracks() for active controls.
    same_shank = x["shank"] == y["shank"]
    data = dict(units=[describe(r, i), describe(r, j)], screen=screen, same_shank=same_shank,
                raw_distance_um=number(distance(r, i, j, 1)), motion_source="inferred" if r.meta["inferred"] else "saved DANT")
    if same_shank:
        data.update(corrected=waveform(r, i, j, 0), raw=waveform(r, i, j, 1))
        if x["date"] != y["date"]:
            data["motion"] = local_motion(r, i, j)
    return data


@lru_cache(4)
def adjacent(r, first, last):
    file = r.folder / "data" / f"pairs_{first}_{last}.js"
    return json.loads(file.read_text().split("=", 1)[1].strip().rstrip(";"))


def rank(r, i, j, radius):
    """Rank both DANT-linked and unlinked alternatives without changing any screen."""
    a, b = r.units[i], r.units[j]
    days = sorted(r.catalog["sessions"])
    gap = abs(days.index(a["date"]) - days.index(b["date"]))
    if not gap:
        return {"reason": "Same session. No cross-session rank.", "top": []}
    rows = []
    updated=getattr(r,"window_model",None)
    if gap == 1 and not updated:
        for x, y, score, d, wf, psth, *_ in adjacent(r, *sorted([a["date"], b["date"]])):
            if i in (x, y) and d < radius:
                rows.append((y if i == x else x, score, d, wf, psth))
    else:
        keys = [k for k in r.catalog["sessions"][b["date"]]["ids"]
                if r.units[k]["shank"] == a["shank"] and distance(r, i, k) < radius]
        if keys:
            if updated:
                corr=updated.windows.correlations(np.full(len(keys),i),np.asarray(keys))
                wf=np.max(corr,axis=1)
            else:
                ids, w, energy = waves(r)
                wf = au.waveform_score(np.full(len(keys), i), np.asarray(keys),
                                   ids[:, :1], w[:, :1], energy[:, :1])[:, 0]
            for k, value in zip(keys, wf):
                p = None
                if np.isfinite(value):
                    corr = au.combined_psth(curves(r, i), curves(r, k), np.array([0]), np.array([0]))[0, 0]
                    p = float(corr) if np.isfinite(corr) else None
                s = .65 * value + .35 * p if p is not None else None
                rows.append((k, s, distance(r, i, k), number(value), p))
    valid = [v for v in rows if v[1] is not None]
    by_wave = [v for v in rows if v[3] is not None]
    use = valid or by_wave
    col = 1 if valid else 3
    order = sorted(use, key=lambda x: (-x[col], x[2], x[0]))
    def item(row):
        k, s, d, wf, p = row
        tr = r.units[k]["track"]
        return dict(unit=r.names[k], track=tr, dist_um=number(d), wf_r=number(wf) if wf is not None else None,
                    psth_r=number(p) if p is not None else None, weighted=number(s) if s is not None else None,
                    same_track=a["track"] == tr,
                    overlap=sorted(r.days[a["track"]] & r.days[tr]) if a["track"] != tr else [])
    rank_j = next((1 + sum(1 for z in order if z[col] > row[col]) for row in order if row[0] == j), None)
    return dict(nearby=len(rows), ranked=len(order), selected_rank=rank_j, gap=gap,
                criterion="0.65 waveform + 0.35 matched PSTH" if valid else "waveform only",
                waveform_best=item(max(by_wave, key=lambda z: z[3])) if by_wave else None,
                top=[item(z) for z in order[:4]])


def tracks(r, i, j, settings, reviews):
    a, b = r.tracks[i], r.tracks[j]
    # Scope affects which rows the browser shows after graph construction. Inspect the complete graph.
    graph = r.analyze(dict(settings, scope="all", seed=i, reviews=reviews))
    group = next((g for g in graph["chains"].values() if a in g["tracks"] and b in g["tracks"]), None)
    direct = next((row for row in graph["rows"] if {row["x"], row["y"]} == {a, b}), None)
    def link(e):
        return dict(a=r.names[e["a"]], b=r.names[e["b"]], state=e["state"], hits=e["hits"],
                    q_plus_one=e["q"], source=e["source"], score=e["score"],
                    conflict=[r.names[k] for k in e["conflict"]] if e["conflict"] else [])
    links = [link(e) for e in graph["rows"] if group and e["x"] in group["tracks"]
             and e["y"] in group["tracks"] and e["state"] == "suggested"]
    return dict(original_tracks={str(t): [r.names[k] for k in r.members[t]] for t in sorted({a, b})},
                joined=group, representative=link(direct) if direct else None, joins=links,
                conflicts=[link(e) for e in graph["rows"] if e["state"] == "overlap"
                           and {a, b}.intersection((e["x"], e["y"]))][:5])


def fixed_history(r, i, j):
    """Read full sessions using the existing ten-site code, returning only scalar measurements."""
    out = []
    for raw in [False, True]:
        mat = history.compute(r, dict(ref=i, tracks=[int(r.tracks[j])], raw=raw))
        for pos, row in enumerate(mat["rows"]):
            if not raw:
                out.append(dict(unit=r.names[row["id"]], track=int(r.tracks[row["id"]]),
                                shift_um=row["shift"], corrected_r=row["r"], corrected_sites=row["shared"],
                                session_overlap=row["conflict"]))
            else:
                out[pos].update(raw_r=row["r"], raw_sites=row["shared"])
    return dict(reference=r.names[i], no_lag=True, sites=10, rows=out)
