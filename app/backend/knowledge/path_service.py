"""Stateless signed pagination with a fixed observation and live validity gate."""
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
from uuid import uuid4
from pydantic import ValidationError
from sqlalchemy.orm import Session
from backend.review.offline_calendar import singapore_zone
from . import goals
from .path_errors import PathError, require_path
from .path_schemas import ComputeRequest
from .path_security import incarnation, signing_config, sign, verify
from .path_snapshot import capture, calculate
from .mastery import instant, question_evidence, effective_events
from .rules import digest

CURSOR_FIELDS = {'signing_schema', 'purpose', 'cursor_schema', 'key_id', 'db_incarnation', 'anchor_id',
    'learner_binding', 'scope', 'goal_id', 'goal_revision_id', 'T0', 'D0', 'timezone', 'window_start', 'window_end',
    'S0', 'events_hash', 'input_digest', 'validity_fingerprint', 'result_digest', 'rule_refs', 'config_refs',
    'code_refs', 'page_size', 'next_offset', 'total_count', 'issued_at', 'expires_at'}
ANCHOR_INPUTS = {'T', 'D', 'S', 'T0', 'D0', 'S0', 'at', 'local_day', 'observation', 'snapshot', 'events', 'input_digest'}


def now():
    return goals.now()


def code_refs():
    backend = Path(__file__).resolve().parents[1]
    files = sorted([*Path(__file__).parent.glob('*.py'), *(backend/'review').glob('*.py'),
                    backend/'review/fsrs_profile_v1.json'])
    return {p.relative_to(backend).as_posix(): sha256(p.read_bytes()).hexdigest() for p in files}


def _goal_valid(draft, timestamp):
    provenance = draft['provenance']
    if provenance['validity'] == 'withdrawn':
        raise PathError('GOAL_SOURCE_WITHDRAWN', 409)
    if provenance['validity'] == 'expired' or provenance['valid_until'] and instant(timestamp) >= instant(provenance['valid_until']):
        raise PathError('GOAL_SOURCE_EXPIRED', 409)
    require_path(draft['status'] == 'active', 'GOAL_ARCHIVED', 409)
    require_path(provenance['validity'] != 'unknown' or provenance['accepted_snapshot_for_learning'],
                 'GOAL_SNAPSHOT_CONFIRMATION_REQUIRED', 409)


def _time_valid(anchor, timestamp):
    current = instant(timestamp)
    require_path(current >= instant(anchor['T0']), 'PAGE_CLOCK_CHANGED', 409)
    day = current.astimezone(singapore_zone()).date().isoformat()
    require_path(day == anchor['D0'], 'PAGE_DAY_CHANGED', 409)
    require_path(current < instant(anchor['expires_at']), 'PAGE_EXPIRED', 409)


def _validity(snapshot, goal, session, timestamp):
    current = instant(timestamp)
    day = current.astimezone(singapore_zone()).date()
    eligibility = [dict(event_id=e['event_id'],
        occurred_eligible=e['time_precision'] == 'day' or instant(e['occurred_at']) <= current,
        window_eligible=(day-timedelta(days=29)).isoformat() <= e['local_day'] <= day.isoformat())
        for e in snapshot['learning']['events']]
    material = dict(learner_binding=snapshot['learner_binding'], scope=snapshot['scope'],
        goal=goal, owner=goals._owner_context(session, snapshot['scope']),
        graph=snapshot['graph'], source_observations=snapshot['source_observations'],
        catalog=snapshot['review']['catalog'], events=snapshot['learning']['events'],
        max_sequence=snapshot['sequence_cutoff'], events_hash=snapshot['events_hash'],
        mastery=snapshot['review']['mastery'], mastery_metadata=snapshot['review']['mastery_metadata'],
        policy=snapshot['review']['policy'], profiles=snapshot['review']['profiles'],
        actual_config=snapshot['actual_config'], rules=snapshot['versions'], code_refs=code_refs(),
        feature_state=goals.capabilities(session), db_incarnation=incarnation(session), key_id=signing_config()[0],
        local_day=day.isoformat(), timezone='Asia/Singapore',
        window_start=(day-timedelta(days=29)).isoformat(), window_end=day.isoformat(), eligibility=eligibility)
    return digest(material), material['code_refs']


def _capture_current(session, request, timestamp, anchor=None):
    goals.require_enabled(session)
    row = goals.authorized(session, request['goal_id'], request['scope'])
    goal = goals.dto(session, row)
    draft = goal['current_revision']['payload']
    _goal_valid(draft, timestamp)
    if anchor:
        _time_valid(anchor, timestamp)
    try:
        snapshot = capture(session, request['scope'], draft, at=timestamp)
    except PathError as error:
        if anchor and error.code == 'GOAL_SOURCE_UNAVAILABLE':
            raise PathError('PATH_INPUT_CHANGED', 409) from error
        raise
    require_path(goal['current_revision']['id'] == request['goal_revision_id'], 'PATH_INPUT_CHANGED', 409)
    fingerprint, code = _validity(snapshot, goal, session, timestamp)
    if anchor:
        require_path(fingerprint == anchor['validity_fingerprint'], 'PATH_INPUT_CHANGED', 409)
    return snapshot, goal, fingerprint, code


def _validate_cursor_claims(anchor, request):
    require_path(type(anchor['cursor_schema']) is int and anchor['cursor_schema'] == 1
        and anchor['learner_binding'] == 'local-single-user-v1' and anchor['timezone'] == 'Asia/Singapore'
        and all(anchor[k] == request[k] for k in ('scope', 'goal_id', 'goal_revision_id', 'page_size'))
        and type(anchor['next_offset']) is int and type(anchor['total_count']) is int
        and 0 < anchor['next_offset'] < anchor['total_count']
        and anchor['next_offset'] % anchor['page_size'] == 0, 'CURSOR_INVALID', 400)
    day = instant(anchor['T0']).astimezone(singapore_zone()).date()
    require_path(anchor['D0'] == day.isoformat() and anchor['window_start'] == (day-timedelta(days=29)).isoformat()
        and anchor['window_end'] == day.isoformat() and anchor['issued_at'] == anchor['T0']
        and type(anchor['S0']) is int and anchor['S0'] >= 0, 'CURSOR_INVALID', 400)


def _anchored(snapshot, anchor, goal, code):
    snapshot = deepcopy(snapshot)
    snapshot['at'], snapshot['local_day'] = anchor['T0'], anchor['D0']
    snapshot['review']['at'], snapshot['review']['local_day'] = anchor['T0'], anchor['D0']
    snapshot['learning'].update(at=anchor['T0'], local_day=anchor['D0'], sequence_cutoff=anchor['S0'])
    snapshot['sequence_cutoff'] = anchor['S0']
    effective = effective_events(snapshot['learning']['events'], anchor['T0'], anchor['D0'], anchor['S0'])
    for question in snapshot['questions']:
        question['evidence'] = question_evidence(question, snapshot['learning'], effective=effective)
    snapshot['goal'] = goal
    snapshot['code_refs'] = code
    return snapshot


def compute(engine, body, *, opening=None):
    require_path(type(body) is dict and not ANCHOR_INPUTS.intersection(body), 'CLIENT_ANCHOR_NOT_ALLOWED')
    require_path(bool(body.get('goal_id')), 'GOAL_REQUIRED')
    try:
        request = ComputeRequest.model_validate(body).model_dump()
    except ValidationError as error:
        raise PathError('PATH_REQUEST_INVALID') from error
    continuing = request['cursor'] is not None
    timestamp = now()
    with Session(engine) as session:
        session.connection().exec_driver_sql('BEGIN')
        if continuing:
            anchor = verify(request['cursor'], session, 'path-cursor', CURSOR_FIELDS)
            _validate_cursor_claims(anchor, request)
            snapshot, goal, fingerprint, code = _capture_current(session, request, timestamp, anchor)
            offset = anchor['next_offset']
        else:
            snapshot, goal, fingerprint, code = _capture_current(session, request, timestamp)
            day = instant(timestamp).astimezone(singapore_zone()).date()
            anchor = dict(signing_schema=1, purpose='path-cursor', cursor_schema=1,
                key_id=signing_config()[0], db_incarnation=incarnation(session), anchor_id=str(uuid4()),
                learner_binding=snapshot['learner_binding'], scope=request['scope'], goal_id=goal['id'],
                goal_revision_id=goal['current_revision']['id'], T0=timestamp, D0=day.isoformat(),
                timezone='Asia/Singapore', window_start=(day-timedelta(days=29)).isoformat(), window_end=day.isoformat(),
                S0=snapshot['sequence_cutoff'], events_hash=snapshot['events_hash'], validity_fingerprint=fingerprint,
                rule_refs=snapshot['versions'], config_refs=snapshot['actual_config'], code_refs=code,
                page_size=request['page_size'], issued_at=timestamp,
                expires_at=goals.deadline(timestamp, goal['current_revision']['payload']['provenance']['valid_until']))
            offset = 0
    frozen = _anchored(snapshot, anchor, goal, code)
    input_digest = digest(frozen)
    result = calculate(frozen)
    result_digest = digest(result)
    count = len(result['steps'])
    if continuing:
        require_path(anchor['input_digest'] == input_digest and anchor['result_digest'] == result_digest
            and anchor['total_count'] == count and anchor['events_hash'] == snapshot['events_hash']
            and anchor['code_refs'] == code, 'PATH_INPUT_CHANGED', 409)
    anchor.update(input_digest=input_digest, result_digest=result_digest, total_count=count)
    # A new independent read observes changes that committed during calculation.
    checked_at = now()
    with Session(engine) as session:
        session.connection().exec_driver_sql('BEGIN')
        _capture_current(session, request, checked_at, anchor)
    if opening is not None:
        row = next((r for r in result['steps'] if r['id'] == opening['knowledge_id']), None)
        question = row.get('question') if row else None
        require_path(row is not None and row['can_open'] and question is not None and
            (question['id'], question['kind'], question['scope']) ==
            (opening['question_id'], opening['question_kind'], opening['question_scope']), 'PATH_INPUT_CHANGED', 409)
        return dict(allowed=True, checked_at=checked_at, knowledge_id=row['id'],
            question_id=question['id'], question_kind=question['kind'], question_scope=question['scope'],
            executable_now=row['executable_now'], can_produce_new_qualified_rating=row['can_produce_new_qualified_rating'])
    end = min(offset + request['page_size'], count)
    next_cursor = sign(dict(anchor, next_offset=end)) if end < count else None
    response = deepcopy(result)
    response['full_path_ids'] = response.pop('path_ids')
    response.update(path_run_id=anchor['anchor_id'], anchor_id=anchor['anchor_id'],
        path_ids=response['full_path_ids'][offset:end], steps=response['steps'][offset:end],
        T0=anchor['T0'], D0=anchor['D0'], S0=anchor['S0'], timezone=anchor['timezone'],
        window_start=anchor['window_start'], window_end=anchor['window_end'],
        events_hash=anchor['events_hash'], input_digest=input_digest, validity_fingerprint=fingerprint,
        result_digest=result_digest, offset=offset, total_count=count, next_cursor=next_cursor,
        checked_at=checked_at, expires_at=anchor['expires_at'],
        goal_id=goal['id'], goal_revision_id=goal['current_revision']['id'],
        versions=dict(rules=anchor['rule_refs'], code_refs=code, config=anchor['config_refs']))
    return response
