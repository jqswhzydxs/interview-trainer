"""Public, isolated v3 transport regressions; never opens the default database."""
from copy import deepcopy
import pytest


def test_v3_empty_round_trip_and_closed_schema(public_engine):
    from sqlalchemy.orm import Session
    from backend.backup import service
    from backend.review.event_backup_v3 import validate
    with Session(public_engine) as session:
        payload = service.export(session)
        assert payload['version'] == 3
        validate(payload['learning'])
        changed = deepcopy(payload['learning'])
        changed['surprise'] = True
        with pytest.raises(ValueError):
            validate(changed)


def test_real_1a_v2_archive_remains_readable_and_lossless_at_new_head(public_engine):
    import json
    from pathlib import Path
    from sqlalchemy.orm import Session
    from backend.db import writing
    from backend.backup import service
    from backend.review import online
    payload = json.loads((Path(__file__).parent/'fixtures/public-1a-v2.json').read_text(encoding='utf-8'))
    assert payload['version'] == 2
    with writing(public_engine) as session:
        service.merge(session, payload, service.fingerprint(payload))
    with Session(public_engine) as session:
        restored = service.export(session)
        assert restored['version'] == 3
        for key in ('events', 'requests'):
            assert restored['learning'][key] == payload['learning'][key]
        assert online.policy(session)['profile_id'] == 'legacy-fixed-v1'


def test_v3_http_import_requires_target_snapshot_and_rejects_stale_preview(public_engine):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    with TestClient(create_app(public_engine)) as client:
        payload = client.get('/api/backup/export').json()
        preview = client.post('/api/backup/preview', json=dict(payload=payload)).json()
        body = dict(payload=payload, digest=preview['digest'])
        assert client.post('/api/backup/import', json=body).status_code == 422
        identity = client.get('/api/catalog/bootstrap').json()['questions'][0]['id']
        client.post('/api/learning/'+identity+'/progress', json=dict(action='weak')).raise_for_status()
        body['target_digest'] = preview['target_digest']
        assert client.post('/api/backup/import', json=body).status_code == 422
        fresh = client.post('/api/backup/preview', json=dict(payload=payload)).json()
        body['target_digest'] = fresh['target_digest']
        client.post('/api/backup/import', json=body).raise_for_status()


def test_v3_preview_binds_target_and_import_does_not_activate_source(public_engine):
    from sqlalchemy.orm import Session
    from backend.db import writing
    from backend.learning.models import LearningProgress
    from backend.backup import service
    with Session(public_engine) as session:
        payload = service.export(session)
        preview = service.preview(session, payload)
    with writing(public_engine) as session:
        session.add(LearningProgress(question_id='q-preview-change', viewed=True, status=''))
    with writing(public_engine) as session:
        with pytest.raises(ValueError, match='目标|变化'):
            service.merge(session, payload, preview['digest'], expected_target=preview['target_digest'])


def test_v3_rating_and_switch_validation_rejects_incomplete_command():
    from backend.review.event_backup_v3 import validate, empty_learning
    learning = empty_learning()
    learning['commands'].append(dict(request_key='switch', payload={}, payload_hash='0'*64,
                                     event_ids=[], result={}, receipt=None))
    with pytest.raises(ValueError):
        validate(learning)


def clone_public(public_baseline, tmp_path, name):
    import sqlite3
    from contextlib import closing
    from backend.db import make_engine
    database = tmp_path/name
    with closing(sqlite3.connect(public_baseline)) as source, closing(sqlite3.connect(database)) as target:
        source.backup(target)
    return make_engine('sqlite:///' + database.as_posix())


def rated_source(engine, monkeypatch):
    from sqlalchemy import select
    from backend.db import writing
    from backend.catalog.models import Question
    from backend.learning.models import AppSetting
    from backend.review import online
    from backend.review.registry import initialize, profiles
    monkeypatch.setattr(online, 'now', lambda: '2026-11-29T08:00:00+00:00')
    with writing(engine) as session:
        initialize(session)
        identity = session.scalar(select(Question.id).order_by(Question.id))
        profile = profiles()['fsrs']
        policy = dict(profile_id=profile['id'], profile_hash=profile['config_hash'], policy_revision=1)
        entry = session.get(AppSetting, online.POLICY_KEY)
        if entry:
            entry.value = policy
        else:
            session.add(AppSetting(key=online.POLICY_KEY, value=policy))
        session.flush()
        state = online.compute(online.capture(session))[identity]
        result = online.rate(session, identity, 'rating', dict(request_key='real-rating', rating=3,
            observed_local_day=state['local_day'], expected_question_facts_hash=state['question_facts_hash'], expected_policy_revision=1))
    return identity, result


def test_rating_commands_roundtrip_reject_tampering_and_do_not_activate_source(public_engine, public_baseline, tmp_path, monkeypatch):
    from sqlalchemy.orm import Session
    from backend.db import writing
    from backend.backup import service
    from backend.review import online
    from backend.review.event_backup_v3 import validate
    from backend.review.offline_profiles import digest
    identity, result = rated_source(public_engine, monkeypatch)
    with Session(public_engine) as session:
        payload = service.export(session)
    assert payload['learning']['commands'][0]['result'] == result
    target = clone_public(public_baseline, tmp_path, 'target.db')
    try:
        with writing(target) as session:
            service.merge(session, payload, service.fingerprint(payload))
            assert online.policy(session)['policy_revision'] == 0
            assert service.export(session)['learning'] == payload['learning']
        changed = deepcopy(payload['learning'])
        changed['commands'][0]['result']['state']['active_rating']['rating'] = 1
        with pytest.raises(ValueError, match='状态有效评分'):
            validate(changed)
        changed = deepcopy(payload['learning'])
        changed['commands'][0]['payload']['rating'] = 4
        command = changed['commands'][0]
        command['payload_hash'] = digest(dict(payload=command['payload'], receipt=None))
        with pytest.raises(ValueError, match='评分与事实'):
            validate(changed)
    finally:
        target.dispose()


def test_switch_receipt_closure_roundtrip_without_source_preview(public_engine, public_baseline, tmp_path):
    from sqlalchemy.orm import Session
    from backend.db import writing
    from backend.backup import service
    from backend.review.registry import initialize, profiles
    from backend.review.models import ReviewCommand
    from backend.review.offline_profiles import digest
    from backend.review import online
    fixed, fsrs = profiles()['fixed'], profiles()['fsrs']
    payload = dict(action='switch', request_key='source-switch', preview_token='expired-source-preview', preview_digest='a'*64, ack_loss_digest='b'*64)
    receipt = dict(schema_version=1, source_profile_id=fixed['id'], source_profile_hash=fixed['config_hash'], target_profile_id=fsrs['id'], target_profile_hash=fsrs['config_hash'], source_policy_revision=0, result_policy_revision=1, confirmed_loss_digest='b'*64, input_hash='c'*64)
    result = dict(changed=True, policy=dict(profile_id=fsrs['id'], profile_hash=fsrs['config_hash'], policy_revision=1))
    with writing(public_engine) as session:
        initialize(session)
        session.add(ReviewCommand(request_key='source-switch', payload=payload, receipt=receipt, payload_hash=digest(dict(payload=payload, receipt=receipt)), event_ids=[], result=result))
        session.flush()
        backup = service.export(session)
    target = clone_public(public_baseline, tmp_path, 'switch-target.db')
    try:
        with writing(target) as session:
            service.merge(session, backup, service.fingerprint(backup))
            assert online.policy(session)['profile_id'] == fixed['id']
            assert session.get(ReviewCommand, 'source-switch').receipt == receipt
        bad = deepcopy(backup)
        bad['learning']['profiles'] = [fixed]
        with Session(target) as session:
            with pytest.raises(ValueError, match='配置闭包'):
                service.preview(session, bad)
    finally:
        target.dispose()


def test_v1_independent_fact_survives_retracting_rating_shadow(public_engine, monkeypatch):
    from backend.db import writing
    from backend.backup import service
    from backend.review import online
    from backend.review.facts import active, read_events, project
    identity, result = rated_source(public_engine, monkeypatch)
    old = dict(format='interview-notebook-backup', version=1, state=dict(checkins=dict(version=1,
        records={identity: {'2026-11-29': {'checked': True}}})))
    with writing(public_engine) as session:
        service.merge(session, old, service.fingerprint(old))
        independent = [e for e in active(read_events(session, identity)) if e['event_type'] == 'legacy_checkin']
        assert len(independent) == 1
        state = online.compute(online.capture(session))[identity]
        online.rate(session, identity, 'retract', dict(request_key='real-retract', observed_local_day=state['local_day'],
            expected_question_facts_hash=state['question_facts_hash'], expected_policy_revision=1), target=result['event_ids'][0])
        assert project(read_events(session))[identity]['2026-11-29']['checked']
        service.export(session)


def test_source_mastery_owner_never_authorizes_local_undo(public_engine, public_baseline, tmp_path, monkeypatch):
    from sqlalchemy.orm import Session
    from backend.db import writing
    from backend.learning.models import LearningProgress
    from backend.review import service as review
    from backend.review.models import MasteryOwner, MasteryGuard
    from backend.backup import service
    monkeypatch.setattr(review, 'today', lambda: '2026-11-29')
    with writing(public_engine) as session:
        review.act(session, 'q-mastery-source', 'checkin')
        session.get(LearningProgress, 'q-mastery-source').status = 'mastered'
        review.act(session, 'q-mastery-source', 'forget')
        payload = service.export(session)
    assert payload['state']['progress']['q-mastery-source']['status_owner']
    target = clone_public(public_baseline, tmp_path, 'mastery-target.db')
    try:
        with writing(target) as session:
            service.merge(session, payload, service.fingerprint(payload))
            assert session.get(MasteryOwner, 'q-mastery-source').status_owner == ''
            assert session.query(MasteryGuard).count() == 1
            review.act(session, 'q-mastery-source', 'undo-forget')
            assert session.get(LearningProgress, 'q-mastery-source').status == 'weak'
    finally:
        target.dispose()
