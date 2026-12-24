"""Rebuild a proposal graph in Python, with a veto on overlapping session histories."""
import json
from collections import defaultdict
from functools import cached_property
import numpy as np
from history import clean
from sources import HERE, DEFAULT, signature, pd

class Subject:
    def __init__(self,rat,inventory):
        self.name=rat
        self.folder=HERE/'cache'/rat
        self.meta=json.loads((self.folder/'summary.json').read_text())
        if self.meta['signature']!=signature(inventory):
            raise ValueError(f'{rat} table changed. Rebuild with --prepare {rat}.')
        catalog=(self.folder/'data/catalog.js').read_text()
        self.catalog=json.loads(catalog.split('=',1)[1].strip().rstrip(';'))
        self.units=self.catalog['units']
        self.byname={u['name']:i for i,u in enumerate(self.units)}
        self.members=defaultdict(list)
        src=inventory.set_index('UnitName')
        if len(src)!=len(self.units) or set(src.index)!=set(self.byname):
            raise ValueError(f'{rat} unit membership changed. Rebuild its cache.')
        # ClusterID from the selected Units.csv is the authority for identity.
        clusters=src.loc[list(self.byname),'ClusterID'].to_numpy(int)
        for i,u in enumerate(self.units):
            if clusters[i]!=u['cluster']:raise ValueError('Track assignments changed. Rebuild the cache.')
            self.members[u['track']].append(i)
        self.tracks=np.array([u['track'] for u in self.units])
        self.days={k:{self.units[i]['date'] for i in ix} for k,ix in self.members.items()}
        self.counts=np.array([len(self.members[k]) for k in self.tracks])
        self.names=[u['name'] for u in self.units]

    def valid_index(self,i):
        i=int(i)
        if i<0 or i>=len(self.units):raise ValueError('Unknown unit')
        return i

    @cached_property
    def edges(self):
        with np.load(self.folder/'all_scored.npz') as archive:
            return {k:archive[k] for k in archive.files}

    @cached_property
    def spike_index(self):
        return pd.read_csv(DEFAULT.parent/'SpikeTimesIndex.csv').set_index('UnitName')

    def pair(self,req):
        """Explain the selected recordings even when a different pair represents these two tracks."""
        i,j=(self.valid_index(req[k]) for k in ('a','b'))
        if i==j:raise ValueError('Select two different recordings')
        a,b=self.units[i],self.units[j]
        days=sorted(self.catalog['sessions'])
        gap=abs(days.index(a['date'])-days.index(b['date']))
        d=float(np.linalg.norm(np.subtract(a['xy'][0],b['xy'][0])))
        common=sorted(self.days[a['track']] & self.days[b['track']])
        result=dict(gap=gap,dist=clean(d),coexist=common,same=a['track']==b['track'])
        if gap==0:
            spikes=np.memmap(DEFAULT.parent/'SpikeTimes.bin',dtype='<f8',mode='r')
            def times(name):
                r=self.spike_index.loc[name]
                k=int(r.OffsetBytes)//8
                return spikes[k:k+int(r.NumSpikes)]
            x,y=times(a['name']),times(b['name'])
            if not (np.all(np.diff(x)>=0) and np.all(np.diff(y)>=0)):
                x,y=np.sort(x),np.sort(y)
            result.update(exact=int(np.intersect1d(x,y).size),spikes=[len(x),len(y)],
                coincident={str(w):int((np.searchsorted(y,x+w,side='right')-np.searchsorted(y,x-w)).sum())
                 for w in (.1,.5,1,2)})
            result['reason']='Same session. Check the spike times for possible sorting splits.'
        elif result['same']:result['reason']='DANT already groups these two recordings.'
        elif a['shank']!=b['shank']:result['reason']='The two recordings are on different shanks.'
        elif gap>3:result['reason']='Outside the three-session search. Check intervening tracks.'
        elif d>=500:result['reason']='Outside the 500 µm search radius.'
        else:
            e=self.edges
            ix=np.flatnonzero((e['ia']==min(i,j))&(e['ib']==max(i,j)))
            if not len(ix):result['reason']='Too little shared waveform coverage for scoring.'
            else:
                k=int(ix[0])
                result.update({n:clean(e[n][k]) for n in ('wf_r','acg_r','psth_r','score','q_plus_one')})
                result['source']=str(e['source'][k])
                q=result['q_plus_one']
                if common:result['reason']='These original tracks coexist. They cannot form a conflict-free chain.'
                elif q is None:result['reason']='No empirical q+ estimate is available for this pair.'
                elif e['q_plus_one'][k]<.05:result['reason']='Meets the default pair threshold. Check the whole chain for competing links.'
                else:result['reason']='Below the evidence required by the default chain screen.'
        if a['shank']==b['shank'] and not common:
            graph=self.analyze(dict(scope='focus',seed=i,reviews=req.get('reviews',[])))
            result['chain']=next((g for g in graph['chains'].values()
                if a['track'] in g['tracks'] and b['track'] in g['tracks']),None)
        return result

    def analyze(self,req):
        e=self.edges
        seed=self.valid_index(req.get('seed',0))
        track=int(self.tracks[seed])
        tier=req.get('tier','likely')
        gap=int(req.get('gap',3))
        radius=float(req.get('radius',500))
        scope=req.get('scope','single')
        if not 1<=gap<=3 or not 0<radius<=500: raise ValueError('Choose a gap of 1–3 sessions and a distance up to 500 µm.')
        a,b=e['ia'],e['ib']
        fit=np.isfinite(e['score'])
        mask=(e['gap']<=gap)&(e['dist']<radius)
        if tier=='custom':
            mask &= (e['wf_r']>=float(req['wf']))&(e['acg_r']>=float(req['acg']))
            if req.get('needp',True):mask &= e['psth_r']>=float(req['psth'])
        else:
            q={'strong':.01,'likely':.05,'possible':.2}[tier]
            mask &= fit & ((e['q_plus_one']<q) | (e['tier']=='mixed?'))
        # Rerank the units, retain the strongest observation per distinct pair of tracks.
        order=np.flatnonzero(mask)
        value=np.where(fit,e['score'],e['wf_r'])
        order=order[np.argsort(-value[order],kind='stable')]
        best={}
        for n in order:
            x,y=sorted([int(self.tracks[a[n]]),int(self.tracks[b[n]])])
            if x==y: raise ValueError('Encountered a pair with the same original identity')
            if (x,y) not in best:best[(x,y)]=[n,0]
            best[(x,y)][1]+=1
        roots={k:k for k in self.days}
        members={k:{k} for k in self.days}
        dates={k:dict.fromkeys(v,k) for k,v in self.days.items()}
        avoid={k:set() for k in self.days}
        votes={}
        for r in req.get('reviews',[]):
            if r.get('a') not in self.byname or r.get('b') not in self.byname:continue
            x,y=sorted([self.units[self.byname[r[k]]]['track'] for k in ('a','b')])
            verdict=r.get('decision')
            if x!=y and verdict in ('Different','Unsure'):
                avoid[x].add(y)
                avoid[y].add(x)
            if verdict:votes[(x,y)]=verdict
        if scope not in ('single','all','focus','overlap'):raise ValueError('Unknown scope')
        sequence=[]
        for (x,y),(n,hits) in best.items():
            l,r=roots[x],roots[y]
            conflict=None
            if l==r:
                status='support'
            elif dates[l].keys() & dates[r].keys():
                status='overlap'
                overlap=min(dates[l].keys() & dates[r].keys())
                conflict=[next(i for i in self.members[z] if self.units[i]['date']==overlap)
                          for z in (dates[l][overlap],dates[r][overlap])]
            elif not avoid[l].isdisjoint(members[r]):
                status='held'
            else:
                status='suggested'
                if len(members[r])>len(members[l]):l,r=r,l
                for k in members[r]:roots[k]=l
                members[l].update(members.pop(r));dates[l].update(dates.pop(r));avoid[l].update(avoid.pop(r))
            sequence.append((x,y,n,hits,status,conflict))
        rows=[]; chains={}
        for x,y,n,hits,status,conflict in sequence:
            chained=roots[x]==roots[y]
            if scope=='single' and min(len(self.members[x]),len(self.members[y]))!=1:continue
            if scope=='focus' and track not in (x,y):continue
            if scope=='overlap' and not conflict: continue
            group=roots[x] if chained else None
            if group is not None and group not in chains:
                tracks=sorted(members[group],key=lambda z:min(self.days[z]))
                assert len(dates[group])==sum(len(self.members[z]) for z in tracks)
                chains[group]=dict(tracks=tracks,days=len(dates[group]))
            rows.append(dict(a=int(a[n]),b=int(b[n]),x=x,y=y,hits=hits,state=status,group=group,
                conflict=conflict,review=votes.get((x,y)),gap=int(e['gap'][n]),dist=clean(e['dist'][n]),
                wf=clean(e['wf_r'][n]),psth=clean(e['psth_r'][n]),acg=clean(e['acg_r'][n]),
                source=str(e['source'][n]),q=clean(e['q_plus_one'][n]),score=clean(e['score'][n])))
        rows.sort(key=lambda r:{'suggested':0,'support':1,'overlap':2,'held':3}[r['state']])
        return dict(rows=rows,chains=chains,singletons=self.meta['singletons'],tried=int(len(a)),
             proposals=sum(r['state']=='suggested' for r in rows),overlaps=sum(r['state']=='overlap' for r in rows))
