"""Read the pinned per-rat estimates. Fail closed if selection or runs change."""
import json
import math
from pathlib import Path
from functools import lru_cache
from measurements import HERE
from investigation import digest
from rat_bayes import VERSION, RADIUS, predict

FILE=HERE/'results/rat_bayes_20261216/models.json'


@lru_cache(1)
def load_models(stamp):
    raw=json.loads(FILE.read_text())
    if raw['version']!=VERSION or raw['radius']!=RADIUS:
        raise ValueError('Model version changed')
    for f in ['rat_bayes.py','train_rat_bayes.py']:
        if digest(HERE/f)!=raw['code'][f]:
            raise ValueError('Model code changed')
    if raw['inputs']!=digest(HERE/'results/population_screen_20261216/inputs.json'):
        raise ValueError('Population inventory changed')
    raw['sha256']=digest(FILE)
    return raw


def bundle(store, token):
    try:
        raw=load_models(FILE.stat().st_mtime_ns)
        if token!=raw['token'] or set(store.rats)!=set(raw['rats']):
            raise ValueError('Selection or catalog changed')
        for name,u in raw['rats'].items():
            r=store.rats[name]
            _,info=store.read(r,u['run'])
            if (u['signature']!=r.meta['signature'] or info['fingerprint']!=u['fingerprint']
                or info['files']['scores.npy'][1]!=u['scores']):
                raise ValueError('Model inputs changed for '+name)
        return raw
    except (OSError,KeyError,IndexError,ValueError,TypeError):
        return {'error':'Automatic labels unavailable. Check the pinned selection, model and saved screens.'}


def pair_score(store,rat,model,i,j):
    if not model:
        return {'reason':'No compatible model'}
    i,j=rat.valid_index(i),rat.valid_index(j)
    a,b=rat.units[i],rat.units[j]
    if a['date']==b['date']:
        return {'reason':'Same session'}
    if a['shank']!=b['shank']:
        return {'reason':'Different shanks'}
    if a['track']==b['track']:
        return {'reason':'Same DANT track'}
    item=store.subject(rat,model['run']).lookup(i,j)
    if item is None:
        return {'reason':'Insufficient shared waveform coverage'}
    x=[float(item[k]) for k in ('wf','acg','dist')]
    if not all(map(math.isfinite,x)) or x[2]>=RADIUS:
        return {'reason':'Missing measurement or outside 100 µm'}
    return dict(p=float(predict(model['model'],[x])[0]),overlap=bool(item['conflict']),
                hard=x[0]>.9 and x[1]>.9 and x[2]<25)
