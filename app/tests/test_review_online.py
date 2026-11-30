"""Public 1C API lifecycle, isolated by public_engine's explicit temporary DB."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from backend.main import create_app
from backend.db import writing
from backend.review.models import LearningEvent


@pytest.fixture
def client(public_engine):
    with TestClient(create_app(public_engine)) as client:
        yield client


def uid(client):
    return client.get('/api/catalog/bootstrap').json()['questions'][0]['id']


def state(client, identity):
    result = client.get(f'/api/review/{identity}/state')
    assert result.status_code == 200, result.text
    return result.json()


def switch(client, target='fsrs'):
    caps = client.get('/api/review/capabilities').json()
    p = client.post('/api/review/policy/preview', json=dict(target_profile_id=caps['profiles'][target]['id'],
        target_profile_hash=caps['profiles'][target]['config_hash'], expected_policy_revision=caps['policy']['policy_revision']))
    assert p.status_code == 200, p.text
    p = p.json()
    result = client.post('/api/review/policy/confirm', json=dict(request_key=str(uuid4()), preview_token=p['preview_token'],
        preview_digest=p['preview_digest'], ack_loss_digest=p['loss_digest']))
    assert result.status_code == 200, result.text
    return result.json()


def body(current, rating=3, **extras):
    return dict(request_key=str(uuid4()), rating=rating, observed_local_day=current['local_day'],
        expected_question_facts_hash=current['question_facts_hash'],
        expected_policy_revision=current['policy']['policy_revision'], **extras)


def test_rating_uses_one_observed_instant_across_singapore_midnight(client, monkeypatch):
    from backend.review import online
    identity = uid(client)
    switch(client)
    monkeypatch.setattr(online, 'now', lambda: '2026-11-29T15:59:59+00:00')
    current = state(client, identity)
    calls = iter(['2026-11-29T15:59:59+00:00', '2026-11-29T16:00:00+00:00'])
    monkeypatch.setattr(online, 'now', lambda: next(calls, '2026-11-29T16:00:00+00:00'))
    response = client.post(f'/api/review/{identity}/ratings', json=body(current))
    response.raise_for_status()
    assert response.json()['state']['local_day'] == '2026-11-29'
    archive = client.get('/api/backup/export')
    archive.raise_for_status()
    assert archive.json()['learning']['events'][0]['local_day'] == '2026-11-29'
    # The following independent read may observe the next day.
    monkeypatch.setattr(online, 'now', lambda: '2026-11-29T16:00:00+00:00')
    assert state(client, identity)['local_day'] == '2026-11-30'


@pytest.mark.parametrize('rating', [1, 2, 3, 4])
def test_fresh_read_rate_refresh_replace_retract_and_retry(client, public_engine, rating):
    identity = uid(client)
    fresh = state(client, identity)
    assert fresh['active_rating'] is None and fresh['schedule']['due_day'] is None
    assert client.post(f'/api/review/{identity}/ratings', json=body(fresh, rating)).status_code == 409
    switch(client)
    fresh = state(client, identity)
    request = body(fresh, rating)
    url = f'/api/review/{identity}/ratings'
    first = client.post(url, json=request)
    assert first.status_code == 200, first.text
    assert client.post(url, json=request).json() == first.json()
    altered = dict(request, rating=4 if rating != 4 else 1)
    assert client.post(url, json=altered).status_code == 409
    current = state(client, identity)
    assert current['active_rating']['rating'] == rating
    assert current['counts'] == dict(success_days=0 if rating == 1 else 1, effective_rating_days=1)
    assert current['schedule']['converted'] and current['schedule']['due_day'] > current['local_day']
    old_target = current['active_rating']['event_id']
    assert client.post(url, json=body(current)).status_code == 409
    changed = client.post(url + f'/{old_target}/replace', json=body(current, 2))
    assert changed.status_code == 200, changed.text
    assert client.post(url + f'/{old_target}/retract', json={k:v for k,v in body(current).items() if k != 'rating'}).status_code == 409
    current = state(client, identity)
    assert current['active_rating']['event_id'] != old_target
    assert current['counts']['effective_rating_days'] == 1
    result = client.post(url + '/' + current['active_rating']['event_id'] + '/retract',
        json={k:v for k,v in body(current).items() if k != 'rating'})
    assert result.status_code == 200, result.text
    cleared = state(client, identity)
    assert cleared['active_rating'] is None and cleared['last_rating'] is None
    assert cleared['schedule']['due_day'] is None and not cleared['schedule']['converted']
    assert client.post(url, json=request).json() == first.json()
    with Session(public_engine) as session:
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 4


def test_stale_preview_day_policy_and_concurrent_rating(client):
    identity = uid(client)
    switch(client)
    current = state(client, identity)
    old_day = dict(body(current), observed_local_day='2000-01-01')
    assert client.post(f'/api/review/{identity}/ratings', json=old_day).status_code == 409
    assert client.post('/api/review/' + identity, json={'action':'checkin'}).status_code == 409
    def call(_):
        return client.post(f'/api/review/{identity}/ratings', json=body(current)).status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(call, range(2))) == [200, 409]
    switch(client, 'fixed')
    assert client.post(f'/api/review/{identity}/ratings', json=body(state(client, identity))).status_code == 409


def test_manual_weak_after_clear_is_not_owned_by_old_forget(client):
    identity = uid(client)
    client.post('/api/learning/' + identity + '/progress', json={'action':'mastered'}).raise_for_status()
    client.post('/api/review/' + identity, json={'action':'checkin'}).raise_for_status()
    client.post('/api/review/' + identity, json={'action':'forget'}).raise_for_status()
    for action in ('clear', 'weak', 'weak'):
        client.post('/api/learning/' + identity + '/progress', json={'action':action}).raise_for_status()
    client.post('/api/review/' + identity, json={'action':'undo-forget'}).raise_for_status()
    detail = client.get('/api/catalog/questions/' + identity).json()
    assert detail['progress']['status'] == 'weak'


def make_preview(client):
    caps = client.get('/api/review/capabilities').json()
    p = client.post('/api/review/policy/preview', json=dict(target_profile_id=caps['profiles']['fsrs']['id'],
        target_profile_hash=caps['profiles']['fsrs']['config_hash'], expected_policy_revision=caps['policy']['policy_revision']))
    p.raise_for_status()
    return p.json()


@pytest.mark.parametrize('change', ['event', 'mastery', 'catalog', 'date', 'expired', 'tamper'])
def test_preview_rejects_changed_inputs_and_never_half_switches(client, public_engine, monkeypatch, change):
    from backend.review import online
    from backend.review.models import ReviewPolicyPreview
    from backend.catalog.models import Question
    from datetime import timedelta
    identity = uid(client)
    p = make_preview(client)
    if change == 'event':
        client.post('/api/review/' + identity, json={'action':'checkin'}).raise_for_status()
    elif change == 'mastery':
        client.post('/api/learning/' + identity + '/progress', json={'action':'weak'}).raise_for_status()
    elif change == 'catalog':
        with writing(public_engine) as session:
            session.get(Question, identity).title += ' changed'
    elif change in ('date', 'expired'):
        then = online.utc(p['generated_at']) + timedelta(days=1) if change == 'date' else online.utc(p['expires_at'])
        monkeypatch.setattr(online, 'now', lambda: then.isoformat())
    else:
        with writing(public_engine) as session:
            row = session.get(ReviewPolicyPreview, p['preview_token'])
            row.result = dict(row.result, response=dict(row.result['response'], losses=['q-forged']))
    rejected = client.post('/api/review/policy/confirm', json=dict(request_key=str(uuid4()), preview_token=p['preview_token'],
        preview_digest=p['preview_digest'], ack_loss_digest=p['loss_digest']))
    assert rejected.status_code == 409, rejected.text
    assert client.get('/api/review/policy').json()['profile_id'] == 'legacy-fixed-v1'


def test_rating_failure_rolls_back_facts_receipt_projection_and_state(client, public_engine, monkeypatch):
    from backend.review import online
    from backend.review.models import ReviewCommand, Checkin
    identity = uid(client)
    switch(client)
    current = state(client, identity)
    request = body(current)
    def fail(*args, **kwargs): raise RuntimeError('public injected persistence failure')
    with monkeypatch.context() as patch:
        patch.setattr(online, 'persist_states', fail)
        with pytest.raises(RuntimeError, match='injected'):
            client.post(f'/api/review/{identity}/ratings', json=request)
    with Session(public_engine) as session:
        assert session.scalar(select(func.count()).select_from(LearningEvent)) == 0
        assert session.get(ReviewCommand, request['request_key']) is None
        assert session.get(Checkin, (identity, current['local_day'])) is None
    assert state(client, identity) == current
    assert client.post(f'/api/review/{identity}/ratings', json=request).status_code == 200


def test_day_boundary_old_target_future_plan_and_fixed_undo(client, monkeypatch):
    from backend.review import online
    monkeypatch.setattr(online, 'now', lambda:'2026-11-29T15:59:59Z')
    identity = uid(client)
    switch(client)
    url = f'/api/review/{identity}/ratings'
    client.post(url, json=body(state(client, identity), 4)).raise_for_status()
    old = state(client, identity)['active_rating']['event_id']
    monkeypatch.setattr(online, 'now', lambda:'2026-11-29T16:00:00Z')
    current = state(client, identity)
    assert current['local_day'] == '2026-11-30' and current['active_rating'] is None
    assert current['last_rating']['event_id'] == old and current['schedule']['due_day'] > current['local_day']
    assert client.post(url + '/' + old + '/retract', json={k:v for k,v in body(current).items() if k!='rating'}).status_code == 409
    client.post(url, json=body(current, 1)).raise_for_status()
    assert state(client, identity)['counts']['success_days'] == 1


def test_fixed_undo_retracts_rating_causes_and_preserves_manual_mastery(client, monkeypatch):
    from backend.review import service, online
    monkeypatch.setattr(service, 'today', lambda: online.utc(online.now()).astimezone(online.singapore_zone()).date().isoformat())
    identity = uid(client)
    client.post('/api/learning/' + identity + '/progress', json={'action':'mastered'}).raise_for_status()
    switch(client)
    client.post(f'/api/review/{identity}/ratings', json=body(state(client, identity),3)).raise_for_status()
    switch(client, 'fixed')
    assert state(client, identity)['undo_effects']['checkin']
    client.post('/api/review/' + identity, json={'action':'undo-checkin'}).raise_for_status()
    assert state(client, identity)['counts'] == dict(success_days=0,effective_rating_days=0)
    assert client.get('/api/catalog/questions/' + identity).json()['progress']['status'] == 'mastered'


@pytest.mark.parametrize('invalid', [True, 0, 5, '3', 2.5])
def test_rating_strict_inputs(client, invalid):
    identity = uid(client)
    switch(client)
    assert client.post(f'/api/review/{identity}/ratings', json=body(state(client, identity),invalid)).status_code == 422


def test_read_queue_is_complete_mastered_due_and_orphan_unopenable(client, public_engine, monkeypatch):
    from backend.review import online
    from backend.catalog.models import Question
    monkeypatch.setattr(online, 'now', lambda:'2026-11-29T04:00:00Z')
    identities = [q['id'] for q in client.get('/api/catalog/bootstrap').json()['questions']]
    switch(client)
    for identity in identities:
        client.post(f'/api/review/{identity}/ratings', json=body(state(client, identity),1)).raise_for_status()
    client.post('/api/learning/' + identities[0] + '/progress', json={'action':'mastered'}).raise_for_status()
    with writing(public_engine) as session:
        session.get(Question, identities[-1]).active = False
    monkeypatch.setattr(online, 'now', lambda:'2026-12-01T04:00:00Z')
    queue = client.get('/api/review/queue').json()
    assert queue['total'] == len(identities) and queue['actionable_total'] == len(identities)-1
    assert identities[0] in [e['id'] for e in queue['items']]
    assert queue['orphan_history'][0]['id'] == identities[-1] and not queue['orphan_history'][0]['openable']
    assert queue['items'] == sorted(queue['items'], key=lambda e:(e['due_day'],e['id']))
    assert all('AFTER_AGAIN' in e['reason_codes'] and 'OVERDUE' in e['reason_codes'] for e in queue['items'])


def test_catalog_due_navigation_includes_first_again_without_legacy_success(client, monkeypatch):
    from backend.review import online
    monkeypatch.setattr(online, 'now', lambda:'2026-11-29T04:00:00Z')
    identity = uid(client)
    switch(client)
    client.post(f'/api/review/{identity}/ratings', json=body(state(client, identity),1)).raise_for_status()
    monkeypatch.setattr(online, 'now', lambda:'2026-11-30T04:00:00Z')
    filters = dict(view='review', due=True)
    result = client.post('/api/catalog/questions', json=filters)
    assert [q['id'] for q in result.json()] == [identity]
    nav = client.post('/api/learning/navigate', json=dict(filters=filters,mode='sequential',current=None,delta=0))
    assert nav.status_code == 200 and nav.json()['id'] == identity


def test_corrupt_cache_get_ignores_it_and_explicit_rebuild_recovers(client, public_engine):
    from backend.review import online
    from backend.review.models import SchedulerState
    identity = uid(client)
    switch(client)
    client.post(f'/api/review/{identity}/ratings', json=body(state(client, identity),3)).raise_for_status()
    expected = state(client, identity)
    with writing(public_engine) as session:
        row = session.scalar(select(SchedulerState).where(SchedulerState.question_uid==identity, SchedulerState.state.is_not(None)))
        row.state = dict(row.state, question_uid='q-wrong', stability=-1)
    assert state(client, identity) == expected
    with pytest.raises(online.ReviewError, match='派生缓存'):
        with writing(public_engine) as session:
            online.rebuild_states(session, identity)
    with writing(public_engine) as session:
        online.rebuild_states(session, identity, discard_cache=True)
    assert state(client, identity) == expected
