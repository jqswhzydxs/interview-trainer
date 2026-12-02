"""Online scheduling application: own DTOs, immutable facts and explicit snapshots."""
from dataclasses import asdict
from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import writing
from backend.catalog.models import Question
from backend.learning.models import AppSetting, LearningProgress
from backend.review.models import LearningEvent, ReviewRequest
from backend.review import events
from backend.review.facts import read_events, active, project, facts_hash, INTERPRETER_ID
from backend.review.offline_profiles import Profile, digest
from backend.review.offline_calendar import utc, singapore_zone
from backend.review.scheduler import Feedback
from backend.review.domain import summarize

POLICY_KEY = 'review:policy-v1'


class ReviewError(Exception):
    def __init__(self, code, message=None, status=409):
        self.code, self.message, self.status = code, message or code, status
        super().__init__(self.message)


def now():
    return datetime.now(timezone.utc).isoformat()


def policy(session):
    from backend.review.registry import profiles
    fixed = profiles()['fixed']
    entry = session.get(AppSetting, POLICY_KEY)
    value = entry.value if entry else dict(profile_id=fixed['id'], profile_hash=fixed['config_hash'], policy_revision=0)
    if not isinstance(value, dict) or type(value.get('policy_revision')) is not int or value['policy_revision'] < 0 or not any(
        value.get('profile_id') == p['id'] and value.get('profile_hash') == p['config_hash'] for p in profiles().values()):
        raise ReviewError('POLICY_INVALID', status=503)
    return {k:value[k] for k in ('profile_id', 'profile_hash', 'policy_revision')}


def capture(session, at=None):
    from backend.review.models import SchedulerProfile
    from backend.review.mastery import metadata as mastery_metadata
    timestamp = at or now()
    return dict(at=timestamp, local_day=utc(timestamp).astimezone(singapore_zone()).date().isoformat(),
        policy=policy(session), events=read_events(session),
        catalog=[dict(uid=q.id, title=q.title, active=q.active, version=q.version_id) for q in session.scalars(select(Question).order_by(Question.id))],
        mastery=[dict(uid=p.question_id, viewed=p.viewed, status=p.status) for p in session.scalars(select(LearningProgress).order_by(LearningProgress.question_id))],
        profiles=[dict(id=p.id, config=p.config, config_hash=p.config_hash) for p in session.scalars(select(SchedulerProfile).order_by(SchedulerProfile.id))],
        mastery_metadata=mastery_metadata(session))


def read_snapshot(engine, at=None):
    with Session(engine) as session:
        session.connection().exec_driver_sql('BEGIN')
        return capture(session, at)


def catalog_pool(engine, filters):
    """Freeze catalog filtering with facts, then calculate due membership after closing the read."""
    from backend.catalog.service import filtered
    from backend.review.registry import profiles
    with Session(engine) as session:
        session.connection().exec_driver_sql('BEGIN')
        snapshot = capture(session)
        fsrs = snapshot['policy']['profile_id'] == profiles()['fsrs']['id']
        rows = filtered(session, filters.model_copy(update={'due':False}) if fsrs else filters)
    if fsrs and filters.due:
        states = compute(snapshot)
        rows = [q for q in rows if states[q['id']]['schedule']['due_day'] and states[q['id']]['schedule']['due_day'] <= snapshot['local_day']]
        rows.sort(key=lambda q:(states[q['id']]['schedule']['due_day'], q['id']))
    return rows, snapshot


def snapshot_hash(snapshot):
    return digest({k:v for k,v in snapshot.items() if k not in ('at', 'local_day')})


def compute(snapshot, target=None, identity=None):
    from backend.review.registry import profiles
    from backend.review.fsrs_adapter import FSRSAdapter
    selected = [e for e in snapshot['events'] if e['local_day'] <= snapshot['local_day'] and (
        e['time_precision'] == 'day' or utc(e['occurred_at']) <= utc(snapshot['at']))]
    valid = active(selected)
    records = project(selected)
    configured = target or snapshot['policy']
    use_fsrs = configured['profile_id'] == profiles()['fsrs']['id']
    adapter = FSRSAdapter(Profile.approved()) if use_fsrs else None
    uids = sorted({q['uid'] for q in snapshot['catalog']} | {e['question_id'] for e in snapshot['events']})
    if identity is not None:
        uids = [identity] if identity in uids else []
    states = {}
    for identity in uids:
        all_events = [e for e in snapshot['events'] if e['question_id'] == identity]
        ratings = sorted((e for e in valid if e['question_id'] == identity and e['event_type'] == 'rating'), key=lambda e:(e['local_day'],e['event_id']))
        legacy = summarize(records.get(identity, {}), snapshot['local_day'])
        memory = None
        if adapter:
            for e in ratings:
                memory = adapter.review(Feedback(identity, e['rating'], e['occurred_at'], e['local_day'], e['timezone']), memory)
        due = memory.due_day if memory else legacy['nextDate']
        overdue = max(0, (datetime.fromisoformat(snapshot['local_day'])-datetime.fromisoformat(due)).days) if due else 0
        reasons = (['LEGACY_TRANSITION'] if not ratings and due else [])
        if due and due <= snapshot['local_day']:
            reasons.append('OVERDUE' if overdue else 'DUE_TODAY')
        if ratings and ratings[-1]['rating'] == 1 and due:
            reasons.append('AFTER_AGAIN')
        describe = lambda e: dict(event_id=e['event_id'], rating=e['rating'], local_day=e['local_day'])
        today = next((e for e in ratings if e['local_day'] == snapshot['local_day']), None)
        effect = dict(checkin=[], forget=[])
        for e in valid:
            if e['question_id'] != identity or e['local_day'] != snapshot['local_day']: continue
            if e['event_type'] == 'legacy_checkin' or e['event_type'] == 'rating' and e['rating'] != 1:
                effect['checkin'].append(e['event_id'])
            elif e['event_type'] == 'legacy_forget' or e['event_type'] == 'rating' and e['rating'] == 1 and any(
                d <= e['local_day'] and r['checked'] for d,r in records.get(identity, {}).items()):
                effect['forget'].append(e['event_id'])
        states[identity] = dict(question_uid=identity, local_day=snapshot['local_day'], timezone='Asia/Singapore',
            policy=dict(configured), question_facts_hash=facts_hash(all_events), active_rating=describe(today) if today else None,
            last_rating=describe(ratings[-1]) if ratings else None,
            counts=dict(success_days=legacy['count'], effective_rating_days=len(ratings)),
            schedule=dict(due_day=due, converted=bool(ratings), reason_codes=reasons, overdue_days=overdue),
            undo_effects=effect, _memory=asdict(memory) if memory else None, _ratings=ratings,
            _cache_hash=digest(dict(all_facts_hash=facts_hash(all_events), selected=[e for e in selected if e['question_id']==identity])))
    return states


def public_state(state):
    return {k:v for k,v in state.items() if not k.startswith('_')}


def read_state(engine, identity):
    snapshot = read_snapshot(engine)
    if not any(q['uid'] == identity and q['active'] for q in snapshot['catalog']):
        raise ReviewError('QUESTION_UNAVAILABLE', status=404)
    return public_state(compute(snapshot, identity=identity)[identity])


def persist_states(session, snapshot, states):
    from backend.review.models import SchedulerState
    for identity, state in states.items():
        key = identity, state['policy']['profile_hash'], state['_cache_hash']
        row = session.get(SchedulerState, key)
        data = dict(profile_id=state['policy']['profile_id'], state_schema_version=1, adapter_version='fsrs-day-v1',
            projection_version=INTERPRETER_ID, snapshot_metadata=dict(as_of=snapshot['at'], local_day=snapshot['local_day']),
            effective_prefix=state['_ratings'], state=state['_memory'])
        if row:
            if any(getattr(row, k) != v for k,v in data.items() if k != 'snapshot_metadata'):
                raise ReviewError('CACHE_CONFLICT', '派生缓存不一致，请显式重建缓存', status=503)
        else:
            session.add(SchedulerState(question_uid=identity, profile_hash=key[1], facts_hash=key[2], **data))


def rebuild_states(session, identity=None, *, discard_cache=False, at=None):
    if discard_cache:
        from sqlalchemy import delete
        from backend.review.models import SchedulerState
        query = delete(SchedulerState)
        if identity is not None: query = query.where(SchedulerState.question_uid==identity)
        session.execute(query)
    snapshot = capture(session, at=at)
    states = compute(snapshot, identity=identity)
    persist_states(session, snapshot, states)
    return states


def command_retry(session, key, payload, receipt=None):
    from backend.knowledge.path_security import reject_reserved
    reject_reserved(session, key)
    from backend.review.models import ReviewCommand
    old = session.get(ReviewCommand, key)
    if session.get(ReviewRequest, key): raise ReviewError('IDEMPOTENCY_CONFLICT')
    expected = digest(dict(payload=payload, receipt=receipt))
    if old:
        if old.payload_hash != expected or old.payload != payload or old.receipt != receipt:
            raise ReviewError('IDEMPOTENCY_CONFLICT')
        return old.result
    return None


def rate(session, identity, action, body, target=None):
    from backend.knowledge.path_security import reject_reserved
    reject_reserved(session, body['request_key'])
    from backend.review.registry import initialize, profiles
    from backend.review.models import ReviewCommand
    initialize(session)
    payload = dict(body, action=action, question_uid=identity, target_event_id=target)
    prior = command_retry(session, body['request_key'], payload)
    if prior is not None: return prior
    events.require_ready(session)
    snapshot = capture(session)
    if snapshot['policy']['profile_id'] != profiles()['fsrs']['id']:
        raise ReviewError('POLICY_FIXED', '请先预览并明确启用 FSRS')
    if snapshot['policy']['policy_revision'] != body['expected_policy_revision']: raise ReviewError('POLICY_CHANGED')
    if body['observed_local_day'] != snapshot['local_day']: raise ReviewError('DAY_CHANGED')
    if not any(q['uid'] == identity and q['active'] for q in snapshot['catalog']): raise ReviewError('QUESTION_UNAVAILABLE', status=404)
    current = compute(snapshot, identity=identity)[identity]
    if current['question_facts_hash'] != body['expected_question_facts_hash']: raise ReviewError('FACTS_CHANGED')
    today = current['active_rating']
    if action == 'rating' and today is not None: raise ReviewError('RATING_EXISTS')
    if action != 'rating' and (today is None or today['event_id'] != target): raise ReviewError('RATING_TARGET_CHANGED')
    bank = next(q['version'] for q in snapshot['catalog'] if q['uid'] == identity)
    ids = []
    def append(kind, rating=None, retracts=None):
        eid = str(uuid4())
        session.add(LearningEvent(event_id=eid, question_id=identity, event_type=kind, occurred_at=snapshot['at'],
            recorded_at=snapshot['at'], local_day=snapshot['local_day'], timezone='Asia/Singapore', time_precision='instant',
            source='rating-api', profile_id=snapshot['policy']['profile_id'], bank_version_id=bank, question_version_id=None,
            request_key=body['request_key'] if not ids else None, retracts_event_id=retracts, rating=rating, prior_status=''))
        session.flush()
        ids.append(eid)
    if action != 'rating': append('retract', retracts=target)
    if action != 'retract': append('rating', rating=body['rating'])
    from backend.review.facts import rebuild
    rebuild(session, identity, day=snapshot['local_day'])
    states = rebuild_states(session, identity, at=snapshot['at'])
    result = dict(changed=True, event_ids=ids, state=public_state(states[identity]))
    session.add(ReviewCommand(request_key=body['request_key'], payload=payload, payload_hash=digest(dict(payload=payload, receipt=None)),
        receipt=None, event_ids=ids, result=result))
    session.flush()
    return result


def queue(engine, scope='due'):
    snapshot = read_snapshot(engine)
    states = compute(snapshot)
    catalog = {q['uid']:q for q in snapshot['catalog']}
    entries, orphan = [], []
    for identity,state in states.items():
        due = state['schedule']['due_day']
        if not due or scope == 'due' and due > snapshot['local_day']: continue
        q = catalog.get(identity)
        entry = dict(public_state(state), id=identity, title=q['title'] if q else '历史题目（当前题库不存在）',
            orphan=not q or not q['active'], openable=bool(q and q['active']), catalog_version=q['version'] if q else None,
            profile_id=snapshot['policy']['profile_id'], profile_hash=snapshot['policy']['profile_hash'], state_schema_version=1,
            schedule_source=('fsrs' if state['_memory'] else 'fixed-shadow') if state['schedule']['converted'] else 'legacy-transition',
            due_day=due, reason_codes=state['schedule']['reason_codes'], overdue_days=state['schedule']['overdue_days'])
        (orphan if entry['orphan'] else entries).append(entry)
    entries.sort(key=lambda e:(e['due_day'],e['id']))
    orphan.sort(key=lambda e:(e['due_day'],e['id']))
    return dict(schema_version=1, generated_at=snapshot['at'], local_day=snapshot['local_day'], policy=snapshot['policy'],
        catalog_hash=digest(snapshot['catalog']), facts_hash=facts_hash(snapshot['events']),
        total=len(entries)+len(orphan), actionable_total=len(entries), items=entries, orphan_history=orphan,
        queue_hash=digest(dict(items=entries,orphans=orphan,local_day=snapshot['local_day'],policy=snapshot['policy'])))
