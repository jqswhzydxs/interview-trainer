import json
from pathlib import Path
from copy import deepcopy
import pytest

from backend.review import offline_report as report
from backend.review.offline_profiles import Profile, digest
from backend.review.offline_replay import load_snapshot, replay
from test_learning_replay import backup, dataset, event, snap


def inputs(tmp_path):
    old=tmp_path/'old.json'; ratings=tmp_path/'ratings.json'
    old.write_text(json.dumps(backup({'q-legacy':{'2026-11-20':dict(checked=True,forgotten=False)}})))
    ratings.write_text(json.dumps(dataset([event('a','2026-11-29',1),event('b','2026-11-29',3,uid='q-good')])))
    cfg=tmp_path/'config.json'; cfg.write_text(json.dumps(Profile.approved().config))
    return old,ratings,cfg


def test_freeze_before_candidate_coverage_and_readonly(tmp_path,monkeypatch):
    old,ratings,cfg=inputs(tmp_path)
    before={p:p.read_bytes() for p in (old,ratings,cfg)}
    # Frozen fixed output must not execute a single FSRS review or connect to SQLite.
    from backend.review.fsrs_adapter import FSRSAdapter
    original=FSRSAdapter.review
    def forbidden(*args,**kwargs): raise AssertionError('unexpected FSRS calculation')
    monkeypatch.setattr(FSRSAdapter,'review',forbidden)
    monkeypatch.setattr('sqlite3.connect',lambda *a,**k: (_ for _ in ()).throw(AssertionError('DB access')))
    baseline=tmp_path/'baseline'
    report.freeze(old,ratings,'2026-12-31T15:59:59Z','2027-01-01',30,baseline)
    fixed=(baseline/'states.json').read_bytes()
    monkeypatch.setattr(FSRSAdapter,'review',original)
    candidate=tmp_path/'candidate'
    result=report.compare(baseline/'manifest.json',cfg,candidate,warmup=2,repeats=10)
    assert result['coverage']['fsrs_only']==['q-public']
    assert result['coverage']['common']==['q-good','q-legacy']
    assert len(result['timings'])==24
    assert all(row['status']=='ok' for row in result['timings'])
    assert len(result['daily'])==30
    assert result['memory_effect']=='not measured'
    assert (baseline/'states.json').read_bytes()==fixed
    assert {p:p.read_bytes() for p in before}==before
    assert (candidate/'checksums.sha256').is_file()
    with pytest.raises(FileExistsError): report.compare(baseline/'manifest.json',cfg,candidate)


def test_tamper_stale_input_failure_no_published_output(tmp_path):
    old,ratings,cfg=inputs(tmp_path); baseline=tmp_path/'baseline'
    report.freeze(old,ratings,'2026-12-31T15:59:59Z','2027-01-01',30,baseline)
    (baseline/'states.json').write_text('{}')
    with pytest.raises(ValueError): report.compare(baseline/'manifest.json',cfg,tmp_path/'bad')
    assert not (tmp_path/'bad').exists()
    assert list(tmp_path.glob('.bad.attempt-*/failure.json'))


def test_failed_publish_and_rebuild_rollback(tmp_path,monkeypatch):
    old,ratings,cfg=inputs(tmp_path); baseline=tmp_path/'baseline'
    report.freeze(old,ratings,'2026-12-31T15:59:59Z','2027-01-01',30,baseline)
    original=report.commit_bundle
    def fail(*a,**k): raise OSError('simulated disk failure')
    monkeypatch.setattr(report,'commit_bundle',fail)
    with pytest.raises(OSError): report.compare(baseline/'manifest.json',cfg,tmp_path/'failed',warmup=0,repeats=1)
    assert not (tmp_path/'failed').exists()
    assert list(tmp_path.glob('.*.failed-*/failure.json'))
    failure_dir=list(tmp_path.glob('.*.failed-*/failure.json'))[0].parent
    assert json.loads((failure_dir/'archive-status.json').read_text())['status']=='failed'
    assert 'failure.json' in (failure_dir/'checksums.sha256').read_text()
    monkeypatch.setattr(report,'commit_bundle',original)
    first=report.compare(baseline/'manifest.json',cfg,tmp_path/'first',warmup=0,repeats=1)
    second=report.compare(baseline/'manifest.json',cfg,tmp_path/'rebuilt',warmup=0,repeats=1)
    assert first['candidate_business_hash']==second['candidate_business_hash']
    # Functional rollback reads the frozen fixed output, without touching facts or the DB.
    assert json.loads((baseline/'states.json').read_text())['profile_id']=='fixed-rating-shadow-v1'


def test_common_empty_and_zero_denominator():
    a={'states':{'q-a':{'due_day':None}}}; b={'states':{'q-a':{'due_day':'2027-01-02'}}}
    result=report.metrics(a,b,'2026-12-31','2027-01-01',30)
    assert result['coverage']['common']==[]
    assert result['comparison']['peak']['delta'] is None
    assert all(row['delta'] is None for row in result['daily'])


def test_approved_public_fixture_is_reproducible(tmp_path):
    from scripts.build_fsrs_fixture import build
    old,ratings=build()
    fixture=Path(__file__).parent/'fixtures'
    assert old==json.loads((fixture/'public-1a-v2.json').read_text(encoding='utf-8'))
    assert ratings==json.loads((fixture/'fsrs-public-paired-v1.json').read_text(encoding='utf-8'))
    snapshot=load_snapshot(old,ratings,'2026-12-31T15:59:59Z')
    facts=report.inventory(snapshot)
    assert facts['uids']==200 and facts['raw_ratings']==800
    assert facts['retractions']==40 and facts['effective_ratings']==760
    assert facts['real_rating_count']==0


def test_cli_invalid_and_explicit_paths_only(tmp_path):
    import subprocess,sys
    script=Path(__file__).parents[1]/'scripts/replay_learning.py'
    noargs=subprocess.run([sys.executable,'-B',str(script)],capture_output=True,text=True)
    assert noargs.returncode==2
    old,ratings,cfg=inputs(tmp_path)
    cmd=[sys.executable,'-B',str(script),'freeze','--legacy-backup',str(old),'--rating-dataset',str(ratings),'--as-of','2026-12-31T15:59:59Z','--window-start','2027-01-01','--output',str(tmp_path/'cli-base')]
    assert subprocess.run(cmd,capture_output=True).returncode==0
    assert subprocess.run(cmd,capture_output=True).returncode==1


def test_config_changed_mid_calculation_rejects_publish(tmp_path,monkeypatch):
    old,ratings,cfg=inputs(tmp_path); baseline=tmp_path/'baseline'
    report.freeze(old,ratings,'2026-12-31T15:59:59Z','2027-01-01',30,baseline)
    original=report.replay
    def changed(*args,**kwargs):
        result=original(*args,**kwargs)
        cfg.write_text('{}')
        return result
    monkeypatch.setattr(report,'replay',changed)
    with pytest.raises(ValueError,match='Stale'):
        report.compare(baseline/'manifest.json',cfg,tmp_path/'stale',warmup=0,repeats=1)
    assert not (tmp_path/'stale').exists()


def test_full_public_dataset_incremental_and_config_upgrade():
    from backend.review.offline_replay import incremental
    fixture=Path(__file__).parent/'fixtures'
    old=json.loads((fixture/'public-1a-v2.json').read_text(encoding='utf-8'))
    ratings=json.loads((fixture/'fsrs-public-paired-v1.json').read_text(encoding='utf-8'))
    p=Profile.approved()
    before=load_snapshot(old,ratings,'2026-11-30T15:59:59Z')
    after=load_snapshot(old,ratings,'2026-12-31T15:59:59Z')
    prefix=replay(before,p); final=replay(after,p)
    assert incremental(prefix,after,p)==final
    unchanged=digest(final)
    cfg=p.config; cfg['desired_retention']=.95
    p2=Profile.create(cfg); upgraded=replay(after,p2)
    assert upgraded['profile_hash']!=final['profile_hash']
    assert all(s['state']['profile_hash']==p2.config_hash for s in upgraded['states'].values() if s['state'])
    assert digest(final)==unchanged


def test_benchmark_failure_keeps_every_measurement(tmp_path,monkeypatch):
    old,ratings,cfg=inputs(tmp_path); baseline=tmp_path/'baseline'
    report.freeze(old,ratings,'2026-12-31T15:59:59Z','2027-01-01',30,baseline)
    original=report.replay; calls=0
    def fail_one(*args,**kwargs):
        nonlocal calls
        calls+=1
        if calls==2: raise ValueError('injected measured replay failure')
        return original(*args,**kwargs)
    monkeypatch.setattr(report,'replay',fail_one)
    with pytest.raises(ValueError,match='Replay timing failure'):
        report.compare(baseline/'manifest.json',cfg,tmp_path/'measured-failure',warmup=0,repeats=2)
    folder=list(tmp_path.glob('.measured-failure.failed-*'))[0]
    rows=[json.loads(line) for line in (folder/'timings.jsonl').read_text().splitlines()]
    assert len(rows)==4 and sum(r['status']=='failed' for r in rows)==1
    assert all(r['milliseconds']>=0 for r in rows)
    assert json.loads((folder/'archive-status.json').read_text())['status']=='failed'


def test_shadow_c3_does_not_erase_independent_flags():
    legacy={'q-public':{'2026-11-20':dict(checked=True,forgotten=True)}}
    es=[event('a','2026-11-20',4),event('r','2026-11-20',target='a')]
    result=replay(snap(es,legacy),None)['states']['q-public']['legacy']
    assert result['count']==1 and result['nextDate']=='2026-11-21'
    # A later independent success cannot authorize an earlier Again.
    result=replay(snap([event('a','2026-11-19',1)],legacy),None)['states']['q-public']['legacy']
    assert result['kinds']=={'2026-11-20':'relearn'}
