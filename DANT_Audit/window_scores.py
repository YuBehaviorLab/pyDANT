"""Serve the exact cluster-held-out models exported by DANT_ChainAudit."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import numpy as np
from waveform_windows import Windows, METHOD, check, digest
from rat_bayes import CUTS, RADIUS, predict

VERSION = "two-windows-38-psth-0.5-v1"


class Scorer:
    def __init__(self, rat):
        self.rat=rat
        self.windows=Windows(rat.folder,rat.names,[u['shank'] for u in rat.units])
        root=self.windows.root
        spec=json.loads((root/'model.json').read_text())
        check(spec['version']==VERSION and spec['threshold']==.5 and spec['method']==METHOD and
              spec['cuts']==CUTS and spec['radius']==RADIUS and spec['library']==digest(root/'metadata.json')
              and spec['folds']==digest(root/'folds.npz'), "Stale 38-site model. Refit this animal.")
        self.models=spec['fit']
        self.training=spec['training']
        self.fingerprint=digest(root/'model.json')
        with np.load(root/'folds.npz',allow_pickle=False) as z:
            index={n:k for k,n in enumerate(z['names'])}
            check(len(index)==len(rat.names)==len(z['names']) and set(rat.names)==index.keys(),"Model identity mismatch")
            order=np.array([index[n] for n in rat.names])
            self.folds,self.xy,self.acg=(z[k][order] for k in ('folds','xy','acg'))

    def score(self, i, j):
        rat=self.rat
        a,b=rat.units[i],rat.units[j]
        if a['shank']!=b['shank']:
            return dict(reason='Different shanks')
        pair=self.windows.pair(i,j)
        wf=pair['w']
        d=float(np.linalg.norm(self.xy[i]-self.xy[j]))
        r=float(np.clip(np.einsum('i,i',self.acg[i],self.acg[j]),-1,1))
        folds='-'.join(map(str,sorted(self.folds[[i,j]])))
        result=dict(wf=wf,acg=r if np.isfinite(r) else None,um=d if np.isfinite(d) else None,p=None,
                    overlap=bool(rat.days[a['track']] & rat.days[b['track']]), hard=False)
        if a['date']==b['date']:
            result['reason']='Same session'
        elif wf is None:
            result['reason']='Incomplete waveform coverage'
        elif not np.isfinite([d,r]).all() or d>=RADIUS:
            result['reason']='Missing measurement or outside 100 µm'
        else:
            result['hard']=wf>.90 and r>.90 and d<25
            if folds not in self.models:
                result['reason']='Insufficient independent training pairs'
            else:
                result['p']=float(predict(self.models[folds],[[wf,r,d]])[0])
        return result


@lru_cache(8)
def scorer(rat):
    return Scorer(rat)


def attach(rats, original, selection):
    """Validate each historical screen before adding the new review layer."""
    check('rats' in original,original.get('error','Missing selection'))
    signature=sha256(VERSION.encode())
    bundle=dict(version=VERSION,token=original['token'],radius=RADIUS,rats={})
    results={}
    for name,rat in rats.items():
        old=original['rats'][name]
        s=scorer(rat)
        screen=s.windows.root/'screen.json'
        data=json.loads(screen.read_text())
        candidates=Path(__file__).parent/'results'/name/old['run']/'candidates.csv'
        check(data['version']==VERSION and data['model']==s.fingerprint
              and data['original']==original['sha256'] and data['selection']==digest(selection)
              and data['run']==old['run'] and data['candidates']==digest(candidates)
              and data['training']==s.training, 'Refit the saved screen for '+name)
        signature.update(digest(screen).encode())
        bundle['rats'][name]=dict(run=old['run'],edges=data['edges'],stats=data['stats'],
                                  model=dict(chain=s.training['kept'],controls=s.training['controls']),
                                  training=s.training,folds=len(s.models))
        results[name]=data['screen']
    bundle['sha256']=signature.hexdigest()
    return bundle,results


def update(rows, scores):
    check(len(rows)==len(scores),'Saved pair list changed')
    for row, (w,r,d,p) in zip(rows,scores):
        for k,v in [('Waveform_r',w),('ACG_r',r),('Corrected_um',d)]:
            row[k]='' if v is None else str(v)
        row['bayes']=p
        row['P_same_38']='' if p is None else str(p)
        row['Waveform_method']=METHOD
    return rows
