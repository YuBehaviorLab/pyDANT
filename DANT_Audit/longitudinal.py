"""All session separations, fixed post-DANT signals. One immutable run per directory."""
import json
import os
import secrets
import tempfile
import time
import warnings
import input_plan
from pathlib import Path

from pilot_check import (m, np, pd, au, HERE, DEFAULT, BROWSER, Inputs, now, digest, require,
                         fingerprint, recheck, verify_catalog, save_check)
from prepare import second

BASE=HERE/'results'
BANDS=('1','2-3','4+')
SOURCES=np.array(['none','matched','FP pooled'])
DTYPE=np.dtype([('i','i4'),('j','i4'),('gap','i2'),('dist','f8'),('wf','f8'),
                ('acg','f8'),('psth','f8'),('source','u1'),('score','f8'),('q','f8'),
                ('conflict','?'),('rule','?')])
RULE='same shank, corrected distance <500 um, waveform r >=0.90, matched PSTH r >=0.50'
METHOD='All sessions v1. DANT motion. Within-rat LDA. Add-one q+ by feature set and session gap.'

def band(gap):
    return np.where(gap==1,0,np.where(gap<=3,1,2))

def qplus(null,candidates):
    """Add-one empirical upper tail, tied scores share counts, monotone adjustment."""
    if not len(null) or not len(candidates):
        return np.full(len(candidates),np.nan)
    ref=np.sort(null)
    idx=np.argsort(-candidates,kind='stable')
    s=candidates[idx]
    ntail=len(ref)-np.searchsorted(ref,s,side='left')
    nc=len(s)-np.searchsorted(s[::-1],s,side='left')
    q=np.minimum(1.,(ntail+1)/(len(ref)+1)*len(s)/nc)
    q[idx]=np.minimum.accumulate(q[::-1])[::-1]
    return q

def score_rows(d,same):
    """Same feature definitions as the short screen. Refit on the complete rat."""
    within=d['gap']==0
    ref=same & ~within
    candidate=~same & ~within
    bands=band(d['gap'])
    fit={}
    d['score']=np.nan
    d['q']=np.nan
    for mode in ('full','wfacg'):
        cols=[np.arctanh(np.clip(d[n],-.999,.999)) for n in ('wf','acg')]
        if mode=='full':cols.append(d['psth'])
        matrix=np.column_stack(cols)
        del cols
        good=np.isfinite(matrix).all(1)
        pos=good & ref
        neg=good & within
        f=fit[mode]=dict(n_linked=int(pos.sum()),n_within=int(neg.sum()),bands={})
        if min(pos.sum(),neg.sum())<5:
            f['warning']='Insufficient reference pairs'
            continue
        try:
            weights,c=second.lda(matrix[pos],matrix[neg])
            if not np.isfinite(weights).all() or not np.isfinite(c):
                raise ValueError()
        except (ValueError,np.linalg.LinAlgError):
            f['warning']='Degenerate training covariance'
            continue
        f.update(weights=weights.tolist(),intercept=float(-c))
        apply=good & candidate & ~np.isfinite(d['score'])
        if mode=='wfacg':
            # Never silently use a two-feature model for a failed full fit.
            apply &= ~np.isfinite(d['psth'])
        d['score'][apply]=matrix[apply]@weights-c
        del matrix
        for k,label in enumerate(BANDS):
            pool=apply & (bands==k)
            null=d['score'][pool & d['conflict']]
            mask=pool & ~d['conflict']
            q=qplus(null,d['score'][mask])
            d['q'][mask]=q
            f['bands'][label]=dict(null=len(null),candidates=len(q),passing=int((q<.05).sum()),
                                    no_estimate=int(np.isnan(q).sum()))
    return fit

def all_pairs(x,progress):
    progress(30,'Checking autocorrelograms and foreperiod features')
    # Same feature tables as 01, explicitly read from the confirmed source directory.
    cached=second.load(x.plan.features.parent)
    ix=pd.Index(cached['unit']).get_indexer(x.u.UnitName)
    require(len(ix)==len(x.t) and np.all(ix>=0),'Missing session features.')
    g={k:v[ix] for k,v in cached.items() if k not in ('sessions','tasks','wf','xy')}
    g['sessions']=cached['sessions']
    require(np.array_equal(g['unit'],x.u.UnitName) and np.array_equal(g['row'],x.u.SourceIndex),'Feature IDs differ.')
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Mean of empty slice')
        t=second.unit_tables(g)
    del cached
    require(np.array_equal(g['sessions'][g['sess']],x.u.SessionName) and
            np.array_equal(x.day,g['sess']) and np.array_equal(g['cluster'],x.u.ClusterID),
            'Feature cache order differs from prepared recordings.')
    del g
    # Track overlap means both tracks have an observation in the same session, anywhere.
    _,tc=np.unique(x.t,return_inverse=True)
    tc=tc.ravel()
    present=np.zeros((int(tc.max())+1,len(x.groups)),np.float32)
    present[tc,x.day]=1
    overlap=present@present.T>0
    coverage=[]
    size=len(x.dates)
    total=size*(size+1)//2
    blocks=[]
    for s,left in enumerate(x.dates):
        for j in range(s,size):
            idx=len(coverage)
            if idx%max(1,total//200)==0:
                progress(31+int(53*idx/total),f'Comparing sessions · {idx+1:,} of {total:,} date pairs including controls')
            i,b,dist,w,p,n=x.compare(s,j,within=s==j)
            coverage.append([left,x.dates[j],j-s,n,len(i)])
            if not len(i):continue
            d=np.empty(len(i),DTYPE)
            d['i'],d['j'],d['gap'],d['dist'],d['wf']=i,b,j-s,dist,w
            d['acg']=second.rowcorr(t['acg'],i,b)
            d['conflict']=overlap[tc[i],tc[b]]
            d['rule']=(j>s)&(x.t[i]!=x.t[b])&(w>=.9)&(p>=.50)
            d['source']=np.isfinite(p).astype(np.uint8)
            k=np.flatnonzero(~np.isfinite(p))
            if len(k):
                z=[np.arctanh(np.clip(second.rowcorr(t['p'+fp],i[k],b[k]),-.999,.999)) for fp in ('750','1500')]
                p[k]=np.tanh(au.nanmean(np.array(z),0))
                d['source'][k]=np.where(np.isfinite(p[k]),2,0)
            d['psth']=p
            blocks.append(d)
    require(len(coverage)==total and blocks,'No scoreable pairs or incomplete coverage.')
    progress(85,'Checking the original pilot against the unrestricted search')
    d=np.concatenate(blocks)
    del blocks
    take=(d['gap']==1)&d['rule']
    observed=set(zip(d['i'][take],d['j'][take]))
    require(observed=={(a,b) for a,b,*_ in x.r.catalog['candidates']},'Adjacent subset differs from original pilot.')
    require(sum(c[3] for c in coverage if c[2]==1)==x.r.meta['same_shank_nearby'],'Adjacent coverage differs.')
    progress(88,'Fitting discriminants and recalibrating q+')
    same=x.t[d['i']]==x.t[d['j']]
    fit=score_rows(d,same)
    edges=d[(~same)&(d['gap']>0)]
    del d,same
    # Stable per-unit indexing also supports direct lookups without scanning the whole rat.
    order=np.argsort(edges['i'].astype('int64')*len(x.t)+edges['j'])
    return edges[order],coverage,fit

def flags(d):
    return (d['q']<.05)|d['rule']

def summary(d):
    return dict(eligible=len(d),rule=int(d['rule'].sum()),calibrated=int((d['q']<.05).sum()),
                conflicts=int((d['rule']&d['conflict']).sum()),review=int(flags(d).sum()))

def output_table(x,d):
    keep=d[flags(d)]
    a,b=keep['i'],keep['j']
    names=np.array(x.r.names)
    dates=np.array([np.datetime64(pd.Timestamp(k[:8]),'D') for k in x.dates])
    table=pd.DataFrame(dict(UnitA=names[a],UnitB=names[b],TrackA=x.t[a],TrackB=x.t[b],
        SessionSteps=keep['gap'],Intervening=keep['gap']-1,
        CalendarDays=(dates[x.day[b]]-dates[x.day[a]]).astype(int),Corrected_um=keep['dist'],
        Waveform_r=keep['wf'],ACG_r=keep['acg'],PSTH_r=keep['psth'],PSTH_source=SOURCES[keep['source']],
        LDA=keep['score'],q_plus=keep['q'],Rule=keep['rule'],Coexist=keep['conflict']))
    return table.sort_values(['Coexist','q_plus','LDA','UnitA','UnitB'],ascending=[True,True,False,True,True])

def build(r,root=BASE,progress=lambda n,s:print(n,s,flush=True),plan=None,token=None):
    start=time.monotonic()
    created=now()
    stamp=fingerprint(r,True)
    plan=plan or input_plan.resolve(r)
    report=input_plan.validate(r,plan) if token is None else None
    if report is not None:
        require(report['ok'],report.get('error','Invalid source files'))
        token=report['token']
    require(input_plan.inspect(r,plan)[1]==token,'Inputs changed. Check files again.')
    require(not r.meta['inferred'],'This screen requires saved DANT motion.')
    parent=Path(root)/r.name
    parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    require(not parent.is_symlink() and not Path(root).is_symlink(),'Invalid screen path.')
    progress(1,'Checking post-DANT recording IDs, waveforms and motion')
    x=Inputs(r,progress,plan)
    verification=recheck(x,progress)
    d,coverage,fit=all_pairs(x,progress)
    progress(93,'Saving evidence and coverage')
    run=secrets.token_hex(10)
    with tempfile.TemporaryDirectory(dir=parent,prefix='.work-') as temp:
        path=Path(temp)/run
        path.mkdir()
        cols='SessionA SessionB Gap Within500um WaveformEligible'.split()
        pd.DataFrame(coverage,columns=cols).to_csv(path/'coverage.csv',index=False)
        x.regenerated.to_csv(path/'adjacent_pilot.csv',index=False,float_format='%.10g')
        (path/'inputs.json').write_text(json.dumps(dict(paths=plan.public(),checked_files=token,
             required={key:list(names) for key,_,names in input_plan.manifest(r,plan)}),indent=2)+'\n')
        out=output_table(x,d)
        out.to_csv(path/'candidates.csv',index=False,float_format='%.10g')
        np.save(path/'scores.npy',d,allow_pickle=False)
        bands={label:summary(d[band(d['gap'])==k]) for k,label in enumerate(BANDS)}
        progress(97,'Verifying saved results')
        info=dict(rat=r.name,run=run,method=METHOD,rule_description=RULE,started=created,
                  signature=r.meta['signature'],fingerprint=stamp,pilot_check=verification,fit=fit,
                  bands=bands,**summary(d),sessions=len(x.dates),units=len(x.t),
                  all_dates=sum(row[2]>0 for row in coverage),nearby=sum(row[3] for row in coverage if row[2]>0),
                  max_steps=len(x.dates)-1,max_eligible=int(d['gap'].max()) if len(d) else None,
                  review_tracks=len(np.unique(np.sort(out[['TrackA','TrackB']].to_numpy(),axis=1),axis=0)),
                  files={p.name:[p.stat().st_size,digest(p)] for p in path.iterdir()},
                  code={p.name:digest(p) for p in [HERE/'longitudinal.py',HERE/'pilot_check.py',HERE/'input_plan.py',BROWSER/'prepare.py',
                         BROWSER.parent/'audit_duplicates.py',BROWSER.parent/'features/code/s02_pairs_and_scores.py']})
        require(len(out)==info['review'] and info['all_dates']==len(x.dates)*(len(x.dates)-1)//2,'Incomplete export.')
        verify_catalog(r)
        require(input_plan.inspect(r,plan)[1]==token,'Source folder changed during this run.')
        require(fingerprint(r,True)==stamp,'Source changed while running. Restart and try again.')
        info.update(finished=now(),seconds=round(time.monotonic()-start,2))
        (path/'summary.json').write_text(json.dumps(info,indent=2,allow_nan=False)+'\n')
        # A previous completed run survives all failures, including a partially written new run.
        os.replace(path,parent/run)
    save_check(verification,root)
    return info

if __name__=='__main__':
    import sys
    rats,bad=m.read_subjects(DEFAULT)
    if not sys.argv[1:]:raise SystemExit('Specify one or more prepared rats to screen.')
    for name in sys.argv[1:]:
        if name not in rats:raise SystemExit('Unavailable rat: '+name)
        def log(n,s):
            if n!=getattr(log,'last',None):print(name,n,s,flush=True)
            log.last=n
        info=build(rats[name],progress=log)
        print(name,info['run'],info['bands'],info['seconds'],flush=True)
