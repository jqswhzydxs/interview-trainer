"""Frozen 2B evidence rules. Pure computations; no scheduling or mastery writes."""
from datetime import date, datetime, timedelta, timezone
from backend.review.facts import active
from .path_errors import PathError, require_path

EVIDENCE_RULE = 'path-evidence-v1-proposed'
POINTS = {1: 0, 2: 40, 3: 70, 4: 100}
PARAMETERS = dict(window_days=30, rating_days=3, weights=[4, 2, 1],
                  rating_points=POINTS, weak_below=60, ready_at_least=70)


def instant(value):
    try:
        result = datetime.fromisoformat(value.replace('Z', '+00:00'))
        require_path(result.tzinfo is not None, 'INVALID_TIME')
        return result.astimezone(timezone.utc)
    except (TypeError, AttributeError, ValueError) as exc:
        raise PathError('INVALID_TIME') from exc


def effective_events(events, at, local_day, sequence_cutoff=None):
    """Preserve the accepted effective-event semantics and the original cutoff."""
    anchor = instant(at)
    selected = [e for e in events if e['local_day'] <= local_day
                and (sequence_cutoff is None or e.get('sequence', 0) <= sequence_cutoff)
                and (e['time_precision'] == 'day' or instant(e['occurred_at']) <= anchor)]
    try:
        return active(selected)
    except (ValueError, KeyError) as exc:
        raise PathError('LEARNING_FACTS_INVALID') from exc


def question_evidence(question, snapshot, *, effective=None):
    """Current declarations, effective ratings, and memory are distinct evidence."""
    identity = question['id']
    if question['kind'] == 'resume_question':
        return dict(question_id=identity, state='unknown', reason_codes=['PRIVATE_NO_OWN_LEARNING_EVENTS'],
                    score=None, numerator=None, denominator=None, rating_days=0, ratings=[], excluded=[],
                    declaration=None, declaration_origin='not_available', rule_version=EVIDENCE_RULE)
    events = effective if effective is not None else effective_events(
        snapshot['events'], snapshot['at'], snapshot['local_day'], snapshot.get('sequence_cutoff'))
    events = [e for e in events if e['question_id'] == identity]
    first_day = (date.fromisoformat(snapshot['local_day']) - timedelta(days=29)).isoformat()
    ratings, excluded = [], []
    for event in events:
        if event['event_type'] != 'rating':
            continue
        require_path(type(event['rating']) is int and event['rating'] in POINTS, 'LEARNING_FACTS_INVALID')
        reason = None
        if event['local_day'] < first_day:
            reason = 'NO_RECENT_EVIDENCE'
        elif not question.get('usable', True) or question.get('source_state', 'current') != 'current':
            reason = 'SOURCE_UNAVAILABLE'
        elif (not event.get('bank_version_id') or event['bank_version_id'] != question.get('version')
              or event.get('question_version_id') not in (None, question.get('version'))):
            reason = 'EVIDENCE_VERSION_UNVERIFIED'
        if reason:
            excluded.append(dict(event_id=event['event_id'], reason=reason))
        else:
            ratings.append(event)
    ratings = sorted(ratings, key=lambda e: (-date.fromisoformat(e['local_day']).toordinal(), e['event_id']))[:3]
    numerator = sum(weight * POINTS[e['rating']] for weight, e in zip((4, 2, 1), ratings)) if ratings else None
    denominator = sum((4, 2, 1)[:len(ratings)]) if ratings else None
    marks = {m.get('uid', m.get('question_id')): m for m in snapshot.get('mastery', [])}
    mark = marks.get(identity, {}).get('status', '')
    owners = {o['question_id']: o for o in snapshot.get('mastery_metadata', {}).get('owners', [])}
    owner = owners.get(identity, {})
    guards = {g['event_id']: g['status_revision'] for g in snapshot.get('mastery_metadata', {}).get('guards', [])}
    owned = next((e for e in events if e['event_id'] == owner.get('status_owner')
                  and e['event_type'] == 'legacy_forget' and e.get('profile_id') == 'legacy-fixed-v1'
                  and e.get('source') == 'api' and e['time_precision'] == 'instant'
                  and guards.get(e['event_id']) == owner.get('status_revision')), None)
    origin = 'legacy_forget_owned' if owned else 'current_snapshot_unattributed'
    latest = ratings[0]['rating'] if ratings else None
    weak_score = bool(ratings and (latest <= 2 or numerator < 60 * denominator))
    ready_score = bool(len(ratings) == 3 and numerator >= 70 * denominator and latest >= 3)
    reasons = sorted({e['reason'] for e in excluded})
    if mark == 'mastered' and weak_score:
        state, reason = 'conflict', 'SELF_REPORT_CONFLICT'
    elif mark == 'weak' and ready_score:
        state, reason = 'conflict', 'CURRENT_MARK_RATING_CONFLICT'
    elif mark == 'weak':
        state, reason = 'weak', 'LEGACY_FORGET_WEAK' if owned else 'CURRENT_WEAK_MARK_UNATTRIBUTED'
    elif weak_score:
        state, reason = 'weak', 'RECENT_LOW_RATING'
    elif ready_score:
        state, reason = 'ready_by_question_rule', 'READY_BY_QUESTION_RULE'
    elif len(ratings) == 3 and numerator >= 60 * denominator and latest >= 3:
        state, reason = 'developing', 'DEVELOPING'
    else:
        state = 'unknown'
        if ratings:
            reason = 'INSUFFICIENT_RATINGS'
        elif mark == 'mastered':
            reason = 'SELF_REPORTED_ONLY'
        elif excluded:
            reason = 'NO_QUALIFIED_RATINGS'
        elif any(e['event_type'].startswith('legacy_') for e in events):
            reason = 'LEGACY_ONLY'
        else:
            reason = 'NO_PRACTICE'
    reasons = sorted(set([*reasons, reason]))
    return dict(question_id=identity, state=state, reason_codes=reasons,
                score=numerator / denominator if denominator else None, numerator=numerator, denominator=denominator,
                rating_days=len(ratings), sparse_evidence=len(ratings) < 3,
                ratings=[dict(event_id=e['event_id'], rating=e['rating'], local_day=e['local_day'],
                              bank_version_id=e['bank_version_id']) for e in ratings], excluded=excluded,
                declaration=mark or None, declaration_origin=origin, status_revision=owner.get('status_revision', 0),
                rule_version=EVIDENCE_RULE)


def knowledge_evidence(questions, *, unavailable_covers=()):
    """All current coverage is required; unavailable coverage cannot disappear."""
    states = [q['evidence']['state'] for q in questions]
    if 'conflict' in states:
        state, reason = 'conflict', 'QUESTION_EVIDENCE_CONFLICT'
    elif 'weak' in states:
        state, reason = 'weak', 'RELATED_QUESTION_WEAK'
    elif unavailable_covers:
        state, reason = 'unknown', 'COVERAGE_INCOMPLETE'
    elif not questions:
        state, reason = 'unknown', 'NO_QUESTION'
    elif any(q.get('mapping_count', 1) > 1 for q in questions):
        state, reason = 'unknown', 'MULTI_COVERAGE_UNATTRIBUTED'
    elif 'unknown' in states:
        state, reason = 'unknown', 'PARTIAL_EVIDENCE'
    elif all(s == 'ready_by_question_rule' for s in states):
        state, reason = 'ready_by_rule', 'READY_BY_RULE'
    else:
        state, reason = 'developing', 'DEVELOPING'
    scores = [q['evidence']['score'] for q in questions if q['evidence']['score'] is not None]
    return dict(state=state, reason_codes=[reason], diagnostic_score=min(scores) if scores else None,
                coverage=dict(sufficient=sum(q['evidence']['rating_days'] == 3 and q.get('mapping_count', 1) == 1
                                             for q in questions), total=len(questions)),
                unavailable_cover_ids=sorted(e['id'] for e in unavailable_covers), rule_version=EVIDENCE_RULE)
