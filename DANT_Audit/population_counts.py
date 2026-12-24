"""Reproduce pre-review counts only. Independent of browser votes, no changes to source data."""
from pathlib import Path
from collections import defaultdict
import argparse
import csv
import json

import population
from measurements import ROOT
from audit_model import FILE, load_models

RULES=('80','90','95','98','99','hard')

def simulate(records, edges, rule):
    if rule not in RULES:
        raise ValueError(rule)
    hits=[e for e in edges if (e['hard'] if rule=='hard' else e['p']>int(rule)/100)]
    adj=defaultdict(set)
    for e in hits:
        a,b=e['a'],e['b']
        if a==b or records[a]['rat']!=records[b]['rat'] or records[a]['session']==records[b]['session']:
            raise ValueError('Check animal and sessions')
        adj[a].add(b)
        adj[b].add(a)
    lost={}
    for a in sorted(adj,key=lambda n:(-records[n]['total'],n)):
        if a in lost:
            continue
        for b in adj[a]:
            lost.setdefault(b,a)
    if set(lost).intersection(lost.values()) or any(a not in adj[b] for a,b in lost.items()):
        raise ValueError('Missing retained direct match')
    if any(e['a'] not in lost and e['b'] not in lost for e in hits):
        raise ValueError('Unresolved threshold pair')
    review=[e for e in edges if e['number'] and e['a'] not in lost and e['b'] not in lost]
    return hits,lost,review


def table(path,rows):
    with path.open('x',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def run(folder):
    bundle=load_models(FILE.stat().st_mtime_ns)
    manifest=population.manifest(ROOT/'Results/Fig_M2Ephys_SRTST/Data')
    if bundle['token']!=manifest['token']:
        raise ValueError('Rebuild the model for this selection.')
    units={r['name']:r for r in manifest['rows']}
    counts,validation,issues=[],[],[]
    for rat,m in bundle['rats'].items():
        v=m['validation']
        validation.append(dict(Rat=rat,Chain=m['model']['chain'],Control=m['model']['controls'],
             Prior=m['model']['prior'],AUC=v['auc'],HeldChain=v['held_chain'],HeldControls=v['held_controls'],
             HeldChainAbove95=v['thresholds']['0.95']['chain'],HeldControlsAbove95=v['thresholds']['0.95']['controls'],
             **m['stats']))
        issues.extend(dict(Rat=rat,UnitA=a,UnitB=b) for a,b in m['unscored'])
    details={}
    for rule in RULES:
        lost,rows={},[]
        for rat,m in bundle['rats'].items():
            hits,dropped,rest=simulate(units,m['edges'],rule)
            lost.update(dropped)
            stats=m['stats']
            counts.append(dict(Rat=rat,Mode=rule,Selected=stats['selected'],Auto=len(hits),
                InOriginal=sum(bool(e['number']) for e in hits),InQuick=sum(e['quick'] for e in hits),
                SharedDate=sum(e['overlap'] for e in hits),UniqueExcluded=len(dropped),CheckRest=len(rest),
                QuickRest=sum(e['quick'] for e in rest)))
            if rule in ('95','hard'):
                for status,candidates in [('Auto Same',hits),('Check rest',rest)]:
                    for e in candidates:
                        a,b=e['a'],e['b']
                        rows.append(dict(Rat=rat,Run=m['run'],OriginalPair=e['number'],List=status,
                                UnitA=a,UnitB=b,CorrectA=units[a]['total'],CorrectB=units[b]['total'],
                                Waveform_r=e['wf'],ACG_r=e['acg'],Corrected_um=e['um'],P_same=e['p'],SharedDate=e['overlap'],
                                DirectExclusion=dropped.get(a)==b or dropped.get(b)==a,
                                RetainedForA=dropped.get(a,a),RetainedForB=dropped.get(b,b)))
        if rule in ('95','hard'):
            details[rule]=rows
        print(rule,'labels',sum(z['Auto'] for z in counts if z['Mode']==rule),
              'excluded',len(lost),'kept',len(units)-len(lost),'check',sum(z['CheckRest'] for z in counts if z['Mode']==rule))
    folder.mkdir(exist_ok=False,parents=True)
    table(folder/'by_rat_and_threshold.csv',counts)
    table(folder/'model_validation.csv',validation)
    table(folder/'unscored_close_pairs.csv',issues)
    table(folder/'bayes95_pairs.csv',details['95'])
    table(folder/'hard_rule_pairs.csv',details['hard'])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    run(parser.parse_args().out)
