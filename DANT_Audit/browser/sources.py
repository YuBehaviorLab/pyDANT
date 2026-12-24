"""Data adapters for dant_audit_agent. All primary files are opened read only."""
import sys, os, json, hashlib, warnings
from pathlib import Path
import numpy as np
import pandas as pd
import h5py
from scipy.linalg import cho_factor, cho_solve
from scipy.optimize import least_squares

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
# Resolve audit software and prepared inputs inside this distribution.
# common finds the paper project above the app or via M2_ROOT.
A=HERE.parent
sys.path[:0]=[str(A),str(A/'features/code')]
from common import Ephys, ROOT
ROOT=ROOT.expanduser().resolve()
DEFAULT=ROOT/'data/Ephys/Units.csv'
BASE=Path(os.environ.get('M2_DANT', ROOT/'ANMs'))
sys.path.insert(2,str(ROOT/'code/python'))
from m2py.spikes.r_session import RSession
import audit_duplicates as au

def inventory(units=DEFAULT):
    df=pd.read_csv(units,dtype={'SessionName':str})
    required='RatName UnitName SessionName ClusterID ShankID Depth Channel NumInChannel MeanFiringRate'.split()
    missing=set(required)-set(df)
    if missing: raise ValueError(f'Missing columns in Units.csv: {sorted(missing)}')
    info=pd.read_csv(ROOT/'m2_paper_project/ms_data/m2_ephys_rat_list.csv')
    method=info.set_index('RatName').ElectrodeType.to_dict()
    supported={r:method[r] for r in sorted(df.RatName.unique()) if str(method.get(r,'')).startswith('Neuropixels')}
    return df,supported

def signature(u):
    cols='UnitName RatName SessionName ClusterID ShankID Depth Channel NumInChannel MeanFiringRate'.split()
    return hashlib.sha256(u[cols].sort_values('UnitName').to_csv(index=False).encode()).hexdigest()

def dant_dir(rat):
    for name in [rat+'M2',rat]:
        d=BASE/name
        if (d/'DANT_Output.csv').exists() and (d/'DANT_Output/Output.mat').exists(): return d
    return None

def waves_r(session,i):
    ds=session.r['Units/SpikeTimes/wave_mean']
    return session.r.file[ds[np.unravel_index(i,ds.shape)]][()].T.astype(float)

def geometry_r(session):
    cm=session.r['ChanMap'] if 'ChanMap' in session.r else session.r['Units/ChanMap']
    g=np.column_stack([cm[key][()].ravel() for key in ['xcoords','ycoords','kcoords','chanMap']])
    # Older NP1 sessions sometimes retain the disconnected reference electrode in ChanMap.
    if 'connected' in cm:
        use=cm['connected'][()].ravel().astype(bool)
        ds=session.r['Units/SpikeTimes/wave_mean']
        wave_shape=session.r.file[ds[np.unravel_index(0,ds.shape)]].shape
        if len(g)!=wave_shape[-1] and use.sum()==wave_shape[-1]:g=g[use]
    return g

def path_r(rat,day):
    return ROOT/'data/r_arrays'/f'RTarray_{rat}_{day}.mat'

def geo(h,k):
    info=h['spikeInfo']
    return np.column_stack([h[info[n][k,0]][()].ravel() for n in ('Xcoords','Ycoords','Kcoords')])

def motion(u,d,sites):
    rows=u.SourceRow.to_numpy(int)
    with h5py.File(d/'DANT_Output/Output.mat','r') as f:
        root=f['Output']
        raw=root['Locations'][()].T[rows,:2]
        day=root['Sessions'][()].ravel()[rows].astype(int)-1
        assert np.array_equal(day+1,u.DANTSession)
        shift=np.full(len(u),np.nan)
        endpoints={}
        for ordinal,shank in enumerate(np.unique(sites[:,2])):
            def values(name):
                a=root['Motion'][name][()].ravel()
                return f[a[ordinal]][()].ravel() if a.dtype.kind=='O' else a
            c=values('Constant')
            b=values('Linear')*values('LinearScale')[0]
            idx=u.ShankID.to_numpy()==shank
            shift[idx]=c[day[idx]]+b[day[idx]]*raw[idx,1]
            ends=c[:,None]+np.outer(b,[sites[:,1].min(),sites[:,1].max()])
            endpoints[shank]=[ends.min(),ends.max()]
    err=np.abs(raw[:,1]-shift+u.Depth.to_numpy())
    if not np.all(err<1e-5): raise ValueError(f'Corrected depth mismatch: {err.max()}')
    u['XRaw_um']=u['XCorrected_um']=raw[:,0]
    u['YRaw_um']=raw[:,1]
    u['MotionShift_um']=shift
    u['YCorrected_um']=raw[:,1]-shift
    return endpoints

def neighbors(sites):
    dist=np.linalg.norm(sites[:,None,:2]-sites[None,:,:2],axis=2)
    dist[sites[:,2,None]!=sites[None,:,2]]=np.inf
    ix=np.argsort(dist,axis=1,kind='stable')[:,:14]
    assert np.isfinite(np.take_along_axis(dist,ix,axis=1)).all()
    return ix

def empty(u):
    return np.empty((len(u),2,14),np.int16),np.empty((len(u),2,14,64),np.float32)

def correct_dant(rat,u,d,scale):
    meta=au.read_dant_table(d,rat).set_index('UnitName').loc[u.UnitName]
    assert np.array_equal(meta.SorterUnit,u.Unit)
    for name in meta.columns: u[name]=meta[name].to_numpy()
    tab=u[['DANT_ID','ClusterID']].drop_duplicates()
    assert tab.DANT_ID.is_unique and tab.ClusterID.is_unique
    src=u.SourceRow.to_numpy(int)
    order=np.argsort(src)
    contacts,waves=empty(u)
    sh=u.ShankID.to_numpy()
    with h5py.File(d/'DANT_Output/spikeInfo.mat','r') as h,h5py.File(d/'DANT_Output/Waveforms.mat','r') as w:
        refs=h['spikeInfo/Waveform'][()].ravel()
        sites=geo(h,src[0])
        sample=set(u.drop_duplicates(['SessionName','ShankID']).index)
        if not all(np.array_equal(geo(h,src[k]),sites) for k in sample):raise ValueError('Variable DANT geometry')
        anchors=motion(u,d,sites)
        shift=u.MotionShift_um.to_numpy()
        xy=sites[:,:2]
        near=neighbors(sites)
        ridge=cho_factor(au.spatial_kernel(xy,xy,0)+.01*np.eye(len(xy)))
        saved=w['waveforms_corrected']
        checks=[]
        for z,k in enumerate(order):
            raw=h[refs[src[k]]][()].T
            assert raw.shape==(len(xy),64) and np.isfinite(raw).all()
            coeff=cho_solve(ridge,raw,check_finite=False)
            pool=np.flatnonzero(sites[:,2]==sh[k])
            peak=pool[np.ptp(raw[pool],axis=1).argmax()]
            estimate=sites[peak,1]-shift[k]
            local=pool[np.abs(sites[pool,1]-estimate)<=270]
            corrected=au.spatial_kernel(xy[local],xy,shift[k])@coeff
            main=local[np.ptp(corrected,axis=1).argmax()]
            contacts[k]=[near[main],near[peak]]
            waves[k,0]=au.spatial_kernel(xy[near[main]],xy,shift[k])@coeff
            waves[k,1]=raw[near[peak]]
            if k in sample:
                offsets=np.linspace(*anchors[sh[k]],saved.shape[0])
                actual=saved[:,:,:,src[k]].transpose(0,2,1)
                regenerated=np.array([au.spatial_kernel(xy,xy,shift[k]-b)@coeff for b in offsets])
                err=float(np.max(np.abs(actual-regenerated)))
                if err>1e-5:raise ValueError(f'{rat} {u.UnitName.iloc[k]} template error {err}')
                full=au.spatial_kernel(xy[pool],xy,shift[k])@coeff
                checks.append([u.UnitName.iloc[k],err,main==pool[np.ptp(full,axis=1).argmax()]])
            if z%2000==0: print(rat,'waveforms',z,'of',len(u),flush=True)
    waves-=waves[...,:8].mean(axis=-1,keepdims=True)
    return sites,contacts,waves*scale,pd.DataFrame(checks,columns=['UnitName','MaxSavedTemplateError_source_units','LocalPeakEqualsFullProbe'])

def export_shapes(u,rat):
    out=HERE/'cache'/rat
    out.mkdir(exist_ok=True,parents=True)
    d=dant_dir(rat)
    print('Starting',rat,len(u),d,flush=True)
    if d is None:
        sites,contacts,waves,checks=from_r(u,rat)
    else:
        sites,contacts,waves,checks=correct_dant(rat,u,d,1.25 if u.Probe.iloc[0].endswith('2.0') else .25)
    assert np.isfinite(waves).all()
    assert not np.any(sites[contacts,2]!=u.ShankID.to_numpy()[:,None,None])
    u.to_csv(out/'units.csv',index=False)
    checks.to_csv(out/'validation.csv',index=False)
    np.savez(out/'waves.npz',sites=sites,contacts=contacts,waves=waves,unit=u.UnitName.to_numpy(str))
    print('FINISHED',rat,len(checks),flush=True)

def prepare(rats,units=DEFAULT):
    df,models=inventory(units)
    original=pd.read_csv(DEFAULT,usecols=['UnitName']).reset_index().set_index('UnitName')['index']
    for rat in rats:
        if rat not in models:raise ValueError(rat)
        u=df[df.RatName==rat].copy()
        u['SourceIndex']=original.loc[u.UnitName].to_numpy()
        u['Probe']=models[rat]
        u=u.sort_values(['SessionName','UnitName']).reset_index(drop=True)
        export_shapes(u,rat)


class Recording(RSession):
    """RSession spike data, including older sessions where Meta stores object references."""
    def __enter__(self):
        self._f=h5py.File(self.path,'r')
        try:
            self.r=self._f['r']
            self.notes=self.r['Units/SpikeNotes'][()].T
            self._timings=self.r['Units/SpikeTimes/timings']
            if len(self.notes)!=self._timings.size:raise ValueError('Invalid spike table')
            return self
        except BaseException:
            self._f.close()
            raise


def localize(w,xy):
    # Lab spikeLocation.m, 20 nearest channels and bounded monopolar triangulation.
    ptp=np.ptp(w,axis=1)
    peak=ptp.argmax()
    ix=np.argsort(((xy-xy[peak])**2).sum(axis=1),kind='stable')[:20]
    z=xy[ix]
    amp=ptp[ix]
    cx,cy=np.average(z,weights=amp,axis=0)
    def residual(par):
        return par[3]/np.sqrt(np.sum((z-par[:2])**2,axis=1)+par[2]**2)-amp
    def jac(par):
        xyz=np.column_stack((z-par[:2],np.full(len(z),-par[2])))
        inv=1/np.sqrt(np.sum(xyz**2,axis=1))
        return np.column_stack((xyz*(par[3]*inv**3)[:,None],inv))
    return least_squares(residual,[cx,cy,1,amp.max()],jac=jac,
        bounds=([cx-100,cy-100,0,0],[cx+100,cy+100,1000,1000*amp.max()])).x[:2]


def from_r(u,rat):
    """Use session arrays and the export's depth when raw motion files are unavailable."""
    e=Ephys()
    maps={}
    for day in u.SessionName.unique():
        with Recording(path_r(rat,day)) as s: maps[day]=geometry_r(s)
    grid=np.unique(np.vstack(list(maps.values()))[:,:3],axis=0)
    grid=grid[np.lexsort((grid[:,0],grid[:,1],grid[:,2]))]
    xy=grid[:,:2]
    near=neighbors(grid)
    contacts,waves=empty(u)
    scale=1.25 if u.Probe.iloc[0].endswith('2.0') else .25
    checks=[]
    loc=np.zeros((len(u),2))
    u['DANT_ID']=u.ClusterID  # global export ID only; explicitly distinguished in the UI
    solvers={}
    for day,df in u.groupby('SessionName'):
        cm=maps[day]
        with Recording(path_r(rat,day)) as s:
            for row in df.itertuples():
                k=row.Index
                i=s._row(row.UnitName)
                if i!=row.Unit-1:raise ValueError(row.UnitName)
                spikes=s.spikes(i)
                expected=e.spike_times(row.SourceIndex)
                exact=len(spikes)==len(expected) and np.allclose(spikes,expected,rtol=0,atol=1e-5)
                raw=waves_r(s,i)
                peak=e.peak_waveform(row.SourceIndex)
                actual=raw[np.argmax(np.ptp(raw,axis=1))]*scale
                delta=float(np.max(np.abs(peak-actual)))
                if not exact or delta>1e-4: raise ValueError(f'Mismatch {row.UnitName}: {delta}')
                mask=cm[:,2]==row.ShankID
                known=cm[mask,:2]
                raw=raw[mask]
                key=known.tobytes()
                if key not in solvers:
                    solvers[key]=cho_factor(au.spatial_kernel(known,known,0)+.01*np.eye(len(known)))
                loc[k]=localize(raw,known)
                shift=loc[k,1]+row.Depth
                coeff=cho_solve(solvers[key],raw,check_finite=False)
                ix=np.where((grid[:,2]==row.ShankID)&(abs(xy[:,1]+row.Depth)<200))[0]
                tmp=au.spatial_kernel(xy[ix],known,shift)@coeff
                main=ix[np.ptp(tmp,axis=1).argmax()]
                contacts[k,0]=near[main]
                waves[k,0]=au.spatial_kernel(xy[near[main]],known,shift)@coeff
                pk=known[np.argmax(np.ptp(raw,axis=1))]
                ii=np.argsort(((known-pk)**2).sum(axis=1),kind='stable')[:14]
                link=np.where((known[ii,None]==xy[None]).all(axis=2))[1]
                assert len(link)==14
                contacts[k,1]=link
                waves[k,1]=raw[ii]
                checks.append([row.UnitName,exact,delta,shift])
    u['XRaw_um']=u['XCorrected_um']=loc[:,0]
    u['YRaw_um']=loc[:,1]
    u['MotionShift_um']=loc[:,1]+u.Depth.to_numpy()
    u['YCorrected_um']=-u.Depth
    waves-=waves[...,:8].mean(axis=-1,keepdims=True)
    return grid,contacts,waves*scale,pd.DataFrame(checks,columns=['UnitName','SpikeTimesAgree','PeakError_uV','InferredShift_um'])
