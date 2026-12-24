"""Prepare the Python browser cache. Read raw sessions, tables and existing features without editing them."""
from sources import *
from screen import batches,calibrate
from template.build_browser import encode,save_script,pooled_trials
import s02_pairs_and_scores as second
from scipy.ndimage import gaussian_filter1d
from datetime import datetime

def features(rat,u):
    """Align by name, never by an assumed cache order."""
    pre=A/'features'/f'pilot_{rat}_20261214'
    if (pre/'cache').exists():
        cached=second.load(pre)
        ix=pd.Index(cached['unit']).get_indexer(u.UnitName)
        if min(ix)<0: raise ValueError('Cached unit name absent')
        g={k:v[ix] for k,v in cached.items() if k not in ['sessions','tasks','wf','xy']}
        g['sessions']=cached['sessions']
        assert np.array_equal(g['unit'],u.UnitName)
        assert np.array_equal(g['sessions'][g['sess']],u.SessionName)
        assert np.array_equal(g['row'],u.SourceIndex)
        assert np.array_equal(g['cluster'],u.ClusterID)
    else:
        import s01_unit_features as sf
        e=Ephys()
        days=u.SessionName.unique()
        b=pd.read_csv(DEFAULT.parent/'Behavior.csv',dtype={'SessionName':str})
        parts=[sf.session_features(e,e.units.loc[u.loc[u.SessionName.eq(day),'SourceIndex']],b[b.RatName==rat],day) for day in days]
        g={k:np.concatenate([p[k] for p in parts]) for k in parts[0] if k not in ('task','wf','xy')}
        g['sessions']=days
        g['sess']=np.repeat(np.arange(len(days)),[len(p['row']) for p in parts])
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore',message='Mean of empty slice')
        t=second.unit_tables(g)
    return g,t


def extra_rates(frame,events,spike):
    """Viewing-only event rates for self-timed, auto-shaping, or unmatched conditions."""
    curves=np.zeros((len(frame),3,len(au.MID)),np.float32)
    counts=[]
    for j,field in enumerate(au.EVENTS):
        values=events[field].dropna().to_numpy()
        counts.append(len(values))
        if not len(values):continue
        edges=values[:,None]+au.EDGES
        for k,r in enumerate(frame.itertuples()):
            st=au.read_spikes(r,spike)
            hits=np.diff(np.searchsorted(st,edges),axis=1)
            curves[k,j]=gaussian_filter1d(hits.mean(axis=0)*100,2.5)
    return curves,counts


def pair_tables(data,u,sites,ids,wf,rates):
    energy=np.ptp(wf,axis=-1)**2
    xy=u[['XCorrected_um','YCorrected_um']].to_numpy()
    sh=u.ShankID.to_numpy()
    tracks=u.DANT_ID.to_numpy()
    gs=list(u.groupby('SessionName',sort=True).indices.items())
    links=[];short=[];counts=[]
    for s,((day,left),(other,right)) in enumerate(zip(gs,gs[1:])):
        d=np.linalg.norm(xy[left,None]-xy[right],axis=2)
        i,j=np.where((d<500)&(sh[left,None]==sh[right]))
        a,b=left[i],right[j]
        if not len(a):continue
        stat=np.concatenate([au.combined_psth(rates[s],rates[s+1],i[q:q+1024],j[q:q+1024])
                             for q in range(0,len(i),1024)])
        def compare(v):
            sl=slice(v,v+1)
            return np.vstack([au.waveform_score(a[q:q+1024],b[q:q+1024],ids[:,sl],wf[:,sl],energy[:,sl])
                              for q in range(0,len(a),1024)])
        w,raw=compare(0),compare(1)
        rows=pd.DataFrame(dict(A=a,B=b,ReviewScore=.65*w[:,0]+.35*stat[:,0],Distance=d[i,j],
            Waveform_r=w[:,0],PSTH_r=stat[:,0],Lag=w[:,1],Raw_r=raw[:,0],RawLag=raw[:,1],SameDANT=tracks[a]==tracks[b]))
        rows['RankForA']=rows['RankForB']=np.nan
        rows=au.cross_session_ranks(rows,u)
        key=f'{day}_{other}'
        cols='A B ReviewScore Distance Waveform_r PSTH_r Lag Raw_r RawLag RankForA RankForB'.split()
        counts.append([day,other,len(rows)])
        (data/f'pairs_{key}.js').write_text(f'window.pairs["{key}"]='+rows[cols].to_json(orient='values',double_precision=9)+';')
        linked=rows.SameDANT
        links.append(rows.loc[linked,cols[:6]])
        short.append(rows.loc[(~linked)&rows.Waveform_r.ge(.90)&rows.PSTH_r.ge(.50)].copy())
    linked=pd.concat(links,ignore_index=True)
    ranked=pd.concat(short,ignore_index=True).sort_values(['ReviewScore','Distance','A','B'],ascending=[False,True,True,True])
    (data/'dant_links_20261214.js').write_text('window.dantLinks='+linked.to_json(orient='values',double_precision=9)+';')
    return counts,ranked,len(linked)


def build(rat):
    out=HERE/'cache'/rat
    data=out/'data'
    data.mkdir(exist_ok=True,parents=True)
    u=pd.read_csv(out/'units.csv',dtype={'SessionName':str},float_precision='round_trip')
    idx=pd.read_csv(DEFAULT.parent/'SpikeTimesIndex.csv').set_index('UnitName').loc[u.UnitName]
    u[['NumSpikes','OffsetBytes']]=idx[['NumSpikes','OffsetBytes']].to_numpy()
    print(rat,'Reading',len(u),'recordings',flush=True)
    with np.load(out/'waves.npz') as f:
        assert np.array_equal(f['unit'],u.UnitName)
        sites,ids,wf=(f[k] for k in ('sites','contacts','waves'))
    g,t=features(rat,u)
    sp=np.memmap(DEFAULT.parent/'SpikeTimes.bin',mode='r',dtype='<f8')
    matched=au.psth_input(DEFAULT.parent,rat)
    pool=pooled_trials(DEFAULT.parent,rat,au.EVENTS)
    beh=pd.read_csv(DEFAULT.parent/'Behavior.csv',dtype={'SessionName':str})
    beh=beh[(beh.RatName==rat)&beh.Performance.eq('Correct')]
    sessions=pd.read_csv(DEFAULT.parent/'Sessions.csv',dtype={'SessionName':str})
    sessions=sessions[sessions.RatName==rat].set_index('SessionName')
    first=pd.Timestamp(sessions.index.min()[:8])
    rates=[]
    settings=dict(radius_um=500,waveform_threshold=.9,psth_threshold=.5,max_lag_samples=2,
        sample_rate=30000,min_shared_contacts=4,min_shared_energy_fraction=.5,min_condition_trials=12,
        psth_bin_ms=10,psth_sigma_ms=25)
    catalog=dict(rat=rat,sites=sites[:,:2].tolist(),shanks=sites[:,2].astype(int).tolist(),time=((np.arange(64)-32)/30).tolist(),
        mid=au.MID.tolist(),nContacts=14,sessions={},settings=settings,probe=u.Probe.iloc[0],inferred='SourceRow' not in u)
    catalog['units']=[dict(name=r.UnitName,date=r.SessionName,ch=int(r.Channel),unit=int(r.NumInChannel),track=int(r.DANT_ID),
        cluster=int(r.ClusterID),shank=int(r.ShankID),hz=r.MeanFiringRate,spikes=int(r.NumSpikes),drift=r.MotionShift_um,
        xy=[[r.XCorrected_um,r.YCorrected_um],[r.XRaw_um,r.YRaw_um]]) for r in u.itertuples()]
    for day,frame in u.groupby('SessionName'):
        keys=sorted(matched[day],key=lambda k:(k[3],str(k)))
        groups={k:matched[day][k] for k in keys}
        if day in pool:groups['pool']=pool[day]
        p=au.psth_for_session(frame,groups,sp)
        rates.append({k:p[k] for k in keys})
        blocks=[];conds=[]
        for key,(curve,_,rel,n) in p.items():
            conds.append(dict(key=list(key) if key!='pool' else None,n=n))
            blocks.append(curve)
        if not len(blocks):
            curve,counts=extra_rates(frame,beh[beh.SessionName==day],sp)
            conds.append(dict(key=None,n=max(counts),separate=counts))
            blocks.append(curve)
        ii=frame.index.to_numpy()
        for row,i in enumerate(ii): catalog['units'][i]['row']=row
        task=sessions.at[day,'Task']
        stage=sessions.at[day,'TaskFamily'].split(';')[0]
        if stage=='Wait':stage='Wait1' if 'Wait1' in task else 'Wait2'
        catalog['sessions'][day]=dict(conditions=conds,ids=ii.tolist(),task=task,stage=stage,
                                      day=(pd.Timestamp(day[:8])-first).days+1)
        save_script(data/f'session_{day}.js',f'window.sessions["{day}"]',dict(
            contacts=encode(ids[ii],'<u2'),waves=encode(wf[ii],'<f4'),rates=encode(np.stack(blocks,axis=1),'<f4')))
    print(rat,'building adjacent pairs',flush=True)
    days,ranked,links=pair_tables(data,u,sites,ids,wf,rates)
    catalog['pairDays']=days
    catalog['candidates']=json.loads(ranked.iloc[:,:6].to_json(orient='values',double_precision=9))
    catalog['anchors']=[]
    ranked['UnitA']=u.UnitName.to_numpy()[ranked.A]
    ranked['UnitB']=u.UnitName.to_numpy()[ranked.B]
    ranked.to_csv(out/'pilot.csv',index=False)
    print('Pilot',rat,len(ranked),'links',links,flush=True)
    save_script(data/'catalog.js','window.catalog',catalog)
    d,qc=batches(u,g,t,ids[:,:1],wf[:,:1],rates)
    fit=calibrate(d,g)
    assert qc.loc[qc.Gap.eq(1),'Within500um'].sum()==sum(r[2] for r in days)
    n=len(u)
    d['pilot']=(d.ia*n+d.ib).isin(ranked.A*n+ranked.B)
    assert d.pilot.sum()==len(ranked)
    d['UnitA']=u.UnitName.to_numpy()[d.ia]
    d['UnitB']=u.UnitName.to_numpy()[d.ib]
    d['TrackA']=u.DANT_ID.to_numpy()[d.ia]
    d['TrackB']=u.DANT_ID.to_numpy()[d.ib]
    keep=d.tier.ne('')|d.pilot
    d[keep].sort_values('score',ascending=False).to_csv(out/'evidence.csv',index=False)
    # Preserve the full pool of eligible competitors for interactive thresholds.
    cols='ia ib gap dist wf_r acg_r psth_r q q_plus_one score tracks_cooccur rank_a rank_b'.split()
    cross=d[d.type.eq('screen')]
    cols=[c for c in cols if c in cross]
    np.savez_compressed(out/'all_scored.npz',**{k:cross[k].to_numpy() for k in cols},
        source=cross.psth_source.to_numpy(str),tier=cross.tier.to_numpy(str))
    qc.to_csv(out/'coverage.csv',index=False)
    summary=dict(name=rat,probe=u.Probe.iloc[0],units=len(u),sessions=len(days)+1,
        tracks=u.DANT_ID.nunique(),singletons=int(u.DANT_ID.value_counts().eq(1).sum()),matched=links,
        pilot=len(ranked),same_shank_nearby=sum(r[2] for r in days),eligible=len(cross),
        tiers=d.tier.value_counts().drop('',errors='ignore').to_dict(),fit=fit,signature=signature(u),
        inferred='SourceRow' not in u)
    (out/'summary.json').write_text(json.dumps(summary,indent=2))
    print('Ready',rat,len(cross),summary['tiers'],flush=True)


if __name__=='__main__':
    for name in sys.argv[1:]:
        build(name)
