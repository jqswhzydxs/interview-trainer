"""D-011 public regressions. All DBs/images/archives are explicit temporary copies."""
from copy import deepcopy
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import hashlib
import json
import sqlite3
import zipfile
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.config import ROOT
from backend.db import writing, make_engine
from backend.review import events, registry
from backend.review.models import ReviewSchedule, MasteryOwner, LearningEvent
from backend.learning.models import LearningProgress
from backend.backup import service as backup


def payload(version=3, identity='q-fillable', status='mastered'):
    from backend.review.event_backup_v3 import empty_learning
    from backend.review.scheduler_profiles import LEGACY_PROFILE_ID
    state=dict(progress={identity:dict(viewed=True,status=status)},checkins=dict(version=1,records={}),daily={},preferences={})
    result=dict(format='interview-study-backup',version=version,exportedAt='2026-11-29T08:00:00Z',state=state)
    if version==2:
        result['learning']=dict(profiles=[registry.profiles()['fixed']],events=[],requests=[])
    elif version==3:
        state['progress'][identity].update(status_revision=0,status_owner='')
        result.update(learning=empty_learning(),scheduling_context=dict(active_profile_id=LEGACY_PROFILE_ID,
            active_profile_hash=registry.profiles()['fixed']['config_hash']))
    return result


def migrate(engine, monkeypatch, revision):
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+Path(engine.url.database).as_posix())
    command.downgrade(Config(str(ROOT/'alembic.ini')),revision)


@pytest.fixture
def public_0009_engine(public_engine, monkeypatch):
    """Keep the original 1C profile downgrade gate on its exact old head."""
    migrate(public_engine, monkeypatch, '0009')
    return public_engine


@pytest.mark.parametrize('observed,identity,empty',[
    ('2026-11-29',None,False),(None,None,False),('2026-11-25',None,False),
    ('2026-11-29','q-late',False),('2026-11-29','q-empty',False),
    (None,'q-empty',True),('2026-11-29',None,True)])
def test_acc001_rebuild_persists_same_cutoff_all_fixed_fields(public_engine,monkeypatch,observed,identity,empty):
    from backend.review import service, replay
    from backend.review.facts import project, read_events
    from backend.review.domain import summarize
    monkeypatch.setattr(service,'today',lambda:'2026-11-29')
    with writing(public_engine) as session:
        if not empty:
            for uid,day in [('q-late','2026-11-25'),('q-late','2026-11-26'),('q-early','2026-11-20')]:
                events.append(session,uid,'legacy_checkin',day,source='legacy-import',historical_key=uid+day)
        replay.rebuild(session,identity,day=observed)
        facts=project(read_events(session))
        expected_ids={identity} if identity else set(facts)
        plans={r.question_id:r for r in session.scalars(select(ReviewSchedule))}
        assert set(plans)==expected_ids
        for uid in expected_ids:
            expected=summarize(facts.get(uid,{}),observed or '2026-11-29')
            row=plans[uid]
            assert (row.count,row.next_date,row.stage,row.last_date)==(
                expected['count'],expected['nextDate'],expected['stage'],expected['lastDate'])
        if not empty and observed=='2026-11-29' and identity in (None,'q-late'):
            assert (plans['q-late'].count,plans['q-late'].next_date)==(2,'2026-11-28')


def test_acc001_default_cutoff_is_captured_once_across_midnight(public_engine,monkeypatch):
    from backend.review import service,replay
    clock=iter(['2026-11-29','2026-11-30'])
    monkeypatch.setattr(service,'today',lambda:next(clock,'2026-11-30'))
    with writing(public_engine) as session:
        for identity in ('q-a','q-z'):
            events.append(session,identity,'legacy_checkin','2026-11-30',source='legacy-import',historical_key=identity)
        replay.rebuild(session)
        assert [(r.count,r.next_date,r.stage,r.last_date) for r in session.scalars(select(ReviewSchedule).order_by(ReviewSchedule.question_id))]==[(0,None,0,None),(0,None,0,None)]


@pytest.mark.parametrize('version',[1,2,3])
@pytest.mark.parametrize('target,want,new_learning',[
    ('view-only','mastered',1),('manual-clear','',0),('nonempty','weak',0),('local-owner','weak',0)])
def test_acc002_import_fills_only_mergeable_empty_mastery(public_engine,version,target,want,new_learning):
    from backend.learning.service import progress_action
    source=payload(version)
    with writing(public_engine) as session:
        progress_action(session,'q-fillable','view')
        if target=='manual-clear':progress_action(session,'q-fillable','clear')
        elif target=='nonempty':
            session.get(LearningProgress,'q-fillable').status='weak'
        elif target=='local-owner':
            from backend.review.service import act
            act(session,'q-fillable','checkin')
            act(session,'q-fillable','forget')
        owner=session.get(MasteryOwner,'q-fillable')
        before_owner=(owner.status_revision,owner.status_owner) if owner else None
    with Session(public_engine) as session:
        report=backup.preview(session,source)
        assert report['newLearning']==new_learning
    with writing(public_engine) as session:
        result=backup.merge(session,source,backup.fingerprint(source),expected_target=report['target_digest'])
        assert result['newLearning']==new_learning
    with Session(public_engine) as session:
        assert session.get(LearningProgress,'q-fillable').status==want
        owner=session.get(MasteryOwner,'q-fillable')
        if target=='local-owner':assert (owner.status_revision,owner.status_owner)==before_owner
        assert backup.preview(session,source)['newLearning']==0


def test_acc005_registered_profile_refuses_incompatible_downgrade(public_0009_engine,monkeypatch):
    with writing(public_0009_engine) as session:registry.initialize(session)
    with pytest.raises(RuntimeError,match='配置|profile|兼容'):
        migrate(public_0009_engine,monkeypatch,'0008')
    with Session(public_0009_engine) as session:
        assert session.connection().exec_driver_sql('SELECT version_num FROM alembic_version').scalar()=='0009'
        exported=backup.export(session)
        backup.normalize(exported)


def test_acc005_pure_legacy_downgrade_json_self_read_and_zip(public_engine,monkeypatch,tmp_path):
    from backend.images.storage import LocalImageStorage
    from backend.images.full_backup import export_full, restore_full
    with writing(public_engine) as session:
        events.append(session,'q-legacy','legacy_checkin','2026-11-20',source='legacy-import',historical_key='legacy')
        from backend.review.replay import rebuild
        rebuild(session,day='2026-11-29')
    migrate(public_engine,monkeypatch,'0008')
    with Session(public_engine) as session:
        exported=backup.export(session)
        assert exported['version']==2 and len(exported['learning']['profiles'])==1
        backup.normalize(exported)
        original=exported['learning']
    with writing(public_engine) as session:
        backup.merge(session,exported,backup.fingerprint(exported))
    archive=export_full(SimpleNamespace(engine=public_engine,storage=LocalImageStorage(tmp_path/'images')),tmp_path/'legacy.zip')
    with zipfile.ZipFile(archive) as z:assert json.loads(z.read('manifest.json'))['version']==1
    db,_=restore_full(archive,tmp_path/'restored')
    target=make_engine('sqlite:///'+db.as_posix())
    try:
        with Session(target) as session:
            restored=backup.export(session)
            backup.normalize(restored)
            assert restored['learning']==original
    finally:target.dispose()


def switch_command():
    from backend.review.offline_profiles import digest
    fixed,fsrs=registry.profiles()['fixed'],registry.profiles()['fsrs']
    p=dict(action='switch',request_key='switch-key',preview_token='source-preview',preview_digest='a'*64,ack_loss_digest='b'*64)
    receipt=dict(schema_version=1,source_profile_id=fixed['id'],source_profile_hash=fixed['config_hash'],target_profile_id=fsrs['id'],target_profile_hash=fsrs['config_hash'],source_policy_revision=0,result_policy_revision=1,confirmed_loss_digest='b'*64,input_hash='c'*64)
    return dict(request_key='switch-key',payload=p,receipt=receipt,payload_hash=digest(dict(payload=p,receipt=receipt)),event_ids=[],
        result=dict(changed=True,policy=dict(profile_id=fsrs['id'],profile_hash=fsrs['config_hash'],policy_revision=1)))


def legacy_event(eid='target',**overrides):
    return dict(event_id=eid,question_id='q-owner',event_type='legacy_checkin',occurred_at='2026-11-20T02:00:00Z',recorded_at='2026-11-20T02:00:00Z',local_day='2026-11-20',timezone='Asia/Singapore',time_precision='instant',source='api',profile_id='legacy-fixed-v1',bank_version_id=None,question_version_id=None,request_key=None,retracts_event_id=None,rating=None,prior_status='',**overrides)


def project_payload(source):
    from backend.review.event_backup_v3 import transport_records
    records=transport_records(source['learning'])
    source['state']['checkins']['records']={q:{d:dict(checked=r['checked'],forgotten=r['forgotten'],priorStatus=r['prior_status'] if r['forgotten'] else '') for d,r in days.items()} for q,days in records.items() if days}
    return source


@pytest.mark.parametrize('boundary',['archive','preview','combined','merge'])
def test_acc006_switch_key_cannot_own_event_archive_preview_or_atomic_merge(public_engine,boundary):
    from backend.review import event_backup_v3 as typed
    from backend.backup.v3 import target_digest
    source=payload()
    source['learning']['commands']=[switch_command()]
    event=legacy_event();event['request_key']='switch-key'
    source['learning']['events']=[event]
    # Correct projection is supplied without calling the validator under test.
    source['state']['checkins']['records']={'q-owner':{'2026-11-20':dict(checked=True,forgotten=False,priorStatus='')}}
    with Session(public_engine) as session:before=target_digest(session)
    with pytest.raises(ValueError,match='归属|关联|请求|命令'):
        if boundary=='archive':typed.validate(source['learning'])
        elif boundary=='preview':
            with Session(public_engine) as session:backup.preview(session,source)
        elif boundary=='combined':
            with Session(public_engine) as session:typed.combined(session,source['learning'])
        else:
            with writing(public_engine) as session:backup.merge(session,source,backup.fingerprint(source))
    with Session(public_engine) as session:assert target_digest(session)==before


@pytest.mark.parametrize('invalid',['early','day-retraction'])
def test_acc007_new_rating_retractions_keep_strict_time(public_engine,monkeypatch,invalid):
    from backend.review import online, event_backup_v3 as typed
    from tests.test_backup_v3 import rated_source
    identity,rating=rated_source(public_engine,monkeypatch)
    monkeypatch.setattr(online,'now',lambda:'2026-11-29T09:00:00Z')
    with writing(public_engine) as session:
        state=online.compute(online.capture(session),identity=identity)[identity]
        online.rate(session,identity,'retract',dict(request_key='valid-retract',observed_local_day=state['local_day'],
            expected_question_facts_hash=state['question_facts_hash'],expected_policy_revision=1),target=rating['event_ids'][0])
    with Session(public_engine) as session:learning=backup.export(session)['learning']
    retract=next(e for e in learning['events'] if e['event_type']=='retract')
    if invalid=='early':retract['occurred_at']='2026-11-29T07:59:59Z'
    else:retract.update(time_precision='day',occurred_at=None,timezone=None)
    with pytest.raises(ValueError,match='撤销不得早于|评分撤销时间'):
        typed.validate(learning)


@pytest.mark.parametrize('precision',['clock-rollback','day-retract','day-target'])
def test_acc007_legacy_v2_time_boundaries_roundtrip_unchanged(public_engine,precision):
    from backend.review import event_backup as old
    target=legacy_event()
    retract=deepcopy(target);retract.update(event_id='retraction',event_type='retract',retracts_event_id='target',occurred_at='2026-11-20T01:59:59Z',recorded_at='2026-11-20T01:59:59Z')
    selected=target if precision=='day-target' else retract if precision=='day-retract' else None
    if selected is not None:selected.update(time_precision='day',occurred_at=None,timezone=None)
    source=payload(2);source['learning']['events']=[target,retract]
    old.validate(source['learning'])
    with writing(public_engine) as session:
        report=backup.preview(session,source)
        backup.merge(session,source,report['digest'],expected_target=report['target_digest'])
    with Session(public_engine) as session:
        result=backup.export(session)
        assert result['learning']['events']==[target,retract]
        backup.normalize(result)


def corrupt_foreign_key(path):
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert not connection.execute('PRAGMA foreign_key_check').fetchall()
        assert connection.execute("UPDATE question_sources SET document_id='missing-public-document' WHERE rowid=(SELECT rowid FROM question_sources LIMIT 1)").rowcount==1
        connection.commit()
        assert connection.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert connection.execute('PRAGMA foreign_key_check').fetchall()


@pytest.mark.parametrize('version',[1,2])
def test_acc008_bad_nonlearning_fk_zip_is_never_published(public_engine,monkeypatch,tmp_path,version):
    from backend.images.storage import LocalImageStorage
    from backend.images.full_backup import export_full, restore_full
    if version==1:migrate(public_engine,monkeypatch,'0008')
    archive=export_full(SimpleNamespace(engine=public_engine,storage=LocalImageStorage(tmp_path/'images')),tmp_path/'original.zip')
    with zipfile.ZipFile(archive) as z:contents={n:z.read(n) for n in z.namelist()}
    db=tmp_path/'corrupt.db';db.write_bytes(contents['study.db']);corrupt_foreign_key(db)
    contents['study.db']=db.read_bytes();manifest=json.loads(contents['manifest.json'])
    assert manifest['version']==version
    manifest['database_sha256']=hashlib.sha256(contents['study.db']).hexdigest()
    contents['manifest.json']=json.dumps(manifest).encode()
    corrupt=tmp_path/'invalid-fk.zip'
    with zipfile.ZipFile(corrupt,'w') as z:
        for name,data in contents.items():z.writestr(name,data)
    with pytest.raises(ValueError,match='外键|foreign key'):
        restore_full(corrupt,tmp_path/'rejected')
    assert not (tmp_path/'rejected').exists()


@pytest.mark.parametrize('version',[1,2])
def test_acc008_confirm_rechecks_whole_database_and_keeps_pending(public_engine,monkeypatch,tmp_path,version):
    from backend.images.storage import LocalImageStorage
    from backend.images.full_backup import export_full, restore_full
    from backend.review.restore import status, confirm, is_pending
    if version==1:migrate(public_engine,monkeypatch,'0008')
    archive=export_full(SimpleNamespace(engine=public_engine,storage=LocalImageStorage(tmp_path/'images')),tmp_path/'valid.zip')
    path,_=restore_full(archive,tmp_path/'restored')
    corrupt_foreign_key(path)
    target=make_engine('sqlite:///'+path.as_posix())
    try:
        with Session(target) as session:context=status(session)
        with pytest.raises(ValueError,match='外键|foreign key'):
            with writing(target) as session:
                confirm(session,dict(request_key='confirm-bad-fk',restore_id=context['restore_id'],archive_sha256=context['archive_sha256']))
        assert is_pending(target)
        with Session(target) as session:assert status(session)['status']=='pending'
    finally:target.dispose()
