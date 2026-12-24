"""Resolve only known M2 files from reviewer-selected local folders. No upload or shell."""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json

import measurements as m
from sources import A, signature
from measurements import DEFAULT, np, pd

EPHYS=('Units.csv','Behavior.csv','SpikeTimesIndex.csv','SpikeTimes.bin')
def feature_root(r):
    return A/'features'/f'pilot_{r.name}_20261214'/'cache'

def defaults(r):
    return dict(ephys=str(DEFAULT.parent),prepared=str(r.folder.resolve()),features=str(feature_root(r)))

def folder(raw):
    if not isinstance(raw,str) or not raw.strip() or len(raw)>4096 or '\x00' in raw or '://' in raw:
        raise ValueError('Provide local folder paths on your Mac.')
    p=Path(raw.strip().strip('"').strip("'")).expanduser()
    if not p.is_absolute():p=m.ROOT/p
    return p.resolve()

@dataclass(frozen=True)
class Plan:
    ephys:Path
    prepared:Path
    features:Path
    def public(self):
        return {k:str(v) for k,v in vars(self).items()}

def resolve(r,values=None):
    fields=defaults(r) if values is None else values
    if not isinstance(fields,dict):raise ValueError('Enter the source folders.')
    e,p,f=[folder(fields.get(k)) for k in ('ephys','prepared','features')]
    if e.name in EPHYS:e=e.parent
    if (e/'data/Ephys/Units.csv').is_file():e=e/'data/Ephys'
    if (p/'cache'/r.name).is_dir():p=p/'cache'/r.name
    elif (p/r.name/'units.csv').is_file():p=p/r.name
    if (f/'cache').is_dir():f=f/'cache'
    elif (f/feature_root(r).parent.name/'cache').is_dir():f=f/feature_root(r).parent.name/'cache'
    return Plan(e,p,f)

def manifest(r,plan):
    days=sorted(r.catalog['sessions'])
    prepared=['units.csv','waves.npz','summary.json','pilot.csv','data/catalog.js']
    prepared+=['data/pairs_'+a+'_'+b+'.js' for a,b,n in r.catalog['pairDays'] if n]
    return [('Ephys',plan.ephys,EPHYS),('Prepared DANT',plan.prepared,prepared),
            ('Session features',plan.features,[f'features_{d}.npz' for d in days])]

def inspect(r,plan):
    h=hashlib.sha256(json.dumps(plan.public(),sort_keys=True).encode())
    checks=[]
    for label,parent,files in manifest(r,plan):
        missing=[]
        size=0
        for fn in files:
            p=parent/fn
            try:
                if not p.is_file():raise OSError()
                stat=p.stat()
                if stat.st_size<1:raise OSError()
                with p.open('rb') as f:f.read(1)
                size+=stat.st_size
                h.update(repr((fn,stat.st_size,stat.st_mtime_ns)).encode())
            except OSError:
                missing.append(fn)
        checks.append(dict(label=label,count=len(files),missing=missing,bytes=size))
    return checks,h.hexdigest()

def same_bytes(a,b):
    if a.samefile(b):return True
    if a.stat().st_size!=b.stat().st_size:return False
    with a.open('rb') as first,b.open('rb') as second:
        while chunk:=first.read(1<<20):
            if chunk!=second.read(len(chunk)):return False
    return True

def validate(r,plan):
    checks,token=inspect(r,plan)
    report=dict(paths=plan.public(),checks=checks,ok=False)
    if any(z['missing'] for z in checks):
        return dict(report,error='Some files are missing, empty or unreadable. Check the folders below.')
    try:
        units=pd.read_csv(plan.ephys/'Units.csv',dtype={'SessionName':str})
        u=units.loc[units.RatName==r.name]
        if signature(u)!=r.meta['signature'] or set(u.UnitName)!=set(r.names):
            raise ValueError('Units.csv does not match this rat’s prepared DANT assignments. Refresh the 01 cache first.')
        idx=pd.read_csv(plan.ephys/'SpikeTimesIndex.csv').set_index('UnitName').loc[r.names]
        off=idx.OffsetBytes.to_numpy(dtype=np.int64)
        n=idx.NumSpikes.to_numpy(dtype=np.int64)
        end=(plan.ephys/'SpikeTimes.bin').stat().st_size
        if len(idx)!=len(r.names) or not np.array_equal(n,[z['spikes'] for z in r.units]) or (
                (off<0)|(off%8!=0)|(n<0)|(off>end)|(n>(end-off)//8)).any():
            raise ValueError('Spike counts, offsets or binary file length do not match this rat.')
        bh=pd.read_csv(plan.ephys/'Behavior.csv',nrows=0)
        cols=set(m.au.EVENTS+['RatName','SessionName','Performance','Cue','FP','Task','TaskFamily','CueTypes','ExtraToneTimes','ExtraToneVolume'])
        if not cols.issubset(bh.columns):raise ValueError('Behavior.csv is missing required trial columns.')
        original=resolve(r)
        # The pair viewer and raw histories reference the prepared 01 data. Never combine
        # an unrelated or revised export with that calibration.
        for (_,src,files),(_,base,_) in zip(manifest(r,plan),manifest(r,original)):
            if src==base:continue
            for fn in files:
                if fn in EPHYS:continue
                if not same_bytes(src/fn,base/fn):
                    raise ValueError(f'{fn} differs from the prepared rat. Refresh the 01 cache before screening.')
        if plan.ephys!=original.ephys:
            if not same_bytes(plan.ephys/'Behavior.csv',original.ephys/'Behavior.csv'):
                def rows(p):
                    b=pd.read_csv(p/'Behavior.csv',dtype={'SessionName':str})
                    return b.loc[b.RatName==r.name,sorted(cols)].reset_index(drop=True)
                if not rows(plan.ephys).equals(rows(original.ephys)):
                    raise ValueError('Trial data changed. Refresh the prepared rat before combining measurements.')
            if not (plan.ephys/'SpikeTimes.bin').samefile(original.ephys/'SpikeTimes.bin') or not np.array_equal(
                    off,r.spike_index.loc[r.names].OffsetBytes):
                # Check just the selected rat, so a reordered or rat-only export is supported.
                with (plan.ephys/'SpikeTimes.bin').open('rb') as left,(original.ephys/'SpikeTimes.bin').open('rb') as right:
                    for a,b,count in zip(off,r.spike_index.loc[r.names].OffsetBytes,n):
                        left.seek(int(a));right.seek(int(b))
                        if left.read(int(count)*8)!=right.read(int(count)*8):
                            raise ValueError('Spike times differ from the prepared data. Refresh the 01 cache first.')
        if plan.features.name!='cache':
            raise ValueError('Select the session features directory named cache or its parent.')
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError) as e:
        msg=str(e) if type(e) is ValueError else 'Check the column names, recording IDs and local file permissions.'
        return dict(report,error=msg[:220])
    return dict(report,ok=True,token=token,units=len(u),date_pairs=len(r.catalog['sessions'])*(len(r.catalog['sessions'])-1)//2)
