"""Expanded calibration for each rat. Adapted from integrated_20261214/screen_20261214.py."""
from sources import A, au as pilot, pd, np
import s02_pairs_and_scores as second


def batches(u,g,t,contacts,waves,rates):
    # Test the full 500 µm radius. Avoid constructing a 14 x 14 matching array
    # for distant, non-overlapping site sets that cannot qualify for waveform r.
    sites,code = np.unique(np.sort(contacts[:,0],axis=1),axis=0,return_inverse=True)
    code=code.ravel()
    indicator=np.zeros((len(sites),int(sites.max())+1),np.float32)
    indicator[np.arange(len(sites))[:,None],sites]=1
    enough=(indicator @ indicator.T)>=pilot.MIN_CONTACTS
    energy=np.ptp(waves,axis=-1)**2
    loc=u[['XCorrected_um','YCorrected_um']].to_numpy()
    assert np.isfinite(loc).all()
    shank=u.ShankID.to_numpy()
    groups = [np.flatnonzero(g['sess']==i) for i in range(len(rates))]
    diag=[]
    tables=[]
    for s,aa in enumerate(groups):
        for j in range(s,min(s+4,len(groups))):
            bb=groups[j]
            d=np.linalg.norm(loc[aa,None]-loc[bb],axis=-1)
            mask=(d<500) & (shank[aa,None]==shank[bb])
            if s==j:
                mask=np.triu(mask,1)
            x,y=np.where(mask & enough[code[aa,None],code[bb]])
            start=len(tables)
            for offset in range(0,len(x),1024):
                a,b=x[offset:offset+1024],y[offset:offset+1024]
                i,k=aa[a],bb[b]
                wf=pilot.waveform_score(i,k,contacts,waves,energy)[:,:5]
                good=np.isfinite(wf[:,0])
                if not good.any():
                    continue
                a,b,i,k,wf=a[good],b[good],i[good],k[good],wf[good]
                z=pilot.combined_psth(rates[s],rates[j],a,b)
                fp_rs=[]; ceilings=[]
                for fp in [750,1500]:
                    r=second.rowcorr(t[f'p{fp}'],i,k)
                    fp_rs.append(np.arctanh(np.clip(r,-.999,.999)))
                    rel=t[f'rel{fp}']
                    ceilings.append(np.where(np.isfinite(r),np.sqrt(np.clip(rel[i],0,1)*np.clip(rel[k],0,1)),np.nan))
                fallback=np.tanh(pilot.nanmean(np.array(fp_rs),0))
                matched=np.isfinite(z[:,0])
                use=np.where(matched,z[:,0],fallback)
                split=np.clip(z[:,4:6],0,1)
                ceiling=np.where(matched,np.sqrt(np.prod(2*split/(1+split),axis=1)),
                                 pilot.nanmean(np.array(ceilings),0))
                tables.append(pd.DataFrame(dict(ia=i,ib=k,gap=j-s,dist=d[a,b],
                    wf_r=wf[:,0],lag=wf[:,1],shared=wf[:,2],energy_A=wf[:,3],energy_B=wf[:,4],
                    acg_r=second.rowcorr(t['acg'],i,k),psth_r=use,
                    psth_source=np.where(matched,'matched',np.where(np.isfinite(fallback),'FP pooled','none')),
                    psth_normalized=np.divide(use,ceiling,where=ceiling>.1,out=np.full(len(use),np.nan)),
                    matched_conditions=z[:,6],press_r=z[:,1],trigger_r=z[:,2],release_r=z[:,3],
                    fp_r=fallback)))
            diag.append([g['sessions'][s],g['sessions'][j],j-s,mask.sum(),len(x),sum(map(len,tables[start:]))])
        if s%10==0:
            print('sessions',s+1,'/',len(groups))
    qc=pd.DataFrame(diag,columns='SessionA SessionB Gap Within500um Shared4 WaveformEligible'.split())
    return pd.concat(tables,ignore_index=True),qc


def calibrate(d,g):
    a,b=d.ia.to_numpy(),d.ib.to_numpy()
    cl=g['cluster']
    d['type']=np.where(d.gap.eq(0),'within',np.where(cl[a]==cl[b],'linked','screen'))
    trk = pd.Series(g['sess']).groupby(cl).apply(frozenset).to_dict()
    d['tracks_cooccur']=[not trk[x].isdisjoint(trk[y]) for x,y in zip(cl[a],cl[b])]
    if min(d.loc[d.psth_r.notna(),'type'].value_counts().get(k,0) for k in ('within','linked'))<5:
        d['psth_r_saved']=d.psth_r
        d['score_variant']='unavailable'
        d['score']=np.nan
        d['tier']=''
        d['q']=d['null_p']=d['q_plus_one']=np.nan
        return {'message':'Too few training pairs. Use the direct correlations.'}
    fit=second.score(d)
    d['null_p']=np.nan
    d['q']=np.nan
    d['q_plus_one']=np.nan
    d['tier']=''
    for v in ['full','wfacg']:
        screen=d['type'].eq('screen') & d.score_variant.eq(v)
        null=screen & d.tracks_cooccur
        cands=screen & ~d.tracks_cooccur
        ref=np.sort(d.score[null].to_numpy())
        n=len(ref)
        m=int(cands.sum())
        fit[v].update(n_null=n,n_candidates=m)
        if not n or not m:
            continue
        tail=n-np.searchsorted(ref,d.score[screen].to_numpy(),side='left')
        d.loc[screen,'null_p']=tail/n
        ss=d.score[cands].to_numpy()
        order=np.argsort(-ss)
        high=m-np.searchsorted(np.sort(ss),ss,side='left')
        for extra,key in [(0,'q'),(1,'q_plus_one')]:
            p=(n-np.searchsorted(ref,ss,side='left')+extra)/(n+extra)
            vals=np.minimum(1,p*m/high)
            vals[order]=np.minimum.accumulate(vals[order][::-1])[::-1]
            d.loc[cands,key]=vals
        for cutoff,label in second.TIERS[::-1]:
            d.loc[cands & (d.q<cutoff),'tier']=label
        cut=d.score[cands & (d.q<.05)].min()
        d.loc[d['type'].eq('within') & d.score_variant.eq(v) & (d.score>=cut),'tier']='within?'
        d.loc[null & (d.null_p<.0001),'tier']='mixed?'
        fit[v].update(control_99=float(np.percentile(ref,99)),
                      likely_cut=None if pd.isna(cut) else float(cut),
                      likely_with_add_one=int((cands & (d.q_plus_one<.05)).sum()))
    for key,opp in [('ia','ib'),('ib','ia')]:
        x=d[d['type']=='screen']
        d.loc[x.index,'rank_'+key[-1]]=x.groupby([key,g['sess'][x[opp]]]).score.rank(method='min',ascending=False)
        y=x[x.tier.isin(['strong','likely','possible'])]
        d.loc[y.index,'partners_'+key[-1]]=y.groupby([key,g['sess'][y[opp]]]).score.transform('size')
    return fit
