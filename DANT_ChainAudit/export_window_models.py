"""Fit the same held-out rat models as Chain Audit. Export scores for the duplicate audit."""
import argparse
import csv
import json
import tempfile
from pathlib import Path
from datetime import datetime
import numpy as np
from scipy.spatial import cKDTree
from features import Bank, choose_config
from model import Model, RADIUS
from sources import catalog
from waveform_windows import METHOD, digest, check
from rat_bayes import CUTS
from psth_guard import THRESHOLD

VERSION = "two-windows-38-psth-0.5-v1"


def fit(rat, group, config, tmp, audit, selection):
    title = rat+" · M2"
    bank = Bank(config,title,group,tmp)
    bank.extract(lambda _:None)
    check(bank.windows is not None and bank.metric=="Corrected XY","Prepare windows for "+rat)
    model = Model(bank,lambda _:None)
    folder = bank.windows.root
    # Save fold assignments by stable UnitID and identical ACG standardization for arbitrary pairs.
    with tempfile.TemporaryDirectory(dir=folder) as tmp_dir:
        tmp_dir = Path(tmp_dir)
        arr = tmp_dir/'folds.npz'
        np.savez(arr, names=np.array(bank.names), folds=model.fold, acg=model.z, xy=bank.xy)
        out=dict(version=VERSION, method=METHOD, threshold=THRESHOLD, radius=RADIUS, cuts=CUTS,
                 fit={str(a)+'-'+str(b):u for (a,b),u in model.models.items()}, training=model.training,
                 folds=digest(arr), library=digest(folder/'metadata.json'))
        index = tmp_dir/'model.json'
        index.write_text(json.dumps(out,allow_nan=False))
        if audit:
            export(audit, selection, bank, model, rat, tmp_dir, digest(index))
        for file in tmp_dir.iterdir():
            file.replace(folder / file.name)
    print(rat,model.training,len(model.models),'fits',flush=True)
    return dict(rat=rat, **model.training, folds=len(model.models))


def export(audit, selection, b, model, rat, target, model_id):
    """Keep historic candidate IDs. Evaluate all nearby Step 4 pairs, including previously unscored ones."""
    pinned = audit/'results/rat_bayes_20261216/models.json'
    ref = json.loads(pinned.read_text())['rats'][rat]
    source = audit/'results'/rat/ref['run']/'candidates.csv'
    with source.open(encoding='utf-8-sig') as f:
        candidates = list(csv.DictReader(f))
    with selection.open(encoding='utf-8-sig') as f:
        selected = [b.index[r['UnitID']] for r in csv.DictReader(f) if r['UnitID'] in b.index]
    check(len(selected)==ref['stats']['selected'] and len(set(selected))==len(selected),'Selection changed')
    direct = {(v['a'],v['b']):v for v in ref['edges'] if v['number']}
    check(len(direct)==ref['stats']['direct'],'Incomplete saved population screen')
    pairs=[(b.index[v['UnitA']],b.index[v['UnitB']]) for v in candidates]
    around=set()
    for u,v in cKDTree(b.xy[selected]).query_pairs(RADIUS):
        i,j=sorted((selected[u],selected[v]),key=lambda k:b.date[k])
        if b.shank[i]==b.shank[j] and b.date[i]!=b.date[j] and b.tracks[i]!=b.tracks[j]:
            around.add((i,j))
    model.prime(pairs+list(around))
    rows = []
    for i,j in pairs:
        p=model.pair(i,j)
        rows.append([p['w'],p['r'],p['d'],p['p']])
    edges=[]
    for i,j in sorted(around | {(b.index[a],b.index[c]) for a,c in direct}):
        a,c=b.names[i],b.names[j]
        old=direct.get((a,c))
        p=model.pair(i,j)
        w,r,d,prob=p['w'],p['r'],p['d'],p['p']
        hard=None not in (w,r,d) and w>.9 and r>.9 and d<25
        if not (old or hard or (prob is not None and prob>.8)):
            continue
        if old:
            check(pairs[old['number']-1]==(i,j),'Wrong number')
            e=dict(old)
        else:
            da,dc=(datetime.strptime(b.days[b.date[k]][:8],'%Y%m%d') for k in (i,j))
            days=[set(b.date[model.original[b.tracks[k]]]) for k in (i,j)]
            e=dict(a=a,b=c,overlap=bool(days[0]&days[1]),number=None,quick=False,
                   trackA=int(b.alias[b.tracks[i]]), trackB=int(b.alias[b.tracks[j]]),
                   gap=int(b.date[j]-b.date[i]),days=(dc-da).days,psth=None,source='none',q=None)
        e.update(wf=w,acg=r,um=d,p=prob,hard=hard)
        edges.append(e)
    payload=dict(version=VERSION,model=model_id,original=digest(pinned),candidates=digest(source),
                 selection=digest(selection),run=ref['run'],edges=edges,screen=rows,training=model.training,
                 stats=dict(direct=len(direct),selected=len(selected),near=len(around)))
    (target/'screen.json').write_text(json.dumps(payload,allow_nan=False,separators=(',',':')))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--units',required=True,type=Path)
    p.add_argument('--cache',required=True,type=Path)
    p.add_argument('--audit',type=Path,help="Existing DANT_Audit with saved screens")
    p.add_argument('--selection',type=Path,help="Step 4 CSV for the saved study")
    p.add_argument('rats',nargs='+')
    args=p.parse_args()
    if bool(args.audit)!=bool(args.selection):
        p.error("Supply --audit and --selection together")
    cfg=choose_config(str(args.units),source='binary',reference=str(args.cache))
    groups=dict(catalog(args.units))
    with tempfile.TemporaryDirectory(prefix='rat-fit-') as temp:
        root=Path(temp)
        (root/'cache').mkdir()
        for p in (Path(__file__).resolve().parent/'runs/cache').glob('*.npz'):
            (root/'cache'/p.name).symlink_to(p.resolve())
        stats=[fit(rat,groups[rat+' · M2'],cfg,root,args.audit,args.selection) for rat in args.rats]
    with (args.cache/'training_38.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=stats[0].keys())
        writer.writeheader()
        writer.writerows(stats)


if __name__=='__main__':
    main()
