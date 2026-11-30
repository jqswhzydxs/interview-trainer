"""C3 projection shared by online replay and lossless transport. No SDK types."""
from sqlalchemy import select
from backend.review.models import LearningEvent
from backend.review.event_backup import event_data
from backend.review.offline_profiles import digest
from backend.review.offline_replay import SHADOW_HASH

INTERPRETER_ID = 'fixed-rating-shadow-v1'
INTERPRETER_HASH = SHADOW_HASH
PROJECTION = dict(interpreter_id=INTERPRETER_ID, interpreter_hash=INTERPRETER_HASH)


def read_events(session, identity=None):
    query = select(LearningEvent).order_by(LearningEvent.sequence)
    if identity is not None:
        query = query.where(LearningEvent.question_id == identity)
    return [event_data(e) for e in session.scalars(query)]


def facts_hash(events):
    return digest(dict(events=sorted(events, key=lambda e: e['event_id']), projection=PROJECTION))


def active(events):
    ids = {e['event_id']: e for e in events}
    if len(ids) != len(events):
        raise ValueError('Duplicate event identity')
    removed = set()
    for e in events:
        if e['event_type'] != 'retract':
            continue
        target = ids.get(e['retracts_event_id'])
        if not target or target['event_type'] == 'retract' or target['event_id'] in removed or (
            target['question_id'], target['local_day']) != (e['question_id'], e['local_day']):
            raise ValueError('Invalid retraction relationship')
        removed.add(target['event_id'])
    result = [e for e in events if e['event_type'] != 'retract' and e['event_id'] not in removed]
    seen = set()
    for e in result:
        if e['event_type'] == 'rating':
            key = e['question_id'], e['local_day']
            if key in seen:
                raise ValueError('Multiple effective ratings on one day')
            seen.add(key)
    return result


def project(events):
    effective = active(events)
    records = {}
    for e in effective:
        if e['event_type'] == 'rating':
            continue
        record = records.setdefault(e['question_id'], {}).setdefault(e['local_day'],
            dict(checked=False, forgotten=False, prior_status=''))
        if e['event_type'] == 'legacy_checkin':
            record['checked'] = True
        elif e['event_type'] == 'legacy_forget' and not record['forgotten']:
            record.update(forgotten=True, prior_status=e['prior_status'])
    for e in sorted((e for e in effective if e['event_type'] == 'rating'), key=lambda e:(e['local_day'], e['event_id'])):
        days = records.setdefault(e['question_id'], {})
        if e['rating'] != 1:
            days.setdefault(e['local_day'], dict(checked=False, forgotten=False, prior_status=''))['checked'] = True
        elif any(d <= e['local_day'] and r['checked'] for d, r in days.items()):
            days.setdefault(e['local_day'], dict(checked=False, forgotten=False, prior_status=''))['forgotten'] = True
    return records


def rebuild(session, identity=None, *, day=None):
    from backend.review.replay import rebuild as original
    return original(session, identity, day=day)
