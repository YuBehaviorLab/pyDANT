"""Fixed physical sites and day-by-day waveforms. See Fig_Emergence/Step3d_PlotAlignedWaveforms.m."""
from functools import lru_cache
from sources import Recording, waves_r, geometry_r, path_r, au
from scipy.linalg import cho_factor,cho_solve
import numpy as np


@lru_cache(maxsize=180)
def recording(rat,date,name,channel,shank,uv):
    with Recording(path_r(rat,date)) as s:
        i=s._row(name)
        geom=geometry_r(s)
        wave=waves_r(s,i)*uv
    assert wave.shape[0]==len(geom)
    mask=geom[:,2]==shank
    if not mask.any():raise ValueError(f'Shank mismatch in {name}')
    g=geom[mask]
    w=wave[mask]
    w-=w[:,:8].mean(axis=1,keepdims=True)
    main=np.ptp(w,axis=1).argmax()
    return g,w,main


@lru_cache(maxsize=28)
def kernel(buffer):
    x=np.frombuffer(buffer,dtype=float).reshape(-1,2)
    return cho_factor(au.spatial_kernel(x,x,0)+.01*np.eye(len(x)))


def targets(g,peak):
    xy=g[:,:2]
    # Five depth rows with two electrodes on each row. NP1 x coordinates alternate.
    y0=xy[peak,1]
    rows=sorted([y for y in np.unique(xy[:,1]) if (xy[:,1]==y).sum()>=2],key=lambda y:abs(y-y0))[:5]
    if len(rows)<5:raise ValueError('Fewer than five paired site rows on this shank')
    pairs=[sorted(np.where(xy[:,1]==y)[0],key=lambda i:xy[i,0])[:2] for y in sorted(rows,reverse=True)]
    return g[np.array(pairs).T.ravel()]


def clean(x):
    return None if not np.isfinite(x) else round(float(x),5)


def ten_sites(record,target,delta):
    g,w,peak=record
    known=g[:,:2]
    sites=target[:,:2]
    lookup={(x,y):a for (x,y),a in zip(known,w)}
    raw=np.array([lookup.get(tuple(p),np.full(w.shape[1],np.nan)) for p in sites])
    coeff=cho_solve(kernel(known.tobytes()),w,check_finite=False)
    transformed=au.spatial_kernel(sites,known,delta)@coeff
    # Avoid displaying extrapolation beyond the measured part of the shank.
    dist=np.linalg.norm((sites+np.array([0,delta]))[:,None]-known,axis=2).min(axis=1)
    transformed[dist>150]=np.nan
    return raw,transformed


def corr(a,b):
    mask=np.isfinite(a).all(axis=1)&np.isfinite(b).all(axis=1)
    if mask.sum()<4:return None
    x,y=a[mask].ravel(),b[mask].ravel()
    if x.std()==0 or y.std()==0:return None
    return clean(np.corrcoef(x,y)[0,1])


def traces(w):
    return [np.round(p,3).tolist() if np.isfinite(p).all() else None for p in w]


def compute(subject,req):
    ref=subject.valid_index(req['ref'])
    a=subject.units[ref]
    tracks={a['track'],*[int(n) for n in req.get('tracks',[])]}
    if not tracks.issubset(subject.members):raise ValueError('Unknown track')
    indices=sorted([i for t in tracks for i in subject.members[t]],key=lambda k:(subject.units[k]['date'],k))
    if any(subject.units[k]['shank']!=a['shank'] for k in indices):raise ValueError('Choose recordings from the same shank.')
    scale=1.25 if subject.meta['probe'].endswith('2.0') else .25
    def read(k):
        u=subject.units[k]
        return recording(subject.name,u['date'],u['name'],u['ch'],u['shank'],scale)
    rec=read(ref)
    g0,_,pk=rec
    target=targets(g0,pk)
    center=g0[pk,1]
    anchor=ten_sites(rec,target,0)
    dates=[subject.units[i]['date'] for i in indices]
    found={k:read(k) for k in indices}
    peak_y=[g[peak,1] for g,w,peak in found.values()]
    full=bool(req.get('span',False))
    if full:
        # Only include actual coordinates from these session maps. Blank cells mean no contact.
        step=np.median(np.diff(np.unique(g0[:,1])))
        xy=np.unique(np.vstack([r[0][:,:2] for r in found.values()]),axis=0)
        xy=xy[(xy[:,1]>=min(peak_y)-2*step)&(xy[:,1]<=max(peak_y)+2*step)]
        xy=xy[np.lexsort((xy[:,0],-xy[:,1]))]
        refs={tuple(row[:2]):int(row[3]) for row in g0}
        labels=[dict(x=int(x),y=int(y),dy=int(y-center),ch=refs.get((x,y))) for x,y in xy]
    else:
        labels=[dict(x=int(x),y=int(y),dy=int(y-center),ch=int(ch)) for x,y,_,ch in target]
    rows=[]
    for k in indices:
        u=subject.units[k]
        g,w,peak=found[k]
        shift=u['drift']-a['drift']
        raw,corrected=ten_sites(found[k],target,shift)
        if full:
            lookup={tuple(r[:2]):q for r,q in zip(g,w)}
            data=np.array([lookup.get(tuple(p),np.full(w.shape[1],np.nan)) for p in xy])
            r=corr(raw,anchor[0])
        elif req.get('raw'):
            data=raw
            r=corr(raw,anchor[0])
        else:
            data=corrected
            r=corr(corrected,anchor[1])
        rows.append(dict(id=k,shift=clean(shift),own=int(g[peak,1]-center),conflict=dates.count(u['date'])>1,
            peak=int(g[peak,3]),r=r,shared=int(np.isfinite(data).all(axis=1).sum()),waves=traces(data)))
    return dict(rows=rows,labels=labels,ref=ref,span=full,peak=int(g0[pk,3]),raw=bool(req.get('raw')) or full)
