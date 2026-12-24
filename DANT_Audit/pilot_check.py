"""Rebuild the adjacent pilot in memory, independently checking the prepared interface.
No writes to 01, recordings or manual reviews. Uses the same published signal functions.
"""
from copy import copy
from pathlib import Path
import input_plan
import hashlib
import json
import os
import time
from datetime import datetime, timezone

import measurements as m
from measurements import np, pd, au, DEFAULT, HERE, BROWSER
from scipy.spatial.distance import cdist
from sources import A
from itertools import pairwise

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def features_dir(r):
    return A/'features'/('pilot_'+r.name+'_20261214')/'cache'

def files(r, full=False):
    yield from [r.folder/k for k in ('units.csv','summary.json','data/catalog.js','waves.npz','pilot.csv')]
    yield from [DEFAULT.parent/k for k in input_plan.EPHYS]
    yield HERE/'input_plan.py'
    yield from sorted((r.folder/'data').glob('pairs_*.js'))
    yield A/'audit_duplicates.py'
    yield HERE/'pilot_check.py'
    if full:
        yield from [HERE/'longitudinal.py',BROWSER/'prepare.py',A/'features/code/s02_pairs_and_scores.py']
        yield from sorted(features_dir(r).glob('features_*.npz'))

def fingerprint(r, full=False):
    # Quick invalidation. Project table membership is checked separately by Subject on load.
    h=hashlib.sha256(r.meta['signature'].encode())
    for path in files(r,full):
        s=path.stat()
        token=(path.name,s.st_size,s.st_mtime_ns) if path.suffix!='.py' else (path.name,digest(path))
        h.update(repr(token).encode())
    return h.hexdigest()

def verify_catalog(r):
    from sources import signature
    df=pd.read_csv(DEFAULT,dtype={'SessionName':str})
    require(signature(df.loc[df.RatName.eq(r.name)])==r.meta['signature'],
            "Units.csv changed. Refresh the prepared data in 01 and restart.")
    c=json.loads((r.folder/'data/catalog.js').read_text().split('=',1)[1].strip().rstrip(';'))
    require(c==r.catalog, 'Prepared catalog changed. Restart the assistant.')

class Inputs:
    def __init__(self,r,progress=lambda *a:None,plan=None):
        self.base=r
        verify_catalog(r)
        self.plan=plan or input_plan.resolve(r)
        r=copy(r)
        r.folder=self.plan.prepared
        self.r=r
        self.dates=sorted(r.catalog['sessions'])
        self.groups=[np.asarray(r.catalog['sessions'][day]['ids'],int) for day in self.dates]
        u=pd.read_csv(r.folder/'units.csv',dtype={'SessionName':str})
        require(u.UnitName.tolist()==r.names and len(u)==len(set(r.names)), 'Prepared unit order changed.')
        require(np.array_equal(u.DANT_ID,r.tracks) and np.array_equal(u.ClusterID,[a['cluster'] for a in r.units]),'Track assignments differ.')
        require(u.groupby('DANT_ID').ClusterID.nunique().max()==1 and u.groupby('ClusterID').DANT_ID.nunique().max()==1,'Track identifiers are ambiguous.')
        self.t=np.array(r.tracks)
        self.day=np.full(len(u),-1,int)
        for k,ii in enumerate(self.groups):
            self.day[ii]=k
        require((self.day>=0).all() and np.array_equal(np.array(self.dates)[self.day],u.SessionName)
                and np.array_equal(np.concatenate(self.groups),np.arange(len(u))), 'Session index mismatch.')
        self.xy=u[['XCorrected_um','YCorrected_um']].to_numpy()
        self.sh=u.ShankID.to_numpy()
        require(np.isfinite(self.xy).all() and np.allclose(self.xy,[a['xy'][0] for a in r.units],atol=1e-6,rtol=0)
                and np.array_equal(self.sh,[a['shank'] for a in r.units]), 'Position or shank differs from the browser.')
        self.error=float(np.max(abs(u.YRaw_um-u.MotionShift_um-u.YCorrected_um)))
        require(self.error<=.0011 and np.max(abs(u.Depth+u.YCorrected_um))<=.0011 and
                np.allclose(u.XRaw_um,u.XCorrected_um,atol=1e-6,rtol=0),'Invalid corrected coordinates.')
        with np.load(r.folder/'waves.npz',allow_pickle=False) as f:
            require(np.array_equal(f['unit'],r.names),'Waveform order mismatch.')
            self.contacts=f['contacts'][:,:1].copy()
            self.w=f['waves'][:,:1].copy()
            require(np.isfinite(self.w).all() and np.all(f['sites'][self.contacts,2]==self.sh[:,None,None]),'Invalid waveform or shank.')
        self.energy=np.ptp(self.w,axis=3)**2
        codes,ix=np.unique(np.sort(self.contacts[:,0],axis=1),axis=0,return_inverse=True)
        self.site=ix.ravel()
        n=np.zeros((len(codes),int(codes.max())+1),np.float32)
        n[np.arange(len(codes))[:,None],codes]=1
        self.enough=(n@n.T)>=au.MIN_CONTACTS
        si=pd.read_csv(self.plan.ephys/'SpikeTimesIndex.csv').set_index('UnitName').loc[u.UnitName]
        require(np.array_equal(si.NumSpikes,[a['spikes'] for a in r.units]),'Spike counts changed.')
        u[['NumSpikes','OffsetBytes']]=si[['NumSpikes','OffsetBytes']].to_numpy()
        sp=np.memmap(self.plan.ephys/'SpikeTimes.bin',mode='r',dtype='<f8')
        ev=au.psth_input(self.plan.ephys,r.name)
        self.rates=[]
        for k,(d,ii) in enumerate(zip(self.dates,self.groups)):
            progress(2+int(16*k/len(self.dates)),f'Matched task responses · session {k+1} of {len(self.dates)}')
            self.rates.append(au.psth_for_session(u.iloc[ii],ev.get(d,{}),sp))
        self.u=u

    def compare(self,s,j,within=False,all_rows=False):
        aa,bb=self.groups[s],self.groups[j]
        d=cdist(self.xy[aa],self.xy[bb])
        mask=(d<500)&(self.sh[aa,None]==self.sh[bb])
        if within:
            mask=np.triu(mask,1)
        count=int(mask.sum())
        ii,jj=np.where(mask)
        a,b=aa[ii],bb[jj]
        enough=self.enough[self.site[a],self.site[b]]
        can=np.flatnonzero(enough)
        w=np.full(len(a),np.nan)
        for start in range(0,len(can),768):
            ix=can[start:start+768]
            w[ix]=au.waveform_score(a[ix],b[ix],self.contacts,self.w,self.energy)[:,0]
        which=np.arange(len(w)) if all_rows else np.flatnonzero(np.isfinite(w))
        z=np.full(len(which),np.nan)
        for start in range(0,len(which),2048):
            sub=which[start:start+2048]
            z[start:start+len(sub)]=au.combined_psth(self.rates[s],self.rates[j],ii[sub],jj[sub])[:,0]
        return a[which],b[which],d[ii[which],jj[which]],w[which],z,count

def recheck(x,progress=lambda *a:None):
    r=x.r
    nearby=both=0
    qualified=[]
    for s,(d1,d2) in enumerate(pairwise(x.dates)):
        progress(18+int(12*s/(len(x.dates)-1)),f'Checking adjacent pilot · {s+1} of {len(x.dates)-1}')
        a,b,dist,w,p,n=x.compare(s,s+1,all_rows=True)
        nearby+=n
        if not n:continue
        js=r.folder/'data'/('pairs_'+d1+'_'+d2+'.js')
        orig=np.array(json.loads(js.read_text().split('=',1)[1].strip().rstrip(';')),dtype=float)
        # Compare the entire nearby universe, including unavailable measurements.
        require(len(orig)==n and np.array_equal(orig[:,:2],np.c_[a,b]),f'Pair coverage on {d1} differs.')
        z=.65*w+.35*p
        avail=(x.t[a]!=x.t[b])&np.isfinite(z)
        both+=int(avail.sum())
        for k,vals in enumerate((z,dist,w,p),2):
            require(np.allclose(orig[:,k],vals,equal_nan=True,rtol=0,atol=1e-6),
                    f'Adjacent measurements differ on {d1}, column {k}.')
        scores=pd.Series(np.where(avail,z,np.nan))
        for k,ids in enumerate((a,b),9):
            ranks=scores.groupby(ids).rank(ascending=False,method='min')
            require(np.allclose(orig[:,k],ranks,equal_nan=True),f'Pilot ranks differ on {d1}.')
        passed=avail&(w>=.9)&(p>=.5)
        qualified.extend(np.c_[a,b,z,dist,w,p][passed].tolist())
    qualified.sort(key=lambda a:(-a[2],a[3],a[0],a[1]))
    new=np.asarray(qualified).reshape(-1,6)
    old=np.array(r.catalog['candidates'],dtype=float).reshape(-1,6)
    require(len(new)==len(old)==r.meta['pilot'] and np.allclose(old,new,rtol=0,atol=1e-6),'Pilot suggestions or order differ from the browser.')
    result=pd.read_csv(r.folder/'pilot.csv')
    expected=[(r.names[int(a)],r.names[int(b)]) for a,b,*_ in qualified]
    require(list(zip(result.UnitA,result.UnitB))==expected and np.allclose(
        result[['ReviewScore','Distance','Waveform_r','PSTH_r']],new[:,2:],rtol=0,atol=1e-6),'Pilot CSV differs.')
    x.regenerated=pd.DataFrame(dict(UnitA=[row[0] for row in expected],UnitB=[row[1] for row in expected],
                                     ReviewScore=new[:,2],Corrected_um=new[:,3],Waveform_r=new[:,4],PSTH_r=new[:,5]))
    return dict(rat=r.name,checked=now(),recordings=len(r.names),sessions=len(x.dates),
                adjacent_pairs=nearby,scorable_different_tracks=both,pilot=len(new),
                max_position_rounding_um=x.error,signature=r.meta['signature'],fingerprint=fingerprint(x.base),
                pilot_sha256=digest(r.folder/'pilot.csv'))

def check(r):
    start=fingerprint(r)
    row=recheck(Inputs(r))
    require(row['fingerprint']==start,'Files changed during verification.')
    return row

def save_check(row,base):
    path=Path(base)/'pilot_checks'
    path.mkdir(parents=True,exist_ok=True)
    name=path/(row['rat']+'.json')
    tmp=name.with_suffix('.'+str(os.getpid())+'.tmp')
    tmp.write_text(json.dumps(row,indent=2,allow_nan=False)+'\n')
    os.replace(tmp,name)

if __name__=='__main__':
    import sys
    rats,bad=m.read_subjects(DEFAULT)
    failures=[]
    for rat in sys.argv[1:] or rats:
        start=time.monotonic()
        try:
            info=check(rats[rat])
            save_check(info,HERE/'results')
            print(rat,'PASS',info['adjacent_pairs'],info['pilot'],round(time.monotonic()-start,1),flush=True)
        except Exception:
            import traceback
            traceback.print_exc()
            failures.append(rat)
    if failures:raise SystemExit('Check failed: '+str(failures))
