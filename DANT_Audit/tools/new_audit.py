"""Set up a new, independent SRT study from the local DANT_Audit checkout.

Copies the review code and small study tables. Links the read-only recordings.
No refitting, screening, voting or edits to the app take place during setup.
"""
import argparse
import csv
from collections import Counter
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sys
import shutil
import uuid


def check(ok, why):
    if not ok:
        raise ValueError(why)


def read_csv(path, required):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        reader = csv.DictReader(stream)
        header = reader.fieldnames or []
        check(len(header) == len(set(header)), f'Duplicate column in {path}')
        missing = set(required.split()) - set(header)
        check(not missing, f'{path} missing columns {sorted(missing)}')
        for row in reader:
            check(None not in row and None not in row.values(), f'Bad CSV row {reader.line_num} in {path}')
            yield row


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def preflight(src):
    e = src/'Ephys'
    rats = {}
    for r in read_csv(src/'rats.csv', 'RatName ElectrodeType'):
        name = r['RatName']
        check(re.fullmatch(r'[A-Za-z][A-Za-z0-9-]*', name) and name not in rats,
              f'Use unique simple rat names. Check {name!r}')
        check(r['ElectrodeType'] in ['Neuropixels 1.0', 'Neuropixels 2.0'], f'Check probe for {name}')
        rats[name] = r['ElectrodeType']
        matches = [src/'ANMs'/v for v in (name, name+'M2') if (src/'ANMs'/v/'DANT_Output.csv').is_file()]
        check(len(matches) == 1, f'Expected one DANT_Output.csv for {name} under {src}/ANMs')
        for file in ('spikeInfo.mat', 'Waveforms.mat', 'Output.mat'):
            check((matches[0]/'DANT_Output'/file).is_file(), f'Missing {file} for {name}')
        print('Tracks:', matches[0], '(curated)' if (matches[0]/'DANT_Output_Curated.csv').exists() else '(original)')
    check(rats, 'Empty rats.csv')
    for file in ('SpikeTimes.bin','CorrectedWaveformsIndex.mat','CorrectedWaveforms.bin',
                 'ChannelLocations.bin','Waveforms.bin'):
        check((e/file).stat().st_size, f'Empty {e/file}')
    units = {}
    index = read_csv(e/'SpikeTimesIndex.csv', 'UnitName OffsetBytes NumSpikes')
    cols = 'RatName SessionName UnitName ClusterID ShankID Channel NumInChannel Unit Depth MeanFiringRate'
    length = (e/'SpikeTimes.bin').stat().st_size
    for u, i in zip(read_csv(e/'Units.csv', cols), index, strict=True):
        name, rat, day = u['UnitName'], u['RatName'], u['SessionName']
        check(i['UnitName'] == name, f'Spike index and Units.csv order differ at {name}')
        if rat not in rats:
            continue
        offset, count = int(i['OffsetBytes']), int(i['NumSpikes'])
        check(offset >= 0 and offset%8 == 0 and count >= 0 and offset+8*count <= length, f'Bad spike index for {name}')
        expected = f"{rat}_{day}_Ch{u['Channel']}_Unit{u['NumInChannel']}"
        check(name == expected and name not in units and re.fullmatch(r'\d{8}', day), f'Check unit/date {name}')
        units[name] = (rat, day, int(u['ClusterID']))
    days = {(r, d) for r,d,_ in units.values()}
    sessions = [(s['RatName'],s['SessionName']) for s in
                read_csv(e/'Sessions.csv','RatName SessionName Task TaskFamily') if s['RatName'] in rats]
    check(days <= set(sessions) and len(sessions) == len(set(sessions)), 'Check session coverage or duplicates')
    fields = 'RatName SessionName TrialID Task TaskFamily Performance FP PressTime TriggerTime ReleaseTime Cue CueTypes ExtraToneTimes ExtraToneVolume'
    check(next(read_csv(e/'Behavior.csv',fields), None), 'Empty Behavior.csv')
    counts, seen = Counter(), set()
    for row in read_csv(src/'Behavior_reviewed.csv','RatName SessionName TrialID Performance FP'):
        key = (row['RatName'],row['SessionName'])
        if key not in days:
            continue
        trial = key + (row['TrialID'],)
        check(row['TrialID'] and trial not in seen, f'Check trial ID {trial}')
        seen.add(trial)
        if row['Performance'] == 'Correct' and row['FP'] in ('750','1500'):
            counts[key + (row['FP'],)] += 1
    records, tracks = [], set()
    for k, orig in enumerate(read_csv(src/'selected.csv','UnitID ClusterID'),1):
        name = orig['UnitID']
        check(name in units, f'Selected ID absent from study catalog: {name}')
        rat, session, cluster = units[name]
        check(cluster == int(orig['ClusterID']) and (rat,cluster) not in tracks,
              f'Check ClusterID or duplicate representative: {name}')
        tracks.add((rat,cluster))
        n, m = [counts[rat,session,fp] for fp in ('750','1500')]
        check(n+m > 0, f'No reviewed 750/1500 ms correct trials: {name}')
        for key,val in [('Correct750',n),('Correct1500',m),('CorrectTotal',n+m)]:
            check(key not in orig or int(orig[key]) == val, f'{key} differs for {name}')
        records.append(dict(name=name,rat=rat,session=session,cluster=cluster,fp750=n,fp1500=m,
                            total=n+m,row=k,heat=None,fig=None,tone='Not tested',original=orig))
    check({r['rat'] for r in records} == set(rats), 'Each listed rat needs selected recordings')
    for name in rats:
        n = sum(r == name for r,d in days)
        check(n >= 2, f'Fewer than two sessions: {name}')
        print(name, sum(r==name for r,d,c in units.values()), 'catalog units,', n, 'sessions,',
              sum(r['rat']==name for r in records), 'selected')
    return rats, records


# In the study copy these functions supply the app with the frozen selection.
# Keep the original population.review_sets and snapshot, including track-ID checks.
FILES = ('selected.csv',)


def signature(data):
    return sha(data/'frozen.json')


@lru_cache(1)
def _load(data, stamp):
    state = json.loads((data/'frozen.json').read_text())
    check(stamp == signature(data) and state['input'] == sha(data/FILES[0]) and
          state['trials'] == sha(data.parents[2]/'m2_paper_project/ms_data/Behavior_reviewed.csv'),
          'Frozen selection or trial table changed. Start a fresh run.')
    return state


def manifest(data):
    return _load(data, signature(data))


def registry(data, stamp):
    rows = _load(data, stamp)['rows']
    units = [dict(UnitName=r['name'], ClusterID=r['cluster'], RatName=r['rat'],
                  SessionName=r['session'], selection=r['row']) for r in rows]
    return units, None, None, {r['name']:r['tone'] for r in rows}, []


def replace(path, old, new):
    body = path.read_text()
    check(body.count(old) == 1, f'App version differs. Inspect {path.name} before proceeding.')
    path.write_text(body.replace(old, new))


def setup(app, src, out, lib):
    check(not out.exists() and not out.is_symlink(), f'Use a new directory. Already present: {out}')
    check(not any(out.is_relative_to(p) for p in (app, src)), 'Use a destination outside the input and installed app')
    check((lib/'spikes/r_session.py').is_file(), 'Pass --m2py with the path to code/python/m2py')
    inputs = [src/f for f in ('selected.csv','rats.csv','Behavior_reviewed.csv','Ephys/Units.csv')]
    before = [sha(f) for f in inputs]
    rats, records = preflight(src)
    os.umask(0o077)
    out.mkdir(parents=True, exist_ok=False)
    dest = out/'DANT_Audit'
    for folder, patterns in (('', ['*.py','*.js','*.css','*.html','README.md']),
                              ('browser',['*.py','README.md']), ('browser/template',['*.js','*.css','*.html','*.py']),
                              ('features/code',['*.py']), ('psth',['*.py'])):
        (dest/folder).mkdir(parents=True,exist_ok=True)
        for pattern in patterns:
            for f in (app/folder).glob(pattern):
                if not f.name.startswith(('test_', 'verify_', 'replay_')):
                    shutil.copyfile(f,dest/folder/f.name)
    (out/'code/python/m2py/spikes').mkdir(parents=True)
    for fn in ('__init__.py','spikes/__init__.py','spikes/r_session.py'):
        shutil.copyfile(lib/fn,out/'code/python/m2py'/fn)
    (out/'data').mkdir()
    (out/'data/Ephys').symlink_to((src/'Ephys').resolve(), target_is_directory=True)
    if (src/'r_arrays').is_dir():
        (out/'data/r_arrays').symlink_to((src/'r_arrays').resolve(), target_is_directory=True)
    (out/'ANMs').symlink_to((src/'ANMs').resolve(), target_is_directory=True)
    ms = out/'m2_paper_project/ms_data'
    ms.mkdir(parents=True)
    data = out/'Results/Fig_M2Ephys_SRTST/Data'
    data.mkdir(parents=True)
    shutil.copyfile(src/'rats.csv',ms/'m2_ephys_rat_list.csv')
    shutil.copyfile(src/'Behavior_reviewed.csv',ms/'Behavior_reviewed.csv')
    shutil.copyfile(src/'selected.csv',data/FILES[0])
    check(before == [sha(f) for f in (data/FILES[0],ms/'m2_ephys_rat_list.csv',
                                      ms/'Behavior_reviewed.csv',out/'data/Ephys/Units.csv')],
          'Study tables changed during setup. Use a new output directory.')
    identity = sorted((r['name'],r['cluster'],r['fp750'],r['fp1500']) for r in records)
    frozen = dict(rows=records, token=hashlib.sha256(json.dumps(identity).encode()).hexdigest(),
                  sessions=len({(r['rat'],r['session']) for r in records}), warnings=[],
                  input=sha(data/FILES[0]),trials=sha(ms/'Behavior_reviewed.csv'))
    (data/'frozen.json').write_text(json.dumps(frozen)+'\n')
    (out/'rats.txt').write_text(''.join(r+'\n' for r in rats))
    shutil.copyfile(__file__, dest/'study_input.py')
    # Bind the optional macOS shortcut to the environment used to prepare this
    # study. No machine-specific interpreter path is stored in the repository.
    if sys.platform == 'darwin':
        launcher = dest/'Start 38-site audit.command'
        launcher.write_text(
            '#!/bin/zsh\nset -e\ncd "${0:A:h}"\nunset OPENAI_API_KEY\n'
            f'exec {shlex.quote(sys.executable)} -B -u server.py --windows --port 8776\n'
        )
        launcher.chmod(0o700)
    with (dest/'population.py').open('a') as f:
        f.write('\n# New-study input. No M2 figure or outcome tables required.\n'
                'from study_input import FILES, registry, manifest, signature\n')
    # The copied app always uses this private run, even after a Terminal restart.
    replace(dest/'features/code/common.py', 'ROOT = _find_root()', 'ROOT = HERE.parents[3]')
    # Never read an old M2 probe or infer motion when the intended DANT export is missing.
    p = dest/'browser/sources.py'
    replace(p, next(l for l in p.read_text().splitlines() if l.startswith('BASE=')), "BASE=ROOT/'ANMs'")
    replace(p, 'sites,contacts,waves,checks=from_r(u,rat)', "raise ValueError('Missing DANT export for '+rat)")
    # Pandas 3 may otherwise serialize these names as Python objects.
    replace(dest/'features/code/s01_unit_features.py', 'U.UnitName.values.astype(str)',
            'U.UnitName.to_numpy(dtype=str)')
    # Empty secondary tables occur frequently when only one rat is studied.
    for file, function in [('screen_population.py','write_table'),('population_counts.py','table')]:
        p = dest/file
        definition = next(l for l in p.read_text().splitlines() if l.startswith('def '+function+'('))
        replace(p,definition,definition+"\n    if not rows:\n        print('No rows, omitted:', path.name)\n        return")
    # Distinct review and edit keys for each new study, even if a port is reused.
    key = uuid.uuid4().hex
    substitutions = [('m2-pair-review-v1-',f'study-{key}-reviews-'), ('m2-track-edits-v1-',f'study-{key}-edits-'),
        ('M2 electrophysiology','New study · SRT'),('M2  ·  ${count(U.length)}','SRT  ·  ${count(U.length)}'),
        ('Units_M2_SRT_selected.csv','selected.csv'),('Units_M2_SRT_audited_kept.csv','audited_kept.csv'),
        ('M2_SRT_population_audit.csv','population_audit.csv'),('M2_SRT_screening_','screening_'),
        ('seven prepared rats','prepared rats'),('All seven rats','All study rats'),
        ('Step 4 recordings used for Step 7a','recordings in selected.csv'),('Step 4 SRT population','selected population'),
        ('Both selected in Step 4','Both in selected.csv'),('Step 4 list','selected list'),
        ('Step 4 #','Input #'),('Selected in Step 4','Selected'),('Step 7a ','Outcome ')]
    for file in ('browser/template/browser.js','activity_history.js','assistant.js','assistant.html',
                 'screens.js','screens.html','population.js'):
        p=dest/file
        body=p.read_text()
        for old,new in substitutions:
            body=body.replace(old,new)
        p.write_text(body)
    (out/'setup.json').write_text(json.dumps(dict(source=str(app),inputs=str(src),review_key=key,
        input_sha256={str(f.relative_to(src)):v for f,v in zip(inputs,before)},
        probes=rats,selected=len(records),selection=frozen['token'],
        scripts={str(p.relative_to(dest)):sha(p) for p in sorted(dest.rglob('*.py'))}),indent=2)+'\n')
    print('Ready:',dest)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--app', type=Path, default=Path(__file__).resolve().parents[1],
                     help='DANT_Audit source checkout (defaults to the parent of tools/)')
    for flag in ('input','out'):
        cli.add_argument('--'+flag,type=Path,required=True)
    cli.add_argument('--m2py',type=Path,help='Optional path to an alternative m2py session reader')
    args = cli.parse_args()
    app = args.app.expanduser().resolve()
    check((app/'train_rat_bayes.py').is_file(), 'Choose the DANT_Audit folder with train_rat_bayes.py')
    library = args.m2py or app/'support/m2py'
    setup(app,args.input.expanduser().resolve(),args.out.expanduser().resolve(),library.expanduser().resolve())
