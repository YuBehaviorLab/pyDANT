"""Train the per-rat models and make a reproducible pre-review inventory.
Never reads browser decisions. Never changes experimental files or existing runs.
"""
import argparse
import json
from datetime import datetime
from pathlib import Path
import warnings
import numpy as np
import pandas as pd
from scipy.spatial import cKDTree
from server import DEFAULT, HERE, ROOT, read_subjects, Store, digest
from measurements import au
from prepare import second
from pilot_check import features_dir, verify_catalog
import population
import rat_bayes as bayes

def require(ok, why):
    if not ok:
        raise ValueError(why)


def hard(x):
    w,a,d = x.T
    return np.isfinite(x).all(axis=1) & (w>.9) & (a>.9) & (d<25)


def examples(r, sel, d):
    verify_catalog(r)
    u = pd.read_csv(r.folder/'units.csv', dtype={'SessionName':str})
    require(u.UnitName.tolist()==r.names and np.array_equal(u.DANT_ID, r.tracks), 'Unit order differs')
    require(not r.meta['inferred'], 'Saved DANT motion required')
    xy = u[['XCorrected_um','YCorrected_um']].to_numpy()
    t, sh, date = u.DANT_ID.values, u.ShankID.values, u.SessionName.values
    require(np.isfinite(xy).all() and np.max(abs(u.YRaw_um-u.MotionShift_um-u.YCorrected_um))<.0011, 'Bad motion')
    require(u.groupby('DANT_ID').ShankID.nunique().max()==1 and not u.duplicated(['DANT_ID','SessionName']).any(), 'Ambiguous track')
    # Only same-session pairs or pairs from a single DANT chain provide labels.
    pairs=[]
    for col in ['SessionName','DANT_ID']:
        for idx in u.groupby(col).indices.values():
            if len(idx)<2:
                continue
            a,b = np.triu_indices(len(idx),1)
            i,j = idx[a],idx[b]
            ok = (sh[i]==sh[j]) & (np.linalg.norm(xy[i]-xy[j],axis=1)<bayes.RADIUS)
            pairs.append(np.stack((i[ok],j[ok]),axis=1))
    i,j = np.concatenate(pairs).T
    with np.load(r.folder/'waves.npz',allow_pickle=False) as f:
        require(np.array_equal(f['unit'],r.names),'Bad wave IDs')
        c,w = f['contacts'][:,:1],f['waves'][:,:1]
    power = np.ptp(w,axis=3)**2
    z={}
    for fn in sorted(features_dir(r).glob('features_*.npz')):
        with np.load(fn,allow_pickle=False) as f:
            for name,acg in zip(f['unit'], f['acg']):
                require(name not in z, 'Repeated unit in session features')
                z[name]=acg
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Mean of empty slice')
        A=second.zrows(np.array([z[n] for n in r.names]))
    def compute(a,b):
        wave = np.empty(len(a))
        for lo in range(0,len(a),512):
            ix=slice(lo,lo+512)
            wave[ix]=au.waveform_score(a[ix],b[ix],c,w,power)[:,0]
        return np.column_stack((wave,second.rowcorr(A,a,b),np.linalg.norm(xy[a]-xy[b],axis=1)))
    v=compute(i,j)
    ok=np.isfinite(v).all(axis=1)
    i,j,v=i[ok],j[ok],v[ok]
    y=t[i]==t[j]
    require(np.array_equal(y,date[i]!=date[j]), 'Ambiguous controls')
    # Verify all close selected pairs independently of the saved candidate gates.
    I=np.flatnonzero(sel)
    q,k=cKDTree(xy[I]).query_pairs(25,output_type='ndarray').T
    a,b=I[q],I[k]
    close=(date[a]!=date[b]) & (sh[a]==sh[b]) & (np.linalg.norm(xy[a]-xy[b],axis=1)<25)
    a,b=a[close],b[close]
    raw=compute(a,b)
    good=np.isfinite(raw).all(axis=1)
    hit=sel[d['i']]&sel[d['j']]&(d['dist']<25)&np.isfinite(d['acg'])&np.isfinite(d['wf'])
    idx=np.lexsort((b[good],a[good]))
    require(np.array_equal(d['i'][hit],a[good][idx]) and np.array_equal(d['j'][hit],b[good][idx]),'Close pairs differ')
    require(np.allclose(raw[good][idx],features(d[hit]),rtol=1e-6,atol=1e-8),'Scores differ')
    near=v[:,2]<25
    within=(~y)&near
    sw=within&sel[i]&sel[j]
    out=dict(close_total=len(a),close_scored=int(good.sum()),same_session_close=int(within.sum()),
             same_session_pass=int((within&hard(v)).sum()),selected_controls=int(sw.sum()),
             selected_control_pass=int((sw&hard(v)).sum()),within_chain_close=int((y&near).sum()),
             within_chain_pass=int((y&hard(v)).sum()))
    missing=[(r.names[p],r.names[q]) for p,q in zip(a[~good],b[~good])]
    return v,y,np.column_stack((t[i],t[j])),out,missing


def features(d):
    return np.column_stack([d[n] for n in ('wf','acg','dist')])


def run(out,pinned):
    data=ROOT/'Results/Fig_M2Ephys_SRTST/Data'
    src=json.loads(pinned.read_text())
    pop=population.manifest(data)
    require(src['selection_sha256']==pop['token'] and digest(data/population.FILES[0])==src['selection'], 'Changed selection')
    reps={r['name']:r for r in pop['rows']}
    rats,missing=read_subjects(DEFAULT)
    require(not missing and set(rats)==set(src['sources']), 'Check catalog coverage')
    store=Store(rats,missing)
    out.mkdir(parents=True,exist_ok=False)
    bundle=dict(version=bayes.VERSION, radius=bayes.RADIUS, cuts=bayes.CUTS, token=pop['token'], inputs=digest(pinned),
                code={p:digest(HERE/p) for p in ('rat_bayes.py','train_rat_bayes.py')}, rats={})
    for name,ref in src['sources'].items():
        r=rats[name]
        path,info=store.read(r,ref['run'])
        for fn,field in [('summary.json','summary_sha256'),('scores.npy','scores_sha256'),('candidates.csv','pairs_sha256')]:
            require(digest(path/fn)==ref[field], 'Stale '+name+' '+fn)
        evidence=population.read(path/'candidates.csv')
        picks=population.review_sets(r,evidence,data)['picks']
        sel=np.array([n in reps for n in r.names])
        d=np.load(path/'scores.npy',mmap_mode='r',allow_pickle=False)
        training,y,tracks,stats,missing_pairs=examples(r,sel,d)
        ok=(d['dist']<bayes.RADIUS)&np.isfinite(d['wf'])&np.isfinite(d['acg'])
        t=np.array(r.tracks)
        bg=np.column_stack((t[d['i'][ok]],t[d['j'][ok]]))
        model=bayes.fit(training,y,len(bg))
        check=bayes.validate(training,y,tracks,bg)
        items=d[ok & sel[d['i']] & sel[d['j']]]
        x=features(items)
        prob=bayes.predict(model,x)
        h=hard(x)
        flagged={(evidence[k-1]['UnitA'],evidence[k-1]['UnitB']):k for k in picks['population']}
        quick=set(picks['quick'])
        edges=[]
        for row,pr,passed in zip(items,prob,h):
            a,b=r.names[row['i']],r.names[row['j']]
            n=flagged.get((a,b))
            require(reps[a]['rat']==reps[b]['rat']==name and reps[a]['session']!=reps[b]['session'],'Cross-rat or within-session pair')
            require(bool(n)==bool(row['rule'] or row['q']<.05),'Evidence mapping changed')
            if passed or pr>.80 or n:
                edges.append(dict(a=a,b=b,p=float(pr),hard=bool(passed),overlap=bool(row['conflict']),
                                  wf=float(row['wf']),acg=float(row['acg']),um=float(row['dist']),number=n,quick=n in quick,
                                  trackA=int(r.tracks[row['i']]),trackB=int(r.tracks[row['j']]),
                                  gap=int(row['gap']),days=(datetime.strptime(reps[b]['session'][:8],'%Y%m%d')-
                                                           datetime.strptime(reps[a]['session'][:8],'%Y%m%d')).days,
                                  psth=float(row['psth']) if np.isfinite(row['psth']) else None,
                                  source=['none','matched','FP pooled'][row['source']],
                                  q=float(row['q']) if np.isfinite(row['q']) else None))
        stats.update(selected=int(sel.sum()),scored=len(prob),direct=len(flagged),quick=len(quick),
                     hard=int(h.sum()),hard_overlap=int((h&items['conflict']).sum()),bayes95=int((prob>.95).sum()))
        bundle['rats'][name]=dict(run=ref['run'],signature=info['signature'],fingerprint=info['fingerprint'],
                scores=ref['scores_sha256'],model=model,validation=check,stats=stats,edges=edges,unscored=missing_pairs)
        print(name,model['chain'],model['controls'],round(model['prior'],4),
              'auc',round(check['auc'],3),'held95',check['thresholds']['0.95'],'control',stats['same_session_pass'],
              '/',stats['same_session_close'],'hard',int(h.sum()),'model',[int((prob>c).sum()) for c in (.8,.9,.95,.98,.99)],flush=True)
    (out/'models.json').write_text(json.dumps(bundle,allow_nan=False,separators=(',',':'))+'\n')
    return bundle,pop


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--runs-from',type=Path,default=HERE/'results/population_screen_20261216/inputs.json')
    cli.add_argument('--out',type=Path,required=True)
    args=cli.parse_args()
    run(args.out,args.runs_from)
