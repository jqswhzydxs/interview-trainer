"""Remaining frozen 2B contracts: authority, current facts and recovery closure."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from backend.db import writing, make_engine
from backend.main import create_app
from backend.knowledge import goals, path_service, service as knowledge
from backend.knowledge.path_errors import PathError
from backend.knowledge.path_models import CommandKey
from backend.knowledge.path_security import key_digest
from backend.knowledge.path_snapshot import read_snapshot, calculate
from backend.images.full_backup import export_full, restore_full
from backend.images.storage import LocalImageStorage
from backend.review import restore, online
from backend.resume.models import ResumeDocument, ResumeQuestion
from test_knowledge import entity, accept, relation, publish
from test_knowledge_lifecycle import resumes, question_row
from test_learning_path_goals import create, body, remove, AT, isolated_signing
from test_learning_path_snapshot import seeded_goal, requirement_ref, draft_for, all_rows
from test_learning_path_paging import paged, page
from test_review_online import switch, state, body as rating_body


def test_missing_goal_and_unsigned_preview_never_grant_compute(public_engine):
    with pytest.raises(PathError, match='GOAL_REQUIRED'):
        path_service.compute(public_engine, dict(scope='public'))
    draft, *_ = seeded_goal(public_engine)
    with Session(public_engine) as s: preview = goals.preview(s, 'public', draft, at=AT)
    before = all_rows(public_engine)
    # Previews are intentionally stateless: an unpersisted draft has no readable
    # goal. Do not disclose whether another scope issued a similar preview.
    with pytest.raises(PathError, match='GOAL_NOT_FOUND'):
        path_service.compute(public_engine, dict(scope='public', goal_id=preview['goal_id'], goal_revision_id='draft'))
    with TestClient(create_app(public_engine)) as client:
        rejected = client.post('/api/learning-path/goals/confirm', json=dict(body(preview), confirmed=False))
        assert rejected.status_code == 422
    assert all_rows(public_engine) == before


@pytest.mark.parametrize('validity,accepted,code', [('expired', True, 'GOAL_SOURCE_EXPIRED'),
    ('withdrawn', True, 'GOAL_SOURCE_WITHDRAWN'), ('unknown', False, 'GOAL_SNAPSHOT_CONFIRMATION_REQUIRED')])
def test_source_validity_is_distinct_from_manual_source_availability(public_engine, monkeypatch, validity, accepted, code):
    draft, *_ = seeded_goal(public_engine)
    draft['provenance'].update(validity=validity, accepted_snapshot_for_learning=accepted)
    goal, _ = create(public_engine, draft)
    monkeypatch.setattr(path_service, 'now', lambda: AT)
    before = all_rows(public_engine)
    with pytest.raises(PathError, match=code):
        path_service.compute(public_engine, dict(scope='public', goal_id=goal['id'], goal_revision_id=goal['current_revision']['id']))
    with Session(public_engine) as s:
        assert goals.get(s, goal['id'], 'public', history=True)['history'][0]['payload']['provenance']['validity'] == validity
    assert all_rows(public_engine) == before


def test_unreviewed_mapping_is_a_gap_never_a_published_fact(public_engine):
    requirement = entity(public_engine, '仅候选映射要求', 'requirement'); review = accept(public_engine, requirement)
    concept = entity(public_engine, '已审核概念'); accept(public_engine, concept)
    candidate = relation(public_engine, requirement, concept, 'covers')
    release = publish(public_engine)
    draft = draft_for(release, [requirement_ref(requirement, review)])
    before = all_rows(public_engine)
    result = calculate(read_snapshot(public_engine, 'public', draft, at=AT))
    assert result['path_ids'] == [] and result['unmapped_requirements'][0]['reason_codes'] == ['UNMAPPED_REQUIREMENT']
    assert candidate['id'] not in {e['id'] for e in result['reason_dag']['relations']}
    assert all_rows(public_engine) == before


@pytest.mark.parametrize('action', ['rate', 'retract'])
def test_real_rating_and_retraction_invalidate_continuation(paged, monkeypatch, action):
    monkeypatch.setattr(online, 'now', lambda: AT)
    with TestClient(create_app(paged['db'])) as client:
        switch(client)
        q = paged['question_id']
        if action == 'retract':
            client.post('/api/review/'+q+'/ratings', json=rating_body(state(client, q))).raise_for_status()
        first = page(paged)
        fresh = state(client, q)
        if action == 'rate':
            changed = client.post('/api/review/'+q+'/ratings', json=rating_body(fresh))
        else:
            changed = client.post('/api/review/'+q+'/ratings/'+fresh['active_rating']['event_id']+'/retract',
                json={k:v for k,v in rating_body(fresh).items() if k != 'rating'})
        changed.raise_for_status()
    with pytest.raises(PathError, match='PATH_INPUT_CHANGED'):
        page(paged, first['next_cursor'])


def private_goal(db):
    scope = 'resume:fixture-resume-a'
    concept = entity(db, '合成私有知识', scope=scope)
    question = entity(db, '合成私有题', 'resume_question', scope=scope,
                      external_id='fixture-private-question-a', sources=[])
    required = entity(db, '合成私有要求', 'requirement', scope=scope)
    for item in (concept, question): accept(db, item, scope=scope)
    reviewed = accept(db, required, scope=scope)
    for item in (required, question): accept(db, relation(db, item, concept, 'covers', scope=scope), 'relation', scope=scope)
    release = publish(db, scope)
    with Session(db) as session:
        graph = knowledge.graph(session, scope)
    draft = draft_for(release, [requirement_ref(required, reviewed)], scope, graph['public_base_release_id'])
    goal, _ = create(db, draft, scope)
    return goal, draft


def test_private_current_owner_content_and_exact_restore(resumes, monkeypatch):
    db, service = resumes
    public_draft, *_ = seeded_goal(db)
    public, _ = create(db, public_draft)
    goal, draft = private_goal(db)
    request = dict(scope=goal['scope'], goal_id=goal['id'], goal_revision_id=goal['current_revision']['id'])
    monkeypatch.setattr(path_service, 'now', lambda: AT)
    first = path_service.compute(db, request)
    row = first['steps'][0]
    assert row['action'] == 'read_only_gap' and row['evidence']['state'] == 'unknown'
    with writing(db) as s:
        q = s.get(ResumeQuestion, 'fixture-private-question-a'); old = q.answer; q.answer = '改变合成内容'
    changed = path_service.compute(db, request)
    assert changed['steps'][0]['question'] is None and changed['steps'][0]['evidence']['state'] == 'unknown'
    assert changed['steps'][0]['action'] == 'study_gap'
    with writing(db) as s: s.get(ResumeQuestion, 'fixture-private-question-a').answer = old
    assert path_service.compute(db, request)['steps'][0]['action'] == 'read_only_gap'
    # Exact restoration checks current identity/content; it proves no vanished
    # intermediate edit history. Foreign ownership never passes that check.
    with writing(db) as s: s.get(ResumeQuestion, 'fixture-private-question-a').resume_id = 'fixture-resume-b'
    assert path_service.compute(db, request)['steps'][0]['question'] is None
    with writing(db) as s: s.get(ResumeQuestion, 'fixture-private-question-a').resume_id = 'fixture-resume-a'
    for wrong_scope in ('public', 'resume:fixture-resume-b'):
        with TestClient(create_app(db)) as client:
            response = client.post('/api/learning-path/compute', json=dict(request, scope=wrong_scope))
            assert response.status_code == 404
            assert not any(value in response.text for value in ('合成私有', goal['id'], 'fixture-private-question-a'))
    with writing(db) as s: s.execute(delete(ResumeQuestion).where(ResumeQuestion.id == 'fixture-private-question-a'))
    deleted = path_service.compute(db, request)
    assert deleted['steps'][0]['question'] is None
    assert deleted['reason_dag']['relations']  # Same-owner historical audit retained.
    with Session(db) as s:
        assert goals.get(s, public['id'], 'public') == public
    service.delete('fixture-resume-a')
    with TestClient(create_app(db)) as client:
        assert client.post('/api/learning-path/compute', json=request).status_code == 404
    with Session(db) as s:
        assert goals.get(s, public['id'], 'public') == public
        assert s.get(ResumeDocument, 'fixture-resume-b') is not None


def test_private_copy_does_not_inherit_real_public_rating_or_mark(resumes, monkeypatch):
    db, _ = resumes
    public_draft, _, _, q = seeded_goal(db)
    with writing(db) as s:
        s.get(ResumeQuestion, 'fixture-private-question-a').source_question_id = q['id']
    goal, _ = private_goal(db)
    with TestClient(create_app(db)) as client:
        switch(client)
        for day in ('2026-11-30', '2026-12-01', '2026-12-02'):
            monkeypatch.setattr(online, 'now', lambda day=day: day+'T03:00:00Z')
            client.post('/api/review/'+q['id']+'/ratings', json=rating_body(state(client, q['id']))).raise_for_status()
        client.post('/api/learning/'+q['id']+'/progress', json=dict(action='mastered')).raise_for_status()
    monkeypatch.setattr(path_service, 'now', lambda: AT)
    public = calculate(read_snapshot(db, 'public', public_draft, at=AT))
    assert public['path_ids'] == [] and public['ready_annotations'][0]['evidence']['state'] == 'ready_by_rule'
    private = path_service.compute(db, dict(scope=goal['scope'], goal_id=goal['id'], goal_revision_id=goal['current_revision']['id']))
    row = private['steps'][0]
    assert row['action'] == 'read_only_gap' and row['evidence']['state'] == 'unknown'
    assert row['question']['memory'] is None and row['question']['evidence']['ratings'] == []
    assert row['can_produce_new_qualified_rating'] is False


def test_private_path_refuses_changed_public_base_without_automatic_rebase(resumes, monkeypatch):
    db, _ = resumes
    seeded_goal(db)
    goal, _ = private_goal(db)
    monkeypatch.setattr(path_service, 'now', lambda: AT)
    request = dict(scope=goal['scope'], goal_id=goal['id'], goal_revision_id=goal['current_revision']['id'])
    assert path_service.compute(db, request)['steps']
    publish(db)
    before = all_rows(db)
    with pytest.raises(PathError, match='PUBLIC_BASE_STALE'):
        path_service.compute(db, request)
    assert all_rows(db) == before


def test_restore_pre_create_backup_cannot_execute_an_old_accepted_command(public_engine, tmp_path):
    draft, *_ = seeded_goal(public_engine)
    service = SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path/'images'))
    archive = export_full(service, tmp_path/'before-create.zip')
    goal, command = create(public_engine, draft)
    remove(public_engine, goal)
    target, _ = restore_full(archive, tmp_path/'restore')
    restored = make_engine('sqlite:///'+target.as_posix())
    try:
        with Session(restored) as s: marker = restore.status(s)
        with writing(restored) as s:
            restore.confirm(s, dict(request_key='explicit-restore-confirmation', restore_id=marker['restore_id'], archive_sha256=marker['archive_sha256']))
        before = all_rows(restored)
        with pytest.raises(PathError, match='CONTEXT_CHANGED'):
            with writing(restored) as s: goals.confirm(s, 'create', command, at=AT)
        assert all_rows(restored) == before
    finally: restored.dispose()


@pytest.mark.parametrize('corruption', ['orphan_live', 'retired_linked'])
def test_corrupt_key_closure_rejected_at_export_staging_and_confirmation(public_engine, tmp_path, corruption):
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    service = SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path/'images'))
    good = export_full(service, tmp_path/'good.zip')
    restore_target, _ = restore_full(good, tmp_path/'restored-pending')
    def corrupt(db):
        with writing(db) as s:
            if corruption == 'orphan_live': s.add(CommandKey(key_digest='f'*64, guard_schema=1, state='live'))
            else: s.get(CommandKey, key_digest(command['request_key'])).state = 'retired'
    corrupt(public_engine)
    with pytest.raises(PathError): export_full(service, tmp_path/'rejected.zip')
    # Repack a deliberately corrupt DB with a truthful byte hash: validates
    # semantic closure rather than merely rejecting a stale ZIP checksum.
    with public_engine.connect() as connection:
        connection.exec_driver_sql('PRAGMA wal_checkpoint(FULL)')
    raw = Path(public_engine.url.database).read_bytes()
    bad = tmp_path/'corrupt.zip'
    with ZipFile(good) as source, ZipFile(bad, 'w') as target:
        for name in source.namelist():
            content = source.read(name)
            if name == 'study.db': content = raw
            if name == 'manifest.json':
                manifest = json.loads(content); manifest['database_sha256'] = sha256(raw).hexdigest()
                content = json.dumps(manifest).encode()
            target.writestr(name, content)
    with pytest.raises(PathError): restore_full(bad, tmp_path/'must-not-publish')
    assert not (tmp_path/'must-not-publish').exists()
    restored = make_engine('sqlite:///'+restore_target.as_posix())
    try:
        corrupt(restored)
        with Session(restored) as s: marker = restore.status(s)
        before = all_rows(restored)
        with pytest.raises(PathError):
            with writing(restored) as s:
                restore.confirm(s, dict(request_key='must-not-confirm', restore_id=marker['restore_id'], archive_sha256=marker['archive_sha256']))
        with Session(restored) as s: assert restore.status(s)['status'] == 'pending'
        assert all_rows(restored) == before
    finally: restored.dispose()
