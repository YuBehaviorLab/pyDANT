"""Join the saved all-session screen to the actual M2 SRT representatives, read only."""
import csv
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

FILES = ('Units_M2_SRT_selected.csv', 'Units_M2_SRT_all_rows.csv',
         'M2_SRT_putative_cell_types.csv', 'ToneModulation_20261209/Step7a_units.csv',
         'ToneModulation_20261209/Step7a_test.csv', 'Population/Step6_SRT_population_units.csv',
         'Population/Step6_SRT_population_unit_timing.csv', 'Population/Step6_SRT_population_activity.mat',
         '../2_figure/PopulationActivity/Step6a_Manuscript/Step6a_Trigger_strip_rows.csv',
         'ToneModulation_20261209/Step7b_ToneModulation_AllUnits.csv',
         'ToneModulation_20261209/Step7c_Fig2G_rows.csv')


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def signature(data):
    def info(p):
        try:
            s = p.stat()
            return s.st_size, s.st_mtime_ns
        except OSError:
            return None
    return tuple(info(data / f) for f in FILES)


def heatmap(data, ids):
    # Step6a uses the stored sort_index, not PopulationRow, for both FPs.
    import h5py
    units, timing = [read(data / f) for f in FILES[5:7]]
    strip = read(data / FILES[8])
    require(len(units) == len(timing) == len(ids) and
            {u['UnitName']: int(u['ClusterID']) for u in units} == ids and
            {u['UnitID']: int(u['ClusterID']) for u in timing} == ids,
            'Step 6 differs from Step 4.')
    byrow = {int(u['PopulationRow']): u for u in timing}
    with h5py.File(data / FILES[7], 'r') as f:
        pw = f['population/phase_warped']
        order = pw['sort_index'][()].ravel().tolist()
        for key in ['sorted_fp750_heldout_normalized', 'sorted_fp1500_all_normalized']:
            require(pw[key].shape[-1] == len(order), 'Step 6 heatmap dimensions differ.')
    require(len(byrow) == len(ids) and len(order) == len(strip) == len(set(order)) and
            set(order) == {i for i, row in byrow.items() if row['HeatmapIncluded'] == '1'},
            'Step 6a heatmap inclusion differs.')
    ranks = {}
    for k, (i, plotted) in enumerate(zip(order, strip), 1):
        u = byrow[i]
        require(int(u['HeatmapRank']) == int(plotted['HeatmapRank']) == k and
                u['UnitID'] == plotted['UnitID'] == units[int(i)-1]['UnitName'], 'Step 6a row mismatch.')
        ranks[u['UnitID']] = k
    return ranks


@lru_cache(3)
def registry(data, stamp):
    # Step 4 is the approved representative selection. Step 7a reads the
    # cell-type table. Validate identities before using any Step 7 label.
    selected, eligible, cells, extracted, tests = [read(data / f) for f in FILES[:5]]
    ids = {u['UnitID']: int(u['ClusterID']) for u in selected}
    require(len(selected) == len(ids) == len(set(ids.values())) > 0 and
            len(eligible) == len({u['UnitID'] for u in eligible}) and
            {int(u['ClusterID']) for u in eligible} == set(ids.values()) and
            {u['UnitID']: int(u['ClusterID']) for u in eligible if u['Selected'].lower() in ('1','true')} == ids,
            'Step 4 must have one selected representative per cluster. Check both selection tables.')
    for rows in (cells, extracted, tests):
        require(len(rows) == len(ids) and {r['UnitID'] for r in rows} == set(ids),
                'Step 7a input or results differ from the Step 4 selection. Check the population files.')
    units = []
    outcomes = {r['UnitID']: r['Result'] for r in tests}
    lookup = {r['UnitID']: (r['Rat'], r['Session']) for r in extracted}
    for n, (name, cluster) in enumerate(ids.items(), 1):
        rat, session = lookup[name]
        require(name.startswith(rat+'_'+session+'_'), 'Check the Step 7a recording IDs.')
        units.append(dict(UnitName=name, ClusterID=cluster, RatName=rat, SessionName=session, selection=n))
    require(all((r['Rat'],r['Session']) == lookup[r['UnitID']] for r in tests), 'Step 7a session mismatch.')
    ranks, panel, warnings = None, None, []
    try:
        ranks = heatmap(data, ids)
    except (OSError, KeyError, TypeError, ValueError, IndexError, csv.Error):
        warnings.append('Step 6a ranks unavailable or inconsistent.')
    try:
        status, rows = [read(data / f) for f in FILES[9:]]
        labels = {r['UnitID']: int(r['Fig2GRow']) for r in rows}
        require(len(status) == len(ids) and {r['UnitID']:r['Result'] for r in status} == outcomes and
                set(labels) == {k for k, value in outcomes.items() if value == 'Positive'} and
                len(labels) == len(rows) == len(set(labels.values())), 'Check population labels.')
        panel = labels
    except (OSError, KeyError, TypeError, ValueError, csv.Error):
        warnings.append('Fig. 2E rows unavailable or inconsistent.')
    require(signature(data) == stamp, 'Population files changed while reading. Reload the list.')
    return units, ranks, panel, outcomes, warnings


def review_sets(rat, evidence, data):
    """Keep run order and scores. Never transfer votes or include model input."""
    data = Path(data)
    units, ranks, panel, outcomes, warnings = registry(data, signature(data))
    reps = {}
    for row in units:
        if row['RatName'] != rat.name:
            continue
        name = row['UnitName']
        require(name in rat.byname, 'A selected recording is missing from this catalog.')
        unit = rat.units[rat.byname[name]]
        t = unit['track']
        require(t not in reps and int(row['ClusterID']) == unit['cluster'] and row['SessionName'] == unit['date'],
                'Check the rat, session, ClusterID and DANT assignments against Step 4.')
        reps[t] = dict(name=name, row=row['selection'], heat=(ranks or {}).get(name),
                       fig=(panel or {}).get(name), result=outcomes[name], cluster=unit['cluster'])
    require(reps, 'No selected SRT representatives for this rat.')
    picks = dict(population=[], quick=[], figure=[], indirect=[])
    alternatives = defaultdict(list)
    exact = set()
    for n, row in enumerate(evidence, 1):
        a, b = int(row['TrackA']), int(row['TrackB'])
        require(a != b and all(rat.units[rat.byname[row['Unit'+side]]]['track'] == t
                               for side, t in [('A', a), ('B', b)]),
                'Saved screen IDs differ from the current catalog.')
        if a not in reps or b not in reps:
            continue
        key = tuple(sorted((a, b)))
        alternatives[key].append(n)
        if (row['UnitA'], row['UnitB']) != (reps[a]['name'], reps[b]['name']):
            continue
        require(key not in exact, 'Duplicate representative pair in saved screen.')
        exact.add(key)
        picks['population'].append(n)
        if row['Rule'] == 'True' and row['q_plus'] and float(row['q_plus']) < .05:
            picks['quick'].append(n)
        if reps[a]['fig'] is not None and reps[b]['fig'] is not None:
            picks['figure'].append(n)
    # The first flagged row in saved order is an example from other days.
    # Never ascribe these numbers to a representative pair that did not pass.
    picks['indirect'] = [ns[0] for k, ns in alternatives.items() if k not in exact]
    return dict(reps=reps, picks=picks, figure_available=panel is not None, total=len(units),
                sessions=len({(r['RatName'],r['SessionName']) for r in units}), warnings=warnings,
                plotted=len(ranks or {}), tested=sum(v != 'Not tested' for v in outcomes.values()),
                panel_size=len(panel or {}), source=FILES[0], track_pairs=len(alternatives))


def snapshot(rat, evidence, data):
    try:
        return review_sets(rat, evidence, data)
    except (OSError, KeyError, TypeError, ValueError, csv.Error) as exc:
        return dict(error='Population selection unavailable. '+str(exc))


def manifest(data):
    """Browser-only exclusion ledger. Correct trials use the same two FPs as Step 4e."""
    behavior = data.parents[2] / 'm2_paper_project/ms_data/Behavior_reviewed.csv'
    comparison = data / 'Step4e_UnitSelection_FirstSRTBlock_compare.csv'
    def stamp():
        return signature(data), tuple((f.stat().st_size, f.stat().st_mtime_ns) for f in (behavior, comparison))
    before = stamp()
    result = _manifest(data, behavior, comparison, before)
    require(stamp() == before, 'Selection or behavior changed. Reload before voting.')
    return result


@lru_cache(2)
def _manifest(data, behavior, comparison, stamp):
    import hashlib
    import json
    units, ranks, panel, outcomes, warnings = registry(data, stamp[0])
    sessions = {(u['RatName'], u['SessionName']) for u in units}
    counts = defaultdict(lambda: [0, 0])
    with behavior.open(encoding='utf-8-sig', newline='') as stream:
        for trial in csv.DictReader(stream):
            session = (trial['RatName'], trial['SessionName'])
            if session in sessions and trial['Performance'] == 'Correct' and trial['FP'] in ('750', '1500'):
                counts[session][int(trial['FP'] == '1500')] += 1
    crosscheck = read(comparison)
    expected = {r['NewUnitID']: [int(r['NewNumCorrectFP750']), int(r['NewNumCorrectFP1500'])]
                for r in crosscheck}
    require(len(units) == len(expected) == len(crosscheck), 'Check the Step 4e trial-count table.')
    rows = []
    for u, original in zip(units, read(data / FILES[0])):
        name, rat, session = u['UnitName'], u['RatName'], u['SessionName']
        trials = counts.get((rat, session))
        require(name == original['UnitID'] and trials and expected.get(name) == trials,
                'Step 4e and reviewed correct trials differ for '+name+'.')
        rows.append(dict(name=name, rat=rat, session=session, cluster=u['ClusterID'],
                         fp750=trials[0], fp1500=trials[1], total=sum(trials), row=u['selection'],
                         heat=(ranks or {}).get(name), fig=(panel or {}).get(name), tone=outcomes[name],
                         original=original))
    require(len(rows) == len(units), 'Incomplete selection table.')
    identities = sorted((r['name'],r['cluster'],r['fp750'],r['fp1500']) for r in rows)
    token = hashlib.sha256(json.dumps(identities).encode('utf-8')).hexdigest()
    return dict(rows=rows, token=token, sessions=len(sessions), warnings=warnings)
