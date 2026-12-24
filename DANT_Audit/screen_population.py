"""Create a fresh, pre-review inventory. Never reads browser decisions or applies exclusions."""
import argparse
import csv
import json
from pathlib import Path
from collections import Counter
from urllib.parse import urlencode

from server import DEFAULT, HERE, ROOT, read_subjects, Store, digest
import population


def write_table(path, rows):
    with path.open('x', encoding='utf-8', newline='') as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def inventory(folder, root=HERE / 'results', port=8768, runs=None):
    data = ROOT / 'Results/Fig_M2Ephys_SRTST/Data'
    table = population.manifest(data)
    selected = {r['name']: r for r in table['rows']}
    rats, bad = read_subjects(DEFAULT)
    store = Store(rats, bad, root=root)
    sources, included, details, counts = {}, [], [], []
    names = sorted({r['rat'] for r in selected.values()})
    for name in names:
        reps = [r for r in selected.values() if r['rat'] == name]
        row = dict(Rat=name, Selected=len(reps), Sessions=len({r['session'] for r in reps}),
                   Run='', Full='', Direct='', Quick='', OtherDates='', DirectWithTrackOverlap='',
                   DirectWithGaps='', UniqueRecordingsInDirect='', UniqueRecordingsQuick='', DirectTies='')
        counts.append(row)
        if name not in rats:
            print(name, len(reps), 'outside prepared catalogs')
            continue
        rat = rats[name]
        run = runs[name] if runs else store.status(rat)['runs'][0]['run']
        path, meta = store.read(rat, run)
        for f, (size, h) in meta['files'].items():
            if (path/f).stat().st_size != size or digest(path/f) != h:
                raise ValueError('Check '+str(path/f))
        rows = population.read(path/'candidates.csv')
        view = population.review_sets(rat, rows, data)
        picks = view['picks']
        sources[name] = dict(run=run, summary_sha256=digest(path/'summary.json'),
                             scores_sha256=meta['files']['scores.npy'][1],
                             pairs_sha256=meta['files']['candidates.csv'][1],
                             sessions=meta['sessions'], date_pairs=meta['all_dates'])
        quick = set(picks['quick'])
        direct = []
        for i in picks['population']:
            v = rows[i-1]
            left, right = (selected[v['Unit'+k]] for k in 'AB')
            assert left['rat'] == right['rat'] == name and left['session'] != right['session']
            assert i not in quick or (v['PSTH_source']=='matched' and v['Rule']=='True' and float(v['q_plus']) < .05)
            u = dict(Rat=name, Run=run, PairNumber=i, Quick=int(i in quick), **v)
            for k, item in zip('AB', (left,right)):
                for label, field in [('Step4Row','row'),('Cluster','cluster'),('Correct750','fp750'),
                                     ('Correct1500','fp1500'),('CorrectTotal','total'),('Heatmap','heat'),('ToneResult','tone')]:
                    u[label+k] = item[field]
                u['TrackSize'+k] = sum(1 for x in rat.units if x['track'] == int(v['Track'+k]))
            u['DefaultIfSame'] = ('Choose' if left['total']==right['total'] else
                                  'A' if left['total']>right['total'] else 'B')
            u['Inspect'] = ('http://127.0.0.1:'+str(port)+'/r/'+name+'/?'+
                            urlencode(dict(scan=run, scope='quick' if i in quick else 'population'))+
                            '#'+v['UnitA']+'~'+v['UnitB'])
            direct.append(u)
        row.update(Run=run, Full=len(rows), Direct=len(direct), Quick=len(quick), OtherDates=len(picks['indirect']),
                   DirectWithTrackOverlap=sum(v['Coexist']=='True' for v in direct),
                   DirectWithGaps=sum(int(v['Intervening'])>0 for v in direct),
                   UniqueRecordingsInDirect=len({v['Unit'+k] for v in direct for k in 'AB'}),
                   UniqueRecordingsQuick=len({v['Unit'+k] for v in direct if v['Quick'] for k in 'AB'}),
                   DirectTies=sum(v['DefaultIfSame']=='Choose' for v in direct))
        print(row)
        details.extend(direct)
        included.extend(reps)
    assert len(details)==len({tuple(sorted([r['UnitA'],r['UnitB']])) for r in details})
    assert len(selected)==sum(row['Selected'] for row in counts)
    info = dict(selection_sha256=table['token'], selection=digest(data/population.FILES[0]),
                reviewed_behavior=digest(ROOT/'m2_paper_project/ms_data/Behavior_reviewed.csv'),
                sessions=table['sessions'], selected=len(selected), cataloged=len(included),
                plotted=sum(x['heat'] is not None for x in selected.values()),
                outcomes=Counter(x['tone'] for x in selected.values()), sources=sources, warnings=table['warnings'])
    print({k:sum(r[k] or 0 for r in counts) for k in counts[0] if k not in ('Rat','Run')})
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    write_table(folder/'selected_pairs.csv', details)
    write_table(folder/'quick_scan.csv', [v for v in details if v['Quick']])
    write_table(folder/'by_rat.csv', counts)
    (folder/'inputs.json').write_text(json.dumps(info, indent=2)+'\n', encoding='utf-8')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--out', type=Path, required=True, help='A new output folder')
    cli.add_argument('--runs-from', type=Path, help='Use exact saved runs in a previous inputs.json')
    cli.add_argument('--port', type=int, default=8768, help='Port for local pair links')
    args = cli.parse_args()
    pinned = None
    if args.runs_from:
        previous = json.loads(args.runs_from.read_text())
        pinned = {k:v['run'] for k,v in previous['sources'].items()}
    inventory(args.out, port=args.port, runs=pinned)
