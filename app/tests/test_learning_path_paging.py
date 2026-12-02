"""B5 observation anchor, current validity and API contracts in isolated DBs."""
from copy import deepcopy
import base64
import json
from types import SimpleNamespace
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import writing, make_engine
from backend.main import create_app
from backend.catalog.models import Question
from backend.learning.models import LearningProgress, AppSetting
from backend.knowledge import goals, path_service
from backend.knowledge.path_errors import PathError
from backend.knowledge.path_models import Goal
from backend.knowledge.path_security import canonical_bytes, unsigned_payload
from test_knowledge import entity, accept, relation, publish
from test_learning_path_snapshot import seeded_goal, all_rows
from test_learning_path_goals import create, remove, body, isolated_signing, AT


@pytest.fixture
def paged(public_engine, monkeypatch):
    draft, concept, required, question = seeded_goal(public_engine)
    ids = [concept['id']]
    for name in ('分支B', '分支C', '分支D', '断连目标X'):
        item = entity(public_engine, name); accept(public_engine, item); ids.append(item['id'])
        for a in (required, question):
            accept(public_engine, relation(public_engine, a, item, 'covers'), 'relation')
    release = publish(public_engine)
    draft['graph_release_id'] = release['release_id']
    goal, command = create(public_engine, draft)
    clock = {'at': AT}
    monkeypatch.setattr(path_service, 'now', lambda: clock['at'])
    request = dict(scope='public', goal_id=goal['id'], goal_revision_id=goal['current_revision']['id'], page_size=2)
    return dict(db=public_engine, draft=draft, goal=goal, command=command,
                request=request, ids=sorted(ids), clock=clock, question_id=question['id'])


def page(fixture, cursor=None):
    return path_service.compute(fixture['db'], dict(fixture['request'], **({'cursor': cursor} if cursor else {})))


def test_normal_three_pages_time_only_and_duplicate_cursor(paged):
    before = all_rows(paged['db'])
    first = page(paged)
    paged['clock']['at'] = '2026-12-02T04:01:00Z'
    second = page(paged, first['next_cursor'])
    paged['clock']['at'] = '2026-12-02T04:02:00Z'
    repeated = page(paged, first['next_cursor'])
    last = page(paged, second['next_cursor'])
    assert first['path_ids'] + second['path_ids'] + last['path_ids'] == paged['ids']
    assert (first['offset'], second['offset'], last['offset']) == (0, 2, 4)
    assert second['path_ids'] == repeated['path_ids']
    assert last['next_cursor'] is None
    assert len(set(first['full_path_ids'])) == 5
    for key in ('anchor_id', 'T0', 'D0', 'S0', 'input_digest', 'result_digest', 'validity_fingerprint'):
        assert first[key] == second[key] == last[key] == repeated[key]
    assert second['checked_at'] != first['checked_at']
    assert all_rows(paged['db']) == before


@pytest.mark.parametrize('field,value', [('T0', '2000-01-01T00:00:00Z'), ('next_offset', 4),
                                       ('scope', 'resume:other'), ('input_digest', 'a'*64)])
def test_cursor_tampering_never_grants_history_or_private_access(paged, field, value):
    first = page(paged)
    original = first['next_cursor']
    payload = unsigned_payload(original); payload[field] = value
    forged = base64.urlsafe_b64encode(canonical_bytes(payload)).rstrip(b'=').decode()+'.'+original.split('.')[1]
    with pytest.raises(PathError, match='CURSOR_INVALID'):
        page(paged, forged)


@pytest.mark.parametrize('changed,value', [('page_size', 1), ('goal_id', 'not-this-goal'),
                                         ('goal_revision_id', 'not-this-revision'), ('scope', 'resume:other')])
def test_cursor_binding_rejects_different_request_choices(paged, changed, value):
    first = page(paged)
    paged['request'][changed] = value
    with pytest.raises(PathError, match='CURSOR_INVALID'):
        page(paged, first['next_cursor'])


@pytest.mark.parametrize('current,code', [('2026-12-02T04:30:00Z', 'PAGE_EXPIRED'),
    ('2026-12-02T16:00:00Z', 'PAGE_DAY_CHANGED'), ('2026-12-02T03:59:59Z', 'PAGE_CLOCK_CHANGED')])
def test_time_boundaries_have_fixed_error_priority(paged, current, code):
    first = page(paged)
    paged['clock']['at'] = current
    with pytest.raises(PathError, match=code):
        page(paged, first['next_cursor'])


@pytest.mark.parametrize('mutation', ['mark', 'same_value_mark_revision', 'source', 'goal', 'policy'])
def test_current_facts_not_just_event_max_sequence_invalidate(paged, mutation):
    first = page(paged)
    db = paged['db']
    if mutation == 'goal':
        draft = deepcopy(paged['draft']); draft['display_role'] = '改变目标，不延用旧页'
        with Session(db) as s:
            p = goals.preview(s, 'public', draft, identity=paged['goal']['id'],
                expected_revision_id=paged['goal']['current_revision']['id'], action='revise', at=AT)
        with writing(db) as s:
            goals.confirm(s, 'revise', body(p), identity=paged['goal']['id'], at=AT)
    elif mutation == 'policy':
        from test_review_online import switch
        with TestClient(create_app(db)) as client:
            switch(client)
    else:
        with writing(db) as s:
            if mutation in ('mark', 'same_value_mark_revision'):
                from backend.review.mastery import manual_change
                row = s.get(LearningProgress, paged['question_id'])
                if row is None:
                    row = LearningProgress(question_id=paged['question_id'], viewed=False, status=''); s.add(row)
                if mutation == 'mark':
                    row.status = 'mastered'
                manual_change(s, paged['question_id'])
            elif mutation == 'source':
                q = s.get(Question, paged['question_id']); q.active = False; q.state = 'retired'
    with pytest.raises(PathError, match='PATH_INPUT_CHANGED'):
        page(paged, first['next_cursor'])


def test_graph_change_and_current_goal_deletion(paged):
    first = page(paged)
    publish(paged['db'])
    with pytest.raises(PathError, match='GOAL_GRAPH_STALE'):
        page(paged, first['next_cursor'])
    remove(paged['db'], paged['goal'])
    with pytest.raises(PathError) as error:
        page(paged, first['next_cursor'])
    assert error.value.status == 404 and error.value.code == 'GOAL_NOT_FOUND'


def test_final_guard_rejects_concurrent_change_and_returns_no_partial_page(paged, monkeypatch):
    original = path_service.calculate
    def during_compute(snapshot):
        result = original(snapshot)
        with writing(paged['db']) as s:
            q = s.get(Question, paged['question_id']); q.active = False; q.state = 'retired'
        return result
    monkeypatch.setattr(path_service, 'calculate', during_compute)
    with pytest.raises(PathError, match='PATH_INPUT_CHANGED'):
        page(paged)


def test_goal_expiration_precedes_cursor_ttl(paged):
    draft = deepcopy(paged['draft'])
    draft['provenance']['valid_until'] = '2026-12-02T04:10:00Z'
    goal, _ = create(paged['db'], draft)
    paged['request'].update(goal_id=goal['id'], goal_revision_id=goal['current_revision']['id'])
    first = page(paged)
    paged['clock']['at'] = '2026-12-02T04:10:00Z'
    with pytest.raises(PathError, match='GOAL_SOURCE_EXPIRED'):
        page(paged, first['next_cursor'])


def test_normal_restart_same_context_continues_rotation_and_restore_do_not(paged, monkeypatch, tmp_path):
    first = page(paged)
    original = paged['db']
    restarted = make_engine(str(original.url))
    try:
        paged['db'] = restarted
        assert page(paged, first['next_cursor'])['path_ids'] == paged['ids'][2:4]
    finally:
        restarted.dispose(); paged['db'] = original
    monkeypatch.setenv('LEARNING_PATH_KEY_ID', 'rotated-key-id')
    with pytest.raises(PathError, match='CONTEXT_CHANGED'):
        page(paged, first['next_cursor'])
    monkeypatch.setenv('LEARNING_PATH_KEY_ID', 'isolated-test-key-v1')
    from backend.images.full_backup import export_full, restore_full
    from backend.images.storage import LocalImageStorage
    from backend.review import restore
    archive = export_full(SimpleNamespace(engine=original, storage=LocalImageStorage(tmp_path/'images')), tmp_path/'full.zip')
    restored_path, _ = restore_full(archive, tmp_path/'fresh-restored')
    restored = make_engine('sqlite:///'+restored_path.as_posix())
    try:
        with Session(restored) as s:
            marker = restore.status(s)
        with writing(restored) as s:
            restore.confirm(s, dict(request_key='fresh-confirmation', restore_id=marker['restore_id'],
                                   archive_sha256=marker['archive_sha256']))
        paged['db'] = restored
        with pytest.raises(PathError, match='CONTEXT_CHANGED'):
            page(paged, first['next_cursor'])
        # Existing live result is retrievable; it does not execute creation.
        with writing(restored) as s:
            assert goals.confirm(s, 'create', paged['command'], at=AT) == paged['goal']
    finally:
        restored.dispose(); paged['db'] = original


def test_api_no_store_strict_history_input_and_disabled_capability(paged, monkeypatch):
    with TestClient(create_app(paged['db'])) as client:
        response = client.post('/api/learning-path/compute', json=paged['request'])
        assert response.status_code == 200, response.text
        assert response.headers['cache-control'] == 'no-store'
        forbidden = client.post('/api/learning-path/compute', json=dict(paged['request'], T0='2000-01-01T00:00:00Z'))
        assert forbidden.status_code == 422 and forbidden.json()['code'] == 'CLIENT_ANCHOR_NOT_ALLOWED'
        monkeypatch.setenv('LEARNING_PATH_ENABLED', '0')
        assert client.get('/api/learning-path/capabilities').json()['enabled'] is False
        disabled = client.post('/api/learning-path/compute', json=paged['request'])
        assert disabled.status_code == 409 and disabled.json()['code'] == 'PATH_DISABLED'


def test_open_revalidates_current_question_and_does_not_write_feedback(paged):
    first = page(paged)
    step = first['steps'][0]
    payload = dict(paged['request'], knowledge_id=step['id'], question_id=step['question']['id'],
                   question_kind=step['question']['kind'], question_scope=step['question']['scope'])
    with TestClient(create_app(paged['db'])) as client:
        before = all_rows(paged['db'])
        valid = client.post('/api/learning-path/open/validate', json=payload)
        assert valid.status_code == 200 and valid.json()['allowed'] is True
        assert valid.json()['can_produce_new_qualified_rating'] is False
        assert all_rows(paged['db']) == before
        with writing(paged['db']) as s:
            q = s.get(Question, paged['question_id']); q.active = False; q.state = 'retired'
        stale = client.post('/api/learning-path/open/validate', json=payload)
        assert stale.status_code == 409 and stale.json()['code'] == 'PATH_INPUT_CHANGED'


def test_preexisting_future_rating_becomes_eligible_without_db_changes(paged, monkeypatch):
    from backend.review import online
    from test_review_online import switch, state, body as rating_body
    monkeypatch.setattr(online, 'now', lambda: '2026-12-02T04:01:00Z')
    with TestClient(create_app(paged['db'])) as client:
        switch(client)
        current = state(client, paged['question_id'])
        result = client.post('/api/review/'+paged['question_id']+'/ratings', json=rating_body(current, 3))
        assert result.status_code == 200, result.text
    first = page(paged)  # Server test clock at 04:00; rating already stored for 04:01.
    before = all_rows(paged['db'])
    paged['clock']['at'] = '2026-12-02T04:01:00Z'
    with pytest.raises(PathError, match='PATH_INPUT_CHANGED'):
        page(paged, first['next_cursor'])
    assert all_rows(paged['db']) == before


@pytest.mark.parametrize('variant', ['unknown', 'bool_offset', 'nonmultiple', 'duplicate_json', 'noncanonical'])
def test_malformed_even_authentically_signed_cursor_is_rejected(paged, variant):
    from backend.knowledge.path_security import sign, signing_config
    import hmac
    first = page(paged)
    claims = unsigned_payload(first['next_cursor'])
    if variant == 'unknown': claims['unexpected'] = 'never accepted'
    if variant == 'bool_offset': claims['next_offset'] = True
    if variant == 'nonmultiple': claims['next_offset'] = 3
    if variant in ('duplicate_json', 'noncanonical'):
        raw = canonical_bytes(claims)
        raw = b'{"purpose":"path-cursor",'+raw[1:] if variant == 'duplicate_json' else b' '+raw
        token = base64.urlsafe_b64encode(raw).rstrip(b'=').decode()+'.'+base64.urlsafe_b64encode(hmac.digest(signing_config()[1], raw, 'sha256')).rstrip(b'=').decode()
    else: token = sign(claims)
    with pytest.raises(PathError, match='CURSOR_INVALID'):
        page(paged, token)
