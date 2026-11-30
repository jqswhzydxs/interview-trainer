"""Small 1B evidence bundles. Immutable publication, no database entry point."""
from contextlib import contextmanager
import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
from importlib import metadata
import json
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
from uuid import uuid4
from functools import wraps
from inspect import signature
import traceback
import re
from backend.review.offline_profiles import Profile, canonical, digest
from backend.review.offline_replay import load_snapshot, replay, SHADOW_MAPPING, SHADOW_HASH
from backend.review.offline_calendar import utc, singapore_zone

BASELINE_VERSION=2
BASELINE_FILES={'inputs/legacy.json','inputs/ratings.json','states.json','data-inventory.json','shadow-mapping.json','environment.json'}
BASELINE_FIELDS={'format','version','run_id','created_at','as_of','local_day','window_start','window_days','snapshot_hash',
                 'shadow_mapping_hash','source_hashes','files','code_hashes','fixed_business_hash','data','status'}


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    Path(path).write_text(json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def provenance():
    app=Path(__file__).resolve().parents[2]
    files=list(Path(__file__).parent.glob('*.py'))+[Path(__file__).with_name('fsrs_profile_v1.json'),app/'scripts/replay_learning.py',app/'backend/requirements.lock.txt']
    result=dict(code_hashes={p.relative_to(app).as_posix():sha(p) for p in files if p.is_file()},
                python=sys.version,executable=sys.executable,os=platform.platform(),machine=platform.machine(),processor=platform.processor(),
                packages=dict(sorted((d.metadata['Name'],d.version) for d in metadata.distributions())),
                concurrency=1,fuzz=False,random='none; synthetic generator uses deterministic arithmetic',cache='parsed immutable input; fresh derived states; warm modules')
    git=['git','-c','safe.directory='+app.parent.as_posix(),'-C',str(app.parent)]
    result['git_head']=subprocess.check_output(git+['rev-parse','HEAD'],text=True).strip()
    result['git_dirty']=bool(subprocess.check_output(git+['status','--porcelain'],stderr=subprocess.DEVNULL))
    return result


def inventory(snapshot):
    events=json.loads(snapshot.raw_events_json)
    from backend.review.offline_replay import active_ratings
    effective=active_ratings(events,snapshot.as_of)
    records=json.loads(snapshot.legacy_json)
    return dict(dataset_id=snapshot.dataset_id,nature=snapshot.nature,real_rating_count=len(effective) if snapshot.nature=='explicit-real' else 0,
                synthetic_rating_count=len(effective) if snapshot.nature=='synthetic' else 0,simulation_count=0,
                raw_events=len(events),raw_ratings=sum(e['kind']=='rating' for e in events),retractions=sum(e['kind']=='retract' for e in events),
                effective_ratings=len(effective),rating_counts={str(r):sum(e['rating']==r for e in effective) for r in (1,2,3,4)},
                uids=len(snapshot.uids),legacy_uids=len(records),legacy_day_rows=sum(len(d) for d in records.values()),
                snapshot_hash=snapshot.snapshot_hash,effective_events_hash=snapshot.effective_events_hash,
                events_after_cutoff=len(events)-len(json.loads(snapshot.events_json)),as_of=snapshot.as_of,local_day=snapshot.local_day,
                applicable_metrics=['replay correctness','next-due plan burden','overdue distribution','replay milliseconds'],
                missing=['real four-level follow-up / memory outcomes'] if snapshot.nature=='synthetic' else [])


def commit_bundle(stage, output):
    if output.exists():
        raise FileExistsError(output)
    stage.rename(output)


@contextmanager
def bundle(output):
    output=Path(output).resolve()
    if output.exists(): raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    stage=output.with_name('.'+output.name+'.failed-'+uuid4().hex[:12])
    stage.mkdir()
    try:
        yield stage
        commit_bundle(stage,output)
    except BaseException as error:
        write(stage/'failure.json',dict(status='failed; unpublished',error_type=type(error).__name__,error=str(error),output=str(output)))
        write(stage/'archive-status.json',dict(status='failed',missing=['successful publication']))
        seal(stage)
        raise


def capture_attempt(function):
    """Keep even preflight failures; CLI callers need no external capture service."""
    @wraps(function)
    def captured(*args,**kwargs):
        bound=signature(function).bind(*args,**kwargs)
        output=Path(bound.arguments['output']).resolve()
        parent=output.parent
        if 'baseline_path' in bound.arguments:
            base=Path(bound.arguments['baseline_path']).resolve().parent
            if output.is_relative_to(base): parent=base.parent
        parent.mkdir(parents=True,exist_ok=True)
        attempt=parent/('.'+output.name+'.attempt-'+uuid4().hex[:12])
        attempt.mkdir()
        started=datetime.now(timezone.utc).isoformat(); t0=time.perf_counter()
        record=dict(operation=function.__name__,arguments={k:str(v) for k,v in bound.arguments.items()},
                    command=[sys.executable,*sys.argv],cwd=str(Path.cwd()),started_at=started)
        try:
            result=function(*args,**kwargs)
            record.update(exit_code=0,status='ok')
            write(attempt/'archive-status.json',dict(status='complete',missing=[]))
            return result
        except BaseException as error:
            record.update(exit_code=1,status='failed')
            write(attempt/'failure.json',dict(error_type=type(error).__name__,error=str(error)))
            (attempt/'traceback.log').write_text(traceback.format_exc(),encoding='utf-8')
            write(attempt/'archive-status.json',dict(status='failed',missing=['successful operation']))
            raise
        finally:
            record.update(ended_at=datetime.now(timezone.utc).isoformat(),wall_seconds=time.perf_counter()-t0)
            write(attempt/'command.json',record)
            seal(attempt)
    return captured


def seal(folder, include_manifest=False):
    excluded={'checksums.sha256'} if include_manifest else {'manifest.json','checksums.sha256'}
    hashes={p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file() and p.name not in excluded}
    (folder/'checksums.sha256').write_text(''.join(f'{v}  {k}\n' for k,v in hashes.items()),encoding='utf-8')
    return hashes


def verify_manifest(path):
    """The independent list seals the completed body; manifest never hashes itself."""
    path=Path(path); folder=path.parent.resolve()
    def valid_hash(value): return isinstance(value,str) and re.fullmatch(r'[0-9a-f]{64}',value) is not None
    try:
        if path.name!='manifest.json': raise ValueError('Expected sealed manifest.json')
        sealed={}
        for line in (folder/'checksums.sha256').read_text(encoding='utf-8').splitlines():
            expected,relative=line.split('  ',1)
            if not valid_hash(expected) or relative in sealed: raise ValueError('Invalid/duplicate baseline seal entry')
            sealed[relative]=expected
        if set(sealed)!=BASELINE_FILES|{'manifest.json'}:
            raise ValueError('Missing baseline body seal or required files; freeze a new v2 baseline (v1 is unsupported)')
        for relative,expected in sealed.items():
            file=(folder/relative).resolve()
            if not file.is_relative_to(folder) or not file.is_file() or sha(file)!=expected:
                raise ValueError('Frozen baseline checksum mismatch: '+relative)
        manifest=read(path)
        if type(manifest) is not dict or set(manifest)!=BASELINE_FIELDS or manifest['format']!='learning-offline-baseline' or type(manifest['version']) is not int or manifest['version']!=BASELINE_VERSION:
            raise ValueError('Unsupported baseline schema; freeze a new v2 baseline, preserving old archives')
        if type(manifest['files']) is not dict or set(manifest['files'])!=BASELINE_FILES or any(manifest['files'][name]!=sealed[name] for name in BASELINE_FILES):
            raise ValueError('Required manifest file list does not match independent seal')
        if not isinstance(manifest['run_id'],str) or not manifest['run_id'] or manifest['status']!='frozen before candidate':
            raise ValueError('Invalid baseline run/status')
        utc(manifest['created_at'])
        cutoff=utc(manifest['as_of'])
        if cutoff.astimezone(singapore_zone()).date().isoformat()!=manifest['local_day']:
            raise ValueError('Baseline cutoff/local day mismatch')
        start=date.fromisoformat(manifest['window_start']); days=manifest['window_days']
        if start.isoformat()!=manifest['window_start'] or type(days) is not int or not 1<=days<=36500:
            raise ValueError('Invalid frozen window')
        start+timedelta(days=days-1)
        if any(not valid_hash(manifest[k]) for k in ('snapshot_hash','fixed_business_hash','shadow_mapping_hash')) or manifest['shadow_mapping_hash']!=SHADOW_HASH:
            raise ValueError('Invalid baseline hashes/mapping')
        for key in ('source_hashes','code_hashes'):
            values=manifest[key]
            if type(values) is not dict or not values or any(not isinstance(k,str) or not k or not valid_hash(v) for k,v in values.items()):
                raise ValueError('Invalid baseline source/code inventory')
        if manifest['code_hashes']!=read(folder/'environment.json')['code_hashes'] or manifest['data']!=read(folder/'data-inventory.json') or digest(read(folder/'shadow-mapping.json'))!=SHADOW_HASH:
            raise ValueError('Baseline inventory disagrees with manifest')
        if any(manifest['data'][k]!=manifest[k] for k in ('snapshot_hash','as_of','local_day')):
            raise ValueError('Baseline data/cutoff mismatch')
        fixed=read(folder/'states.json')
        if digest(fixed)!=manifest['fixed_business_hash'] or fixed['as_of']!=manifest['as_of'] or fixed['snapshot_hash']!=manifest['snapshot_hash'] or fixed['profile_id']!=SHADOW_MAPPING['id'] or fixed['profile_hash']!=SHADOW_HASH:
            raise ValueError('Fixed reference identity/cutoff mismatch')
        return manifest
    except (OSError,KeyError,TypeError,OverflowError) as error:
        raise ValueError('Incomplete/invalid sealed baseline; create a new v2 baseline') from error


def protect_output(output, inputs):
    output=Path(output).resolve()
    if any(Path(p).resolve().is_relative_to(output) for p in inputs):
        raise ValueError('Output would contain/replace source inputs')


@capture_attempt
def freeze(legacy_path, ratings_path, as_of, window_start, window_days, output):
    if type(window_days) is not int or not 1<=window_days<=36500:
        raise ValueError('Invalid reporting window')
    date.fromisoformat(window_start)+timedelta(days=window_days-1)
    protect_output(output,[legacy_path,ratings_path])
    source_hashes={str(Path(p).resolve()):sha(p) for p in (legacy_path,ratings_path)}
    backup=read(legacy_path); ratings=read(ratings_path)
    snapshot=load_snapshot(backup,ratings,as_of)
    result=replay(snapshot,None)  # no FSRS import or computation at this gate
    info=inventory(snapshot)
    with bundle(output) as stage:
        write(stage/'inputs/legacy.json',backup); write(stage/'inputs/ratings.json',ratings)
        write(stage/'states.json',result); write(stage/'data-inventory.json',info)
        write(stage/'shadow-mapping.json',SHADOW_MAPPING)
        env=provenance(); write(stage/'environment.json',env)
        files={name:sha(stage/name) for name in sorted(BASELINE_FILES)}
        manifest=dict(format='learning-offline-baseline',version=BASELINE_VERSION,run_id=Path(output).name,
                      created_at=datetime.now(timezone.utc).isoformat(),as_of=snapshot.as_of,local_day=snapshot.local_day,
                      window_start=window_start,window_days=window_days,snapshot_hash=snapshot.snapshot_hash,
                      shadow_mapping_hash=SHADOW_HASH,source_hashes=source_hashes,files=files,code_hashes=env['code_hashes'],
                      fixed_business_hash=digest(result),data=info,status='frozen before candidate')
        write(stage/'manifest.json',manifest)
        seal(stage,include_manifest=True)
        verify_manifest(stage/'manifest.json')
        if any(sha(p)!=h for p,h in source_hashes.items()): raise ValueError('Source input changed during freeze')
    return manifest


def distribution(states, uids, today, start, days):
    dates=[(date.fromisoformat(start)+timedelta(days=i)).isoformat() for i in range(days)]
    due={q:states[q]['due_day'] for q in uids}
    histogram={d:sum(v==d for v in due.values()) for d in dates}
    delays={q:(date.fromisoformat(today)-date.fromisoformat(d)).days for q,d in due.items() if d<today}
    buckets={'1-7':sum(1<=v<=7 for v in delays.values()),'8-30':sum(8<=v<=30 for v in delays.values()),'31+':sum(v>=31 for v in delays.values())}
    return dict(daily=histogram,peak=max(histogram.values()) if uids else None,
                overdue_count=len(delays) if uids else None,overdue_days=delays,overdue_buckets=buckets,
                overdue_fractions={k:v/len(uids) if uids else None for k,v in buckets.items()},
                due_today=sum(v==today for v in due.values()),not_due=sum(v>today for v in due.values()),
                outside_window={q:d for q,d in due.items() if d not in histogram})


def difference(a,b):
    return dict(baseline=a,candidate=b,delta=b-a if a is not None and b is not None else None,
                relative_change=(b-a)/a if a not in (None,0) and b is not None else None)


def metrics(fixed, candidate, today, start, days):
    fs=fixed['states']; cs=candidate['states']
    all_uids=set(fs)|set(cs)
    fq={q for q in fs if fs[q]['due_day'] is not None}; cq={q for q in cs if cs[q]['due_day'] is not None}
    common=sorted(fq&cq)
    coverage=dict(common=common,common_hash=digest(common),common_count=len(common),fixed_only=sorted(fq-cq),fsrs_only=sorted(cq-fq),
                  neither=sorted(all_uids-fq-cq),unconverted=sorted(q for q in cs if not cs[q].get('converted',False)),rejected=[])
    a=distribution(fs,common,today,start,days); b=distribution(cs,common,today,start,days)
    return dict(coverage=coverage,fixed=a,candidate=b,daily=[dict(day=d,**difference(a['daily'][d] if common else None,b['daily'][d] if common else None)) for d in a['daily']],
                comparison={k:difference(a[k],b[k]) for k in ('peak','overdue_count')},
                own_plan_coverage=dict(fixed=len(fq),fsrs=len(cq),total=len(all_uids)))


def write_csv(path,rows):
    rows=list(rows)
    if not rows: return
    with Path(path).open('w',encoding='utf-8',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)


@capture_attempt
def compare(baseline_path, config_path, output, warmup=2, repeats=10):
    baseline_path=Path(baseline_path).resolve(); base=baseline_path.parent
    protect_output(output,[baseline_path,config_path])
    if Path(output).resolve().is_relative_to(base): raise ValueError('Cannot publish inside frozen baseline')
    if type(warmup) is not int or not 0<=warmup<=100 or type(repeats) is not int or not 1<=repeats<=1000:
        raise ValueError('Invalid repetitions')
    manifest=verify_manifest(baseline_path); base_hash=sha(baseline_path); config_hash=sha(config_path)
    profile=Profile.create(read(config_path))
    snapshot=load_snapshot(read(base/'inputs/legacy.json'),read(base/'inputs/ratings.json'),manifest['as_of'])
    if snapshot.snapshot_hash!=manifest['snapshot_hash']: raise ValueError('Snapshot mismatch')
    current=provenance()
    if current['code_hashes']!=manifest['code_hashes']: raise ValueError('Code changed since baseline freeze; make a new paired baseline')
    fixed=read(base/'states.json')
    if digest(fixed)!=manifest['fixed_business_hash']: raise ValueError('Fixed reference mismatch')
    with bundle(output) as stage:
        from backend.review.fsrs_adapter import FSRSAdapter
        adapter=FSRSAdapter(profile)
        candidate=replay(snapshot,profile,adapter=adapter)
        candidate_hash=digest(candidate)
        write(stage/'states.json',candidate)
        write(stage/'profile.json',dict(id=profile.id,config_hash=profile.config_hash,config=profile.config))
        write(stage/'data-inventory.json',inventory(snapshot)); write(stage/'environment.json',current)
        result=metrics(fixed,candidate,snapshot.local_day,manifest['window_start'],manifest['window_days'])
        # Publish raw rows promptly: interruption must not erase prior measurements.
        timings=[]
        with (stage/'timings.jsonl').open('w',encoding='utf-8') as log:
            for index in range(warmup+repeats):
                order=('fixed','fsrs') if index%2==0 else ('fsrs','fixed')
                for algorithm in order:
                    t0=time.perf_counter_ns()
                    row=dict(algorithm=algorithm,iteration=index,warmup=index<warmup)
                    try:
                        value=replay(snapshot,profile if algorithm=='fsrs' else None,adapter=adapter if algorithm=='fsrs' else None)
                        output_hash=digest(value)
                        if output_hash!=(candidate_hash if algorithm=='fsrs' else manifest['fixed_business_hash']):
                            raise ValueError('Nondeterministic replay')
                        row.update(status='ok',output_hash=output_hash,error=None)
                    except Exception as error:
                        row.update(status='failed',output_hash=None,error=type(error).__name__+': '+str(error))
                    row['milliseconds']=(time.perf_counter_ns()-t0)/1_000_000
                    timings.append(row); log.write(canonical(row)+'\n'); log.flush()
        result.update(format='learning-offline-comparison',version=1,run_id=Path(output).name,baseline_run_id=manifest['run_id'],
                      baseline_manifest_hash=base_hash,profile_id=profile.id,config_hash=profile.config_hash,
                      snapshot_hash=snapshot.snapshot_hash,as_of=snapshot.as_of,data=inventory(snapshot),
                      candidate_business_hash=candidate_hash,timings=timings,memory_effect='not measured',
                      metric_scope='synthetic/observational next-due snapshot; not completed workload or recall benefit')
        result['timing_summary']={}
        for algorithm in ('fixed','fsrs'):
            values=[r['milliseconds'] for r in timings if r['algorithm']==algorithm and not r['warmup'] and r['status']=='ok']
            result['timing_summary'][algorithm]=dict(values_ms=values,successful=len(values),planned=repeats,
                median_ms=statistics.median(values) if values else None,min_ms=min(values) if values else None,max_ms=max(values) if values else None)
        result['layers']={}
        for name, uids in [('legacy_only',[q for q,s in candidate['states'].items() if not s['ratings']]),
                           ('explicit_rating',[q for q,s in candidate['states'].items() if s['ratings']])]:
            result['layers'][name]=metrics({'states':{q:fixed['states'][q] for q in uids}},{'states':{q:candidate['states'][q] for q in uids}},snapshot.local_day,manifest['window_start'],manifest['window_days'])
        write(stage/'report.json',result)
        write_csv(stage/'daily.csv',result['daily']); write_csv(stage/'timings.csv',timings)
        write_csv(stage/'due-plans.csv',({'question_uid':q,'fixed_due':fixed['states'][q]['due_day'],'fsrs_due':candidate['states'][q]['due_day'],'common':q in result['coverage']['common']} for q in sorted(candidate['states'])))
        write(stage/'archive-status.json',dict(status='complete',missing=[],memory_effect='not measured'))
        seal(stage)
        verify_manifest(baseline_path)
        if sha(baseline_path)!=base_hash or sha(config_path)!=config_hash: raise ValueError('Stale input/config; refusing publication')
        if any(r['status']!='ok' for r in timings): raise ValueError('Replay timing failure; see unpublished evidence')
    return result
