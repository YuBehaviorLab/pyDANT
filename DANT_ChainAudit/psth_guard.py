"""Filter training positives only. Never expose task responses as predictors."""
import base64
import json
from pathlib import Path
import numpy as np

THRESHOLD = 0.50
MIN_TRIALS = 12


def _payload(path):
    # Browser caches are JS assignments. Read the literal JSON, never execute scripts.
    return json.JSONDecoder().raw_decode(path.read_text().split('=', 1)[1].lstrip())[0]


def matched_psth(reference, names, i, j):
    """Mean of finite event r across identical adequately sampled conditions.

    The catalog has one block per correct cued condition plus optional display
    blocks (key=None). Averaging pooled or unmatched responses is prohibited.
    """
    folder = Path(reference) / "data"
    result = np.full(len(i), np.nan)
    if not len(i) or not (folder / "catalog.js").is_file():
        return result
    cat = _payload(folder / "catalog.js")
    if not np.array_equal(cat['mid'], np.arange(-295, 500, 10)) or cat['settings']['psth_sigma_ms'] != 25:
        raise ValueError("Expected prepared 10 ms PSTHs with 25 ms smoothing")
    lookup = {n:k for k,n in enumerate(names)}
    if len(lookup) != len(names):
        raise ValueError("Duplicate PSTH unit")
    seen = set()
    sums = np.zeros(len(i))
    counts = np.zeros(len(i), dtype=int)
    groups = {}
    for day, session in cat['sessions'].items():
        if Path(day).name != day:
            raise ValueError('Invalid session')
        ids = session['ids']
        units = [cat['units'][k] for k in ids]
        if any(u['date'] != day or u['row'] != row or u['name'] in seen
               for row, u in enumerate(units)):
            raise ValueError("Invalid PSTH identity in " + day)
        seen.update(u['name'] for u in units)
        which = np.asarray([lookup.get(u['name'], -1) for u in units])
        keep = which >= 0
        if not keep.any():
            continue
        conditions = session['conditions']
        keys = [(k,tuple(v['key'])) for k,v in enumerate(conditions)
                if v['key'] and v['n'] >= MIN_TRIALS and v['key'][3] > 0]
        if not keys:
            continue
        data = _payload(folder / ('session_' + day + '.js'))
        rate = np.frombuffer(base64.b64decode(data['rates'], validate=True), dtype='<f4')
        rate = rate.reshape(len(ids),len(conditions),3,len(cat['mid']))
        for col, key in keys:
            z = rate[keep, col].astype(float)
            z -= z.mean(-1, keepdims=True)
            mag = np.linalg.norm(z, axis=-1, keepdims=True)
            z = np.divide(z, mag, out=np.full_like(z, np.nan), where=mag>1e-10)
            groups.setdefault(key, []).append((which[keep], z))
    if not set(names) <= seen:
        raise ValueError("PSTH identity missing from catalog")
    for blocks in groups.values():
        if len(blocks)<2:
            continue
        idx = np.concatenate([v[0] for v in blocks])
        rows = np.full(len(names),-1,dtype=int)
        rows[idx] = np.arange(len(idx))
        z = np.concatenate([v[1] for v in blocks])
        ok = np.flatnonzero((rows[i]>=0) & (rows[j]>=0))
        for start in range(0,len(ok),2048):
            subset=ok[start:start+2048]
            r = np.einsum("ijk,ijk->ij", z[rows[i[subset]]], z[rows[j[subset]]])
            sums[subset] += np.nansum(np.clip(r,-1,1),axis=1)
            counts[subset] += np.isfinite(r).sum(axis=1)
    return np.divide(sums,counts,where=counts>0,out=result)


def guard(valid, same, psth):
    """psth is the vector for valid same-track pairs only. Controls stay unchanged."""
    eligible = valid & same
    if psth.shape != (int(eligible.sum()),):
        raise ValueError("PSTH label length mismatch")
    take = np.isfinite(psth) & (psth >= THRESHOLD)
    selected = valid.copy()
    selected[eligible] = take
    return selected, dict(threshold=THRESHOLD, before=len(psth), kept=int(take.sum()),
                          low=int((np.isfinite(psth) & ~take).sum()),
                          missing=int((~np.isfinite(psth)).sum()),
                          controls=int((valid & ~same).sum()))
