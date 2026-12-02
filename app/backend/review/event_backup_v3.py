"""Strict typed facts and immutable command receipts. Sequence numbers stay local."""
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal
from sqlalchemy import select
from backend.review.models import LearningEvent, SchedulerProfile, ReviewRequest
from backend.review.event_backup import event_data, same_fact, utc_time
from backend.review.calendar import valid_day
from backend.review.offline_profiles import digest
from backend.review.scheduler_profiles import LEGACY_PROFILE_ID

CAPABILITIES = ['typed-learning-v1', 'rating-command-v1', 'c3-shadow-v1']
UID = re.compile(r'^q-[a-zA-Z0-9-]{1,80}$')
HASH = re.compile(r'^[0-9a-f]{64}$')


def projection():
    from backend.review.facts import PROJECTION
    return dict(PROJECTION)


def empty_learning():
    from backend.review.registry import profiles
    return dict(schema_version=1, required_capabilities=list(CAPABILITIES),
                profiles=list(profiles().values()), events=[], requests=[], commands=[],
                projection=projection(), mastery_guards=[])


class Event(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    event_id: str = Field(min_length=1, max_length=160)
    question_id: str = Field(pattern=r'^q-[a-zA-Z0-9-]{1,80}$')
    event_type: Literal['legacy_checkin', 'legacy_forget', 'rating', 'retract']
    occurred_at: str | None
    recorded_at: str
    local_day: str
    timezone: str | None
    time_precision: Literal['day', 'instant']
    source: str = Field(min_length=1, max_length=80)
    profile_id: str
    bank_version_id: str | None
    question_version_id: str | None
    request_key: str | None = Field(max_length=160)
    retracts_event_id: str | None
    rating: int | None
    prior_status: Literal['', 'weak', 'mastered']


def exact(data, fields, label):
    if type(data) is not dict or set(data) != set(fields.split()):
        raise ValueError(label + ' 字段无效')


def key(value):
    return type(value) is str and 1 <= len(value) <= 160


def sha(value):
    return type(value) is str and HASH.fullmatch(value) is not None


def integer(value, minimum=0):
    return type(value) is int and value >= minimum


def _events(events, profile_ids):
    if type(events) is not list:
        raise ValueError('事件必须为数组')
    seen, keys, retracted = {}, set(), set()
    for data in events:
        try:
            Event.model_validate(data)
            utc_time(data['recorded_at'])
            if not valid_day(data['local_day']) or data['profile_id'] not in profile_ids:
                raise ValueError('未知日期或配置')
            if data['request_key'] is not None and not key(data['request_key']):
                raise ValueError('请求键为空')
            if data['time_precision'] == 'day':
                if data['occurred_at'] is not None or data['timezone'] is not None or data['event_type'] == 'rating':
                    raise ValueError('日精度不能伪造时刻或评分')
            else:
                utc_time(data['occurred_at'])
                zone = ZoneInfo(data['timezone'])
                if data['event_type'] == 'rating' and (data['timezone'] != 'Asia/Singapore' or datetime.fromisoformat(data['occurred_at']).astimezone(zone).date().isoformat() != data['local_day']):
                    raise ValueError('真实评分必须符合 Singapore 日期')
            if data['event_type'] == 'rating':
                if type(data['rating']) is not int or not 1 <= data['rating'] <= 4 or data['profile_id'] == LEGACY_PROFILE_ID:
                    raise ValueError('真实评分或配置无效')
            elif data['rating'] is not None:
                raise ValueError('非评分不能含评分')
            if data['event_type'].startswith('legacy_') and data['profile_id'] != LEGACY_PROFILE_ID:
                raise ValueError('旧事实必须使用旧配置')
            if data['event_type'] != 'legacy_forget' and data['prior_status']:
                raise ValueError('仅旧忘记包含掌握快照')
        except (ValidationError, ValueError, TypeError, KeyError) as error:
            raise ValueError('学习事件结构或时间无效') from error
        if data['event_id'] in seen or data['request_key'] is not None and data['request_key'] in keys:
            raise ValueError('事件 ID 或幂等键重复')
        target_id = data['retracts_event_id']
        if data['event_type'] == 'retract':
            target = seen.get(target_id)
            if not target or target['event_type'] == 'retract' or target_id in retracted or (target['question_id'], target['local_day'], target['profile_id']) != (data['question_id'], data['local_day'], data['profile_id']):
                raise ValueError('撤销目标缺失、重复或归属不一致')
            if target['event_type'] == 'rating' and (data['occurred_at'] is None or datetime.fromisoformat(data['occurred_at']) < datetime.fromisoformat(target['occurred_at'])):
                raise ValueError('撤销不得早于目标')
            if target['event_type'] == 'rating' and (data['time_precision'] != 'instant' or data['timezone'] != 'Asia/Singapore'):
                raise ValueError('真实评分撤销时间无效')
            retracted.add(target_id)
        elif target_id is not None:
            raise ValueError('普通事实不能携带撤销目标')
        seen[data['event_id']] = data
        if data['request_key'] is not None:
            keys.add(data['request_key'])
    effective_days = set()
    for data in events:
        if data['event_type'] == 'rating' and data['event_id'] not in retracted:
            day = (data['question_id'], data['local_day'])
            if day in effective_days:
                raise ValueError('同题同日存在多个有效评分')
            effective_days.add(day)
    return seen


def _requests(requests, events):
    if type(requests) is not list:
        raise ValueError('旧请求必须为数组')
    by_key = {e['request_key']: e for e in events.values() if e['request_key'] is not None}
    keys = set()
    for request in requests:
        exact(request, 'request_key question_id action result', '旧请求')
        k, action, result = request['request_key'], request['action'], request['result']
        if not key(k) or k in keys or type(request['question_id']) is not str or not UID.fullmatch(request['question_id']):
            raise ValueError('旧请求键或题目无效')
        if action not in ('checkin', 'forget', 'undo-checkin', 'undo-forget') or type(result) is not dict or type(result.get('changed')) is not bool or type(result.get('review')) is not dict:
            raise ValueError('旧请求结果无效')
        event = by_key.get(k)
        if bool(event) != result['changed']:
            raise ValueError('旧请求结果与事件不一致')
        if event:
            target = events[event['retracts_event_id']] if event['event_type'] == 'retract' else event
            allowed = {'checkin': ('legacy_checkin',), 'forget': ('legacy_forget',),
                       'undo-checkin': ('legacy_checkin', 'rating'), 'undo-forget': ('legacy_forget', 'rating')}
            if event['question_id'] != request['question_id'] or target['event_type'] not in allowed[action] or action.startswith('undo-') != (event['event_type'] == 'retract'):
                raise ValueError('旧请求载荷与事实不一致')
            if target['event_type'] == 'rating' and ((action == 'undo-checkin') != (target['rating'] > 1)):
                raise ValueError('旧撤销动作与评分不一致')
        keys.add(k)
    return keys


def _state(state, payload, rows, profiles):
    exact(state, 'question_uid local_day timezone policy question_facts_hash active_rating last_rating counts schedule undo_effects', '评分状态')
    if state['question_uid'] != payload['question_uid'] or state['local_day'] != payload['observed_local_day'] or state['timezone'] != 'Asia/Singapore' or not sha(state['question_facts_hash']):
        raise ValueError('评分结果状态身份或日期无效')
    policy = state['policy']
    exact(policy, 'profile_id profile_hash policy_revision', '评分结果策略')
    if policy['profile_id'] not in profiles or profiles[policy['profile_id']]['config_hash'] != policy['profile_hash'] or type(policy['policy_revision']) is not int or policy['policy_revision'] != payload['expected_policy_revision'] or policy['profile_id'] != rows[-1]['profile_id']:
        raise ValueError('评分结果策略与命令不一致')
    for name in ('active_rating', 'last_rating'):
        rating = state[name]
        if rating is not None:
            exact(rating, 'event_id rating local_day', '状态评分')
            if not key(rating['event_id']) or type(rating['rating']) is not int or not 1 <= rating['rating'] <= 4 or not valid_day(rating['local_day']):
                raise ValueError('状态评分无效')
    expected_active = None if payload['action'] == 'retract' else {k: rows[-1][k] for k in ('event_id', 'rating', 'local_day')}
    if state['active_rating'] != expected_active or expected_active is not None and state['last_rating'] != expected_active:
        raise ValueError('状态有效评分与命令不一致')
    exact(state['counts'], 'success_days effective_rating_days', '评分计数')
    if any(not integer(v) for v in state['counts'].values()):
        raise ValueError('评分计数无效')
    exact(state['schedule'], 'due_day converted reason_codes overdue_days', '评分计划')
    schedule = state['schedule']
    if schedule['due_day'] is not None and not valid_day(schedule['due_day']) or type(schedule['converted']) is not bool or type(schedule['reason_codes']) is not list or any(type(r) is not str for r in schedule['reason_codes']) or not integer(schedule['overdue_days']):
        raise ValueError('评分计划无效')
    exact(state['undo_effects'], 'checkin forget', '评分撤销影响')
    if any(type(v) is not list or any(not key(i) for i in v) or len(set(v)) != len(v) for v in state['undo_effects'].values()):
        raise ValueError('评分撤销影响无效')


def _commands(commands, events, profiles, request_keys):
    if type(commands) is not list:
        raise ValueError('命令必须为数组')
    keys, linked, command_events = set(request_keys), set(), {}
    for command in commands:
        exact(command, 'request_key payload payload_hash event_ids result receipt', '命令')
        k, payload, result, receipt = (command[n] for n in ('request_key', 'payload', 'result', 'receipt'))
        if not key(k) or k in keys or type(payload) is not dict or payload.get('request_key') != k or not sha(command['payload_hash']) or digest(dict(payload=payload, receipt=receipt)) != command['payload_hash']:
            raise ValueError('命令键或载荷摘要无效')
        ids = command['event_ids']
        if type(ids) is not list or any(type(i) is not str or i not in events for i in ids) or len(set(ids)) != len(ids) or linked.intersection(ids):
            raise ValueError('命令事件关联无效')
        if payload.get('action') == 'switch':
            exact(payload, 'action request_key preview_token preview_digest ack_loss_digest', '策略切换载荷')
            exact(receipt, 'schema_version source_profile_id source_profile_hash target_profile_id target_profile_hash source_policy_revision result_policy_revision confirmed_loss_digest input_hash', '策略切换收据')
            if ids or not key(payload['preview_token']) or not sha(payload['preview_digest']) or not sha(payload['ack_loss_digest']):
                raise ValueError('策略切换来源标识无效')
            if type(receipt['schema_version']) is not int or receipt['schema_version'] != 1 or not integer(receipt['source_policy_revision']) or type(receipt['result_policy_revision']) is not int or receipt['result_policy_revision'] != receipt['source_policy_revision'] + 1 or receipt['confirmed_loss_digest'] != payload['ack_loss_digest'] or not sha(receipt['input_hash']):
                raise ValueError('策略切换收据版本或摘要无效')
            for side in ('source', 'target'):
                if receipt[side+'_profile_id'] not in profiles or profiles[receipt[side+'_profile_id']]['config_hash'] != receipt[side+'_profile_hash']:
                    raise ValueError('策略收据缺少完整配置闭包')
            expected = dict(changed=True, policy=dict(profile_id=receipt['target_profile_id'], profile_hash=receipt['target_profile_hash'], policy_revision=receipt['result_policy_revision']))
            if result != expected or type(result.get('changed')) is not bool:
                raise ValueError('策略切换结果与收据不一致')
        else:
            action = payload.get('action')
            fields = 'action question_uid target_event_id request_key observed_local_day expected_question_facts_hash expected_policy_revision'
            if action in ('rating', 'replace'):
                fields += ' rating'
            exact(payload, fields, '评分载荷')
            if action not in ('rating', 'replace', 'retract') or receipt is not None or type(payload['question_uid']) is not str or not UID.fullmatch(payload['question_uid']) or not valid_day(payload['observed_local_day']) or not sha(payload['expected_question_facts_hash']) or not integer(payload['expected_policy_revision']):
                raise ValueError('评分载荷无效')
            if action != 'retract' and (type(payload['rating']) is not int or not 1 <= payload['rating'] <= 4):
                raise ValueError('评分等级无效')
            if len(ids) != (2 if action == 'replace' else 1):
                raise ValueError('命令事件数无效')
            rows = [events[i] for i in ids]
            if any(e['question_id'] != payload['question_uid'] or e['local_day'] != payload['observed_local_day'] for e in rows) or rows[0]['request_key'] != k or any(e['request_key'] is not None for e in rows[1:]):
                raise ValueError('命令题目或请求关联无效')
            if action == 'rating':
                if payload['target_event_id'] is not None or rows[0]['event_type'] != 'rating':
                    raise ValueError('新增评分关联无效')
            else:
                target = events.get(payload['target_event_id'])
                if not target or target['event_type'] != 'rating' or rows[0]['event_type'] != 'retract' or rows[0]['retracts_event_id'] != target['event_id']:
                    raise ValueError('评分撤销关联无效')
            if action != 'retract' and (rows[-1]['event_type'] != 'rating' or rows[-1]['rating'] != payload['rating'] or rows[-1]['local_day'] != payload['observed_local_day']):
                raise ValueError('命令评分与事实不一致')
            exact(result, 'changed event_ids state', '评分命令结果')
            if result['changed'] is not True or result['event_ids'] != ids or type(result['state']) is not dict or result['state'].get('question_uid') != payload['question_uid']:
                raise ValueError('评分命令结果与事实不一致')
            _state(result['state'], payload, rows, profiles)
        linked.update(ids)
        command_events[k] = set(ids)
        keys.add(k)
    for event in events.values():
        if event['event_type'] == 'rating' and event['event_id'] not in linked:
            raise ValueError('真实评分缺少完整命令')
        if event['request_key'] is not None and event['request_key'] not in request_keys and event['event_id'] not in command_events.get(event['request_key'], set()):
            raise ValueError('事件不属于对应的请求或命令')


def _validate(learning):
    from backend.review.registry import validate_profiles
    exact(learning, 'schema_version required_capabilities profiles events requests commands projection mastery_guards', 'v3 学习数据')
    if type(learning['schema_version']) is not int or learning['schema_version'] != 1 or learning['required_capabilities'] != CAPABILITIES or learning['projection'] != projection():
        raise ValueError('未知 v3 schema、能力或投影解释器')
    validate_profiles(learning['profiles'])
    profile_map = {p['id']: p for p in learning['profiles']}
    events = _events(learning['events'], profile_map)
    request_keys = _requests(learning['requests'], events)
    _commands(learning['commands'], events, profile_map, request_keys)
    guards = learning['mastery_guards']
    if type(guards) is not list:
        raise ValueError('掌握保护必须为数组')
    guard_ids = set()
    for guard in guards:
        exact(guard, 'event_id status_revision', '掌握保护')
        target = events.get(guard['event_id'])
        if not target or target['event_type'] != 'legacy_forget' or target['profile_id'] != LEGACY_PROFILE_ID or target['time_precision'] != 'instant' or not integer(guard['status_revision'], 1) or guard['event_id'] in guard_ids:
            raise ValueError('掌握保护关联或版本无效')
        guard_ids.add(guard['event_id'])
    return learning


def validate(learning):
    try:
        # This rejects NaN even inside saved receipts and result metadata.
        digest(learning)
        return _validate(learning)
    except (KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError('v3 学习数据字段或关联无效') from error


def transport_records(learning):
    from backend.review.facts import project
    return project(learning['events'])


def export(session):
    from backend.review.models import ReviewCommand, MasteryGuard
    from backend.review.facts import read_events
    data = empty_learning()
    data.update(profiles=[dict(id=p.id, config=p.config, config_hash=p.config_hash) for p in session.scalars(select(SchedulerProfile).order_by(SchedulerProfile.id))],
                events=read_events(session),
                requests=[dict(request_key=r.request_key, question_id=r.question_id, action=r.action, result=r.result) for r in session.scalars(select(ReviewRequest).order_by(ReviewRequest.request_key))],
                commands=[dict(request_key=r.request_key, payload=r.payload, payload_hash=r.payload_hash, event_ids=r.event_ids, result=r.result, receipt=r.receipt) for r in session.scalars(select(ReviewCommand).order_by(ReviewCommand.request_key))],
                mastery_guards=[dict(event_id=r.event_id, status_revision=r.status_revision) for r in session.scalars(select(MasteryGuard).order_by(MasteryGuard.event_id))])
    validate(data)
    return data


def combined(session, learning):
    from backend.knowledge.path_security import reject_reserved
    for section in ('events', 'requests', 'commands'):
        for row in learning[section]:
            reject_reserved(session, row.get('request_key'))
    current = export(session)
    for section, identity in (('events', 'event_id'), ('requests', 'request_key'), ('commands', 'request_key'), ('profiles', 'id'), ('mastery_guards', 'event_id')):
        existing = {r[identity]: r for r in current[section]}
        for row in learning[section]:
            prior = existing.get(row[identity])
            if prior is not None and not (same_fact(prior, row) if section == 'events' else prior == row):
                if section == 'events':
                    raise ValueError('相同事件 ID 的事实载荷冲突')
                raise ValueError('相同事件 ID 的事实载荷冲突，或配置、命令保护记录冲突')
            if prior is None:
                current[section].append(row)
                existing[row[identity]] = row
    validate(current)
    return current


def check_conflicts(session, learning):
    combined(session, learning)


def preview_records(session, learning):
    return transport_records(combined(session, learning))


def merge(session, learning):
    from backend.review.models import ReviewCommand, MasteryGuard
    check_conflicts(session, learning)
    for data in learning['profiles']:
        if not session.get(SchedulerProfile, data['id']):
            session.add(SchedulerProfile(**data))
    session.flush()
    for data in learning['events']:
        if not session.scalar(select(LearningEvent).where(LearningEvent.event_id == data['event_id'])):
            session.add(LearningEvent(**data))
            session.flush()
    for model, section, identity in ((ReviewRequest, 'requests', 'request_key'), (ReviewCommand, 'commands', 'request_key'), (MasteryGuard, 'mastery_guards', 'event_id')):
        for data in learning[section]:
            if not session.get(model, data[identity]):
                session.add(model(**data))
    session.flush()
