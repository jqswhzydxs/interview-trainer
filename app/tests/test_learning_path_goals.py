"""B4 persisted goal/idempotency contracts, exclusively isolated synthetic data."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import secrets
from types import SimpleNamespace
import pytest
from sqlalchemy import delete, event, inspect, select
from sqlalchemy.orm import Session
from backend.db import writing, make_engine
from backend.knowledge import goals
from backend.knowledge.path_models import Goal, GoalRevision, GoalReceipt, CommandKey
from backend.knowledge.path_security import incarnation, key_digest, reject_reserved, unsigned_payload
from backend.knowledge.path_errors import PathError
from backend.review import online, policy, service as review_service, restore
from backend.images.full_backup import export_full, restore_full, manifest_context
from backend.images.storage import LocalImageStorage
from backend.review.models import LearningEvent
from test_learning_path_snapshot import seeded_goal, draft_for, requirement_ref, all_rows
from test_knowledge import entity, accept, relation, publish
from test_knowledge_lifecycle import resumes

AT = '2026-12-02T04:00:00Z'


@pytest.mark.parametrize('race', ['same_delete', 'delete_vs_revise', 'delete_vs_create_retry'])
def test_concurrent_delete_commands_have_no_resurrection_or_partial_key(public_engine, race):
    from threading import Barrier
    draft, *_ = seeded_goal(public_engine)
    goal, original = create(public_engine, draft)
    deletion = body(delete_preview(public_engine, goal))
    if race == 'delete_vs_revise':
        changed = deepcopy(draft); changed['display_role'] = '并发目标修订'
        with Session(public_engine) as s:
            second = body(goals.preview(s, 'public', changed, identity=goal['id'],
                expected_revision_id=goal['current_revision']['id'], action='revise', at=AT))
        other_action = 'revise'
    elif race == 'delete_vs_create_retry':
        second, other_action = original, 'create'
    else:
        second, other_action = deletion, 'delete'
    barrier = Barrier(2)
    def worker(pair):
        action, payload = pair
        barrier.wait(timeout=10)
        try:
            with writing(public_engine) as s:
                return ('ok', goals.confirm(s, action, payload, identity=None if action == 'create' else goal['id'], at=AT))
        except PathError as error:
            return ('error', error.code)
    with ThreadPoolExecutor(max_workers=2) as pool:
        left, right = list(pool.map(worker, [('delete', deletion), (other_action, second)]))
    with Session(public_engine) as s:
        goals.validate_snapshot(s)
        remaining = s.get(Goal, goal['id'])
        guards = list(s.scalars(select(CommandKey)))
    if race == 'delete_vs_revise':
        assert sorted(r[0] for r in (left, right)) == ['error', 'ok']
        if left[0] == 'ok':
            assert right == ('error', 'GOAL_NOT_FOUND') and remaining is None
            assert all(g.state == 'retired' for g in guards)
        else:
            assert left == ('error', 'GOAL_REVISION_CHANGED') and remaining.revision_counter == 2
            assert all(g.state == 'live' for g in guards)
        assert len(guards) == 2
    else:
        assert left == ('ok', {'deleted': True}) or right == ('ok', {'deleted': True})
        assert remaining is None and len(guards) == 2 and all(g.state == 'retired' for g in guards)
        if race == 'same_delete':
            assert sorted(r[0] for r in (left, right)) == ['error', 'ok']
            assert ('error', 'REQUEST_KEY_RETIRED') in (left, right)


@pytest.fixture(autouse=True)
def isolated_signing(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')
    monkeypatch.setenv('LEARNING_PATH_CURSOR_SECRET', secrets.token_hex(32))
    monkeypatch.setenv('LEARNING_PATH_KEY_ID', 'isolated-test-key-v1')


def body(preview):
    return dict(scope=preview['scope'], request_key=preview['request_key'], preview=preview['preview'],
                confirmed=True, reviewer_label='明确工程模拟，非真人标签')


def create(db, draft, scope='public'):
    with Session(db) as s:
        p = goals.preview(s, scope, draft, at=AT)
    b = body(p)
    with writing(db) as s:
        result = goals.confirm(s, 'create', b, at=AT)
    return result, b


def delete_preview(db, goal):
    with Session(db) as s:
        return goals.preview(s, goal['scope'], identity=goal['id'],
            expected_revision_id=goal['current_revision']['id'], action='delete', at=AT)


def remove(db, goal):
    b = body(delete_preview(db, goal))
    with writing(db) as s:
        assert goals.confirm(s, 'delete', b, identity=goal['id'], at=AT) == dict(deleted=True)
    return b


def test_goal_create_retry_revision_and_closure(public_engine):
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    with writing(public_engine) as s:
        assert goals.confirm(s, 'create', command, at=AT) == goal
        goals.validate_snapshot(s)
    changed = deepcopy(command); changed['reviewer_label'] = '不同载荷'
    with pytest.raises(PathError, match='REQUEST_CONFLICT'):
        with writing(public_engine) as s:
            goals.confirm(s, 'create', changed, at=AT)
    draft['display_role'] = '新目标版本'
    with Session(public_engine) as s:
        p = goals.preview(s, 'public', draft, identity=goal['id'],
            expected_revision_id=goal['current_revision']['id'], action='revise', at=AT)
    with writing(public_engine) as s:
        updated = goals.confirm(s, 'revise', body(p), identity=goal['id'], at=AT)
        assert updated['revision_counter'] == 2
        goals.validate_snapshot(s)
        # Original result remains historical and never re-executes creation.
        assert goals.confirm(s, 'create', command, at=AT) == goal
    with Session(public_engine) as s:
        assert len(goals.get(s, goal['id'], 'public', history=True)['history']) == 2


@pytest.mark.parametrize('old_action', ['create', 'revise', 'delete'])
def test_delete_retires_all_old_commands_and_survives_new_engine(public_engine, old_action):
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    with Session(public_engine) as s:
        p = goals.preview(s, 'public', draft, identity=goal['id'],
            expected_revision_id=goal['current_revision']['id'], action='revise', at=AT)
    revision_body = body(p)
    with writing(public_engine) as s:
        goal = goals.confirm(s, 'revise', revision_body, identity=goal['id'], at=AT)
    deletions = [delete_preview(public_engine, goal), delete_preview(public_engine, goal)]
    delete_body = body(deletions[0])
    with writing(public_engine) as s:
        goals.confirm(s, 'delete', delete_body, identity=goal['id'], at=AT)
        goals.validate_snapshot(s)
    restarted = make_engine(str(public_engine.url))
    try:
        selected = {'create': command, 'revise': revision_body, 'delete': delete_body}[old_action]
        with pytest.raises(PathError, match='REQUEST_KEY_RETIRED'):
            with writing(restarted) as s:
                goals.confirm(s, old_action, selected, identity=None if old_action == 'create' else goal['id'], at=AT)
        with pytest.raises(PathError, match='GOAL_NOT_FOUND'):
            with writing(restarted) as s:
                goals.confirm(s, 'delete', body(deletions[1]), identity=goal['id'], at=AT)
        with Session(restarted) as s:
            assert list(s.scalars(select(Goal))) == []
            assert list(s.scalars(select(GoalRevision))) == []
            assert list(s.scalars(select(GoalReceipt))) == []
            assert [g.state for g in s.scalars(select(CommandKey))] == ['retired']*3
    finally:
        restarted.dispose()


@pytest.mark.parametrize('domain', ['knowledge', 'fixed', 'rating', 'policy', 'restore', 'events', 'json'])
def test_cross_command_key_reuse_rejected_even_with_feature_off(public_engine, monkeypatch, domain):
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    remove(public_engine, goal)
    monkeypatch.setenv('LEARNING_PATH_ENABLED', '0')
    key = command['request_key']
    before = all_rows(public_engine)
    with pytest.raises(PathError, match='REQUEST_KEY_RETIRED'):
        with writing(public_engine) as s:
            if domain == 'knowledge':
                from backend.knowledge.service import create_entity
                create_entity(s, dict(scope='resume:deleted', request_key=key))
            elif domain == 'fixed':
                review_service.act(s, 'nonexistent', 'checkin', key)
            elif domain == 'rating':
                online.rate(s, 'nonexistent', 'rating', dict(request_key=key))
            elif domain == 'policy':
                policy.confirm(s, dict(request_key=key))
            elif domain == 'restore':
                restore.confirm(s, dict(request_key=key, restore_id='x', archive_sha256='a'*64))
            elif domain == 'events':
                from backend.review.events import append
                append(s, 'q-not-present', 'legacy_checkin', '2026-12-02', request_key=key)
            else:
                from backend.review.event_backup_v3 import combined
                combined(s, dict(events=[], commands=[], requests=[dict(request_key=key)]))
    assert all_rows(public_engine) == before


def test_delete_failure_rolls_back_guards_content_and_delete_key(public_engine):
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    b = body(delete_preview(public_engine, goal))
    before = all_rows(public_engine)
    def fail_after_delete(conn, cursor, statement, parameters, context, many):
        if statement.startswith('DELETE FROM learning_path_goals'):
            raise RuntimeError('synthetic post-delete fault')
    event.listen(public_engine, 'after_cursor_execute', fail_after_delete)
    try:
        with pytest.raises(RuntimeError, match='synthetic post-delete fault'):
            with writing(public_engine) as s:
                goals.confirm(s, 'delete', b, identity=goal['id'], at=AT)
    finally:
        event.remove(public_engine, 'after_cursor_execute', fail_after_delete)
    assert all_rows(public_engine) == before
    with writing(public_engine) as s:
        assert goals.confirm(s, 'delete', b, identity=goal['id'], at=AT)['deleted']


def test_create_concurrency_and_signed_preview_cas(public_engine):
    draft, *_ = seeded_goal(public_engine)
    with Session(public_engine) as s:
        preview = goals.preview(s, 'public', draft, at=AT)
    command = body(preview)
    def worker():
        with writing(public_engine) as s:
            return goals.confirm(s, 'create', command, at=AT)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first, second = list(pool.map(lambda _: worker(), range(2)))
    assert first == second
    with Session(public_engine) as s:
        assert len(list(s.scalars(select(Goal)))) == 1
        stale = goals.preview(s, 'public', draft, at=AT)
    publish(public_engine)
    with pytest.raises(PathError, match='GOAL_GRAPH_STALE'):
        with writing(public_engine) as s:
            goals.confirm(s, 'create', body(stale), at=AT)


def test_guard_and_revision_immutable_constraints(public_engine):
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    from sqlalchemy.exc import IntegrityError
    for sql in ("DELETE FROM learning_path_command_keys", "UPDATE learning_path_command_keys SET guard_schema=2",
                "UPDATE learning_path_goal_revisions SET ordinal=10", "DELETE FROM learning_path_goal_receipts"):
        with pytest.raises(IntegrityError):
            with public_engine.begin() as conn:
                conn.exec_driver_sql(sql)
    remove(public_engine, goal)
    with pytest.raises(IntegrityError):
        with public_engine.begin() as conn:
            conn.exec_driver_sql("UPDATE learning_path_command_keys SET state='live'")


def test_new_preview_collision_refused_and_new_explicit_creation_is_distinct(public_engine, monkeypatch):
    from uuid import UUID
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    before = all_rows(public_engine)
    with monkeypatch.context() as patch:
        patch.setattr(goals, 'uuid4', lambda: UUID(command['request_key']))
        with pytest.raises(PathError, match='REQUEST_CONFLICT'):
            with Session(public_engine) as s:
                goals.preview(s, 'public', draft, at=AT)
    assert all_rows(public_engine) == before
    remove(public_engine, goal)
    new_goal, new_command = create(public_engine, draft)
    assert new_goal['id'] != goal['id'] and new_command['request_key'] != command['request_key']
    with Session(public_engine) as s:
        goals.validate_snapshot(s)


def test_owner_delete_retires_unlinked_guards_via_database_cascade(resumes):
    db, _ = resumes
    scope = 'resume:fixture-resume-a'
    required = entity(db, '合成私有要求', 'requirement', scope=scope)
    reviewed = accept(db, required, scope=scope)
    release = publish(db, scope)
    draft = draft_for(release, [requirement_ref(required, reviewed)], scope)
    goal, command = create(db, draft, scope)
    from backend.resume.models import ResumeDocument
    with writing(db) as s:
        s.execute(delete(ResumeDocument).where(ResumeDocument.id == 'fixture-resume-a'))
        s.flush(); goals.validate_snapshot(s)
    with Session(db) as s:
        guard = s.get(CommandKey, key_digest(command['request_key']))
        assert guard.state == 'retired'
        assert {c['name'] for c in inspect(s.connection()).get_columns('learning_path_command_keys')} == {
            'key_digest', 'guard_schema', 'state'}
        assert s.get(Goal, goal['id']) is None
    with pytest.raises(PathError, match='REQUEST_KEY_RETIRED'):
        with writing(db) as s:
            goals.confirm(s, 'create', command, at=AT)


def test_retired_only_zip_restore_pending_and_key_context(public_engine, tmp_path):
    draft, *_ = seeded_goal(public_engine)
    goal, command = create(public_engine, draft)
    with Session(public_engine) as s:
        unused = goals.preview(s, 'public', draft, at=AT)
        source_incarnation = incarnation(s)
    remove(public_engine, goal)
    service = SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path/'source-images'))
    archive = export_full(service, tmp_path/'retired-only.zip')
    restored_path, images = restore_full(archive, tmp_path/'restored')
    db = make_engine('sqlite:///'+restored_path.as_posix())
    try:
        with Session(db) as s:
            assert incarnation(s) != source_incarnation
            assert restore.status(s)['status'] == 'pending'
            context = manifest_context(db, '0011')
            assert context['minimum_reader'] == 'interview-study-reader-v5'
            assert context['required_capabilities'][-1] == 'learning-path-goals-v2'
            with pytest.raises(PathError, match='RESTORE_PENDING'):
                goals.preview(s, 'public', draft, at=AT)
            marker = restore.status(s)
        with writing(db) as s:
            restore.confirm(s, dict(request_key='new-restore-confirmation', restore_id=marker['restore_id'],
                                    archive_sha256=marker['archive_sha256']))
            goals.validate_snapshot(s)
        with pytest.raises(PathError, match='REQUEST_KEY_RETIRED'):
            with writing(db) as s:
                goals.confirm(s, 'create', command, at=AT)
        with pytest.raises(PathError, match='CONTEXT_CHANGED'):
            with writing(db) as s:
                goals.confirm(s, 'create', body(unused), at=AT)
    finally:
        db.dispose()
