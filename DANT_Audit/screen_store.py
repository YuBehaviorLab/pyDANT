"""Read completed, versioned runs and adapt their evidence to the read-only pair browser."""
import input_plan
from datetime import date
from functools import lru_cache
import json
from pathlib import Path
import re
import threading
import traceback

from longitudinal import BASE, SOURCES, DTYPE, build, np
from pilot_check import now, digest, fingerprint, require, verify_catalog, check, save_check
from sources import path_r
from chains import Subject
import h5py
from history import clean

RUN=re.compile(r'[a-f0-9]{20}')
def elapsed(a,b):
    return abs((date.fromisoformat(a[:8])-date.fromisoformat(b[:8])).days)

def intervening(r,i,j):
    """Report MU labels on endpoint channels. An MU cluster is never a unit correspondence."""
    a,b=r.units[i],r.units[j]
    dates=sorted(r.catalog['sessions'])
    first,last=sorted([dates.index(a['date']),dates.index(b['date'])])
    channels=sorted({a['ch'],b['ch']})
    rows=[]
    for day in dates[first+1:last]:
        row=dict(day=day,tracks=[int(t) for t in sorted({a['track'],b['track']}) if day in r.days[t]])
        try:
            with h5py.File(path_r(r.name,day),'r') as h:
                notes=h['r/Units/SpikeNotes'][()].T
                if notes.ndim!=2 or notes.shape[1]<3:raise ValueError()
                mu=notes[(notes[:,2]==2)&np.isin(notes[:,0],channels),:2]
                row['mu']=[[int(k),int(v)] for k,v in mu if np.isfinite(v)]
        except (KeyError,OSError,ValueError,TypeError,IndexError):
            row['mu']=None
        rows.append(row)
    return dict(channels=channels,rows=rows)

class LongSubject:
    def __init__(self,base,path,info):
        self.base=base
        self.path=path
        self.run=info['run']
        self.info=info
        self.data=np.load(path/'scores.npy',mmap_mode='r',allow_pickle=False)
        require(self.data.dtype==DTYPE and len(self.data)==info['eligible'],'Incomplete all-session data.')
        self.bounds=np.searchsorted(self.data['i'],np.arange(len(base.units)+1))
        self.dates=sorted(base.catalog['sessions'])

    def __getattr__(self,name):
        return getattr(self.base,name)

    def lookup(self,i,j):
        i,j=sorted((i,j))
        found=self.data[self.bounds[i]:self.bounds[i+1]]
        k=np.searchsorted(found['j'],j)
        if k<len(found) and found['j'][k]==j:return found[k]
        return None

    def pair(self,req):
        i,j=[self.valid_index(req[k]) for k in ('a','b')]
        a,b=self.units[i],self.units[j]
        if a['date']==b['date']:return self.base.pair(req)
        ta,tb=a['track'],b['track']
        gap=abs(self.dates.index(a['date'])-self.dates.index(b['date']))
        dist=float(np.linalg.norm(np.subtract(a['xy'][0],b['xy'][0])))
        common=sorted(self.days[ta]&self.days[tb])
        out=dict(gap=gap,calendar_days=elapsed(a['date'],b['date']),dist=clean(dist),coexist=common,
                 same=ta==tb,scope='all sessions',band='1' if gap==1 else '2-3' if gap<=3 else '4+')
        hit=self.lookup(i,j)
        if ta==tb:reason='DANT already groups these recordings.'
        elif a['shank']!=b['shank']:reason='Different probe shanks.'
        elif dist>=500:reason='Outside the corrected 500 µm search radius.'
        elif hit is None:reason='Too little shared waveform coverage for a score.'
        else:
            out.update(wf_r=clean(hit['wf']),acg_r=clean(hit['acg']),psth_r=clean(hit['psth']),
                       score=clean(hit['score']),q_plus_one=clean(hit['q']),
                       source=str(SOURCES[hit['source']]),passes=bool(hit['q']<.05),matched_rule=bool(hit['rule']))
            if common:reason='These tracks coexist. Check both units on the shared date before considering identity.'
            elif hit['q']<.05:reason='Meets the all-session q+ threshold. Inspect alternatives and the full history.'
            elif not np.isfinite(hit['q']):reason='No q+ estimate is available in this group.'
            else:reason='Above or at the default q+ cutoff of 0.05.'
            if hit['rule']:reason+=' Passes the matched waveform and PSTH rule.'
        out['reason']=reason
        if req.get('include_chain') and a['shank']==b['shank'] and not common:
            opts=dict(scope='focus',seed=i,reviews=req.get('reviews',[]),gap=len(self.dates)-1)
            groups=self.analyze(opts)['chains']
            out['chain']=next((v for v in groups.values() if ta in v['tracks'] and tb in v['tracks']),None)
        return out

    @lru_cache(maxsize=8)
    def qualified(self,gap,radius,tier,wf,acg,psth,needp):
        d=self.data
        if tier=='custom':
            select=(d['wf']>=wf)&(d['acg']>=acg)
            if needp:select &= d['psth']>=psth
        else:
            select=(d['q']<dict(strong=.01,likely=.05,possible=.2)[tier])|(d['conflict'] & d['rule'])
        p=d[select & (d['gap']<=gap) & (d['dist']<radius)]
        # The original graph API has three filter buckets. Project already-filtered
        # edges onto those buckets solely for graph construction, then restore true steps.
        return dict(ia=p['i'],ib=p['j'],gap=np.minimum(p['gap'],3),dist=p['dist'],wf_r=p['wf'],
                    acg_r=p['acg'],psth_r=p['psth'],q_plus_one=p['q'],score=p['score'],
                    source=SOURCES[p['source']],tier=np.where(p['conflict'],'mixed?',''))

    def analyze(self,req):
        from copy import copy
        gap=int(req.get('gap',len(self.dates)-1))
        radius=float(req.get('radius',500))
        tier=req.get('tier','likely')
        require(1<=gap<=max(3,len(self.dates)-1) and 0<radius<=500 and tier in ('custom','strong','likely','possible'),
                'Invalid session, distance or score filter.')
        temp=copy(self.base)
        temp.edges=self.qualified(gap,radius,tier,*(float(req.get(k,v)) for k,v in
                            [('wf',.9),('acg',.5),('psth',.5)]),bool(req.get('needp',True)))
        # Reuse 01's strongest-edge selection, overlap checks and direct and indirect reviewer holds.
        graph=Subject.analyze(temp,dict(req,gap=3))
        for row in graph['rows']:
            row['gap']=abs(self.dates.index(self.units[row['a']]['date'])-self.dates.index(self.units[row['b']]['date']))
        graph.update(tried=len(self.data),run=self.run)
        return graph

def read_json(path):
    return json.loads(path.read_text())

def verify_files(path,info):
    for name in ('scores.npy','coverage.csv','candidates.csv','adjacent_pilot.csv','inputs.json'):
        item=path/name
        if item.is_symlink() or not item.is_file() or item.stat().st_size!=info['files'][name][0]:
            return False
    return True

class Store:
    """A job never replaces or partially updates a previous run."""
    def __init__(self,rats,bad,root=BASE):
        self.rats=rats
        self.bad=bad
        self.root=Path(root)
        self.lock=threading.RLock()
        self.active=None
        self.errors={}
        self.job=None
        self._memo={}
        self.plans={}

    def mark(self,r,full):
        # Check size/mtime of every required input, memoize for short UI polling cycles.
        import time
        key=(r.name,full)
        tick=time.monotonic()
        with self.lock:
            entry=self._memo.get(key)
            if entry and tick-entry[0]<5:return entry[1]
            fp=fingerprint(r,full)
            self._memo[key]=(tick,fp)
            return fp

    def history(self,r):
        folder=self.root/r.name
        if not folder.is_dir():return []
        valid=[]
        for path in folder.iterdir():
            if not RUN.fullmatch(path.name) or path.is_symlink():continue
            try:
                info=read_json(path/'summary.json')
                require(info['rat']==r.name and info['run']==path.name and verify_files(path,info),'Broken result file')
                valid.append(info)
            except (ValueError,KeyError,TypeError,IndexError,OSError):
                valid.append(dict(run=path.name,finished='',damaged=True))
        return sorted(valid,key=lambda v:v['finished'],reverse=True)

    def status(self,r):
        row=dict(name=r.name,paths=input_plan.defaults(r),probe=r.meta['probe'],records=len(r.units),sessions=len(r.catalog['sessions']),
                 pilot=r.meta['pilot'],checked=None,runs=[],status='new')
        try:
            file=self.root/'pilot_checks'/(r.name+'.json')
            if file.exists():
                try:
                    pilot=read_json(file)
                    if pilot.get('fingerprint')==self.mark(r,False):row['checked']=pilot['checked']
                except (ValueError,KeyError,OSError):pass
            runs=self.history(r)
            if runs:
                fp=self.mark(r,True)
                row['runs']=[{k:v[k] for k in ('run','review','rule','calibrated','finished','conflicts','bands','all_dates','review_tracks')}
                              for v in runs if v.get('fingerprint')==fp]
                row['status']='ready' if row['runs'] else 'stale'
                if any(v.get('damaged') for v in runs):row['notice']='A saved run is incomplete. Only intact results are shown.'
        except (OSError,KeyError,ValueError):
            row.update(status='stale',notice='Some inputs or results are missing. Check the prepared data.')
        return row

    def roster(self):
        rows=[self.status(r) for r in self.rats.values()]
        with self.lock:
            return dict(rats=rows,unavailable=self.bad,job=self.active,errors=self.errors.copy(),
                        destination=str(self.root.resolve()))

    def read(self,r,run):
        require(isinstance(run,str) and RUN.fullmatch(run),'Choose a saved screen from the rat list.')
        path=self.root/r.name/run
        require(not path.is_symlink() and (path/'summary.json').is_file(),'Screen not found.')
        info=read_json(path/'summary.json')
        require(info['rat']==r.name and info['run']==run and info['fingerprint']==self.mark(r,True)
                and verify_files(path,info),'Screen is incomplete or stale. Choose a current run on the rat list.')
        return path,info

    @lru_cache(maxsize=4)
    def _load(self,r,run,changed):
        path,info=self.read(r,run)
        require(digest(path/'scores.npy')==info['files']['scores.npy'][1],'Damaged score file. Redo the screen.')
        return LongSubject(r,path,info)

    def subject(self,r,run):
        path,info=self.read(r,run)
        return self._load(r,run,(path/'scores.npy').stat().st_mtime_ns)

    def preflight(self,r,paths):
        plan=input_plan.resolve(r,paths)
        report=input_plan.validate(r,plan)
        if report['ok']:
            with self.lock:self.plans[r.name]=(report['token'],plan)
        return report

    def start(self,r,action,previous,token=None):

        require(action in ('start','redo','verify'),'Unknown screen action.')
        with self.lock:
            require(not self.active,'A check is running. Wait for it to finish.')
            row=self.status(r)
            plan=None
            if action!='verify':
                seen,plan=self.plans.get(r.name,(None,None))
                require(bool(token) and seen==token,'Check the source folders before starting.')
                require(input_plan.inspect(r,plan)[1]==token,'Source files changed. Check them again.')
            if action=='start':require(not row['runs'],'A screen is already available. Use Redo screen to recompute it.')
            if action=='redo':require(row['runs'] and previous==row['runs'][0]['run'],'The result changed. Refresh before redoing it.')
            self.errors.pop(r.name,None)
            self.active=dict(name=r.name,action=action,percent=0,message='Starting',started=now())
            self.job=threading.Thread(target=self._run,args=(r,action,plan,token),daemon=True)
            self.job.start()
            return dict(started=True)

    def _run(self,r,action,plan,token):
        def progress(n,message):
            with self.lock:self.active={**self.active,'percent':n,'message':message}
        try:
            import fcntl
            self.root.mkdir(exist_ok=True,parents=True)
            with (self.root/'.busy').open('a') as f:
                try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:raise ValueError('Another server is already running a screen.')
                if action=='verify':
                    progress(10,'Checking adjacent measurements and ranks')
                    save_check(check(r),self.root)
                else:build(r,self.root,progress,plan,token)
        except Exception as ex:
            traceback.print_exc()
            with self.lock:
                self.errors[r.name]=str(ex)[:190] if isinstance(ex,ValueError) else 'Screen failed. See Terminal for details.'
        finally:
            with self.lock:
                self._memo.clear()
                self.active=None
