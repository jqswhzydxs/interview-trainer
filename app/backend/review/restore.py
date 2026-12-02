"""Persistent restore authorization. A malformed marker always closes the write gate."""
from uuid import UUID
from sqlalchemy import inspect
from backend.learning.models import AppSetting

KEY = 'review:restore-v1'
FIELDS = {'schema_version', 'restore_id', 'archive_sha256', 'status', 'source_policy', 'confirmed_request_key'}


def _valid(value):
    from backend.review.event_backup_v3 import sha, key
    from backend.review.registry import profiles
    if type(value) is not dict or set(value) != FIELDS or type(value['schema_version']) is not int or value['schema_version'] != 1:
        return False
    try:
        identity = UUID(value['restore_id'])
        if identity.version != 4 or str(identity) != value['restore_id']:
            return False
    except (ValueError, TypeError, AttributeError):
        return False
    policy = value['source_policy']
    if type(policy) is not dict or set(policy) != {'profile_id', 'profile_hash', 'policy_revision'} or type(policy['policy_revision']) is not int or policy['policy_revision'] < 0 or not any(policy['profile_id'] == p['id'] and policy['profile_hash'] == p['config_hash'] for p in profiles().values()):
        return False
    return bool(sha(value['archive_sha256']) and (
        value['status'] == 'pending' and value['confirmed_request_key'] is None or
        value['status'] == 'confirmed' and key(value['confirmed_request_key'])))


def status(session):
    if not inspect(session.connection()).has_table('app_settings'):
        return None
    entry = session.get(AppSetting, KEY)
    if entry is None:
        return None
    if not _valid(entry.value):
        return dict(status='invalid', schema_version=1, reason='RESTORE_CONTEXT_INVALID')
    return dict(entry.value)


def is_pending(engine):
    """Explicit connection every time; no process-local authorization cache."""
    from sqlalchemy.orm import Session
    try:
        with Session(engine) as session:
            value = status(session)
            return value is not None and value['status'] != 'confirmed'
    except Exception:
        # A damaged/unreadable setting cannot turn a restored database writable.
        return True


def confirm(session, body):
    from backend.review.event_backup_v3 import exact, key
    exact(body, 'request_key restore_id archive_sha256', '恢复确认')
    if not key(body['request_key']):
        raise ValueError('恢复确认请求键无效')
    from backend.knowledge.path_security import reject_reserved
    reject_reserved(session, body['request_key'])
    connection = session.connection()
    if connection.exec_driver_sql('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise ValueError('恢复数据库完整性校验失败，保持只读')
    from backend.knowledge.structure import validate_structure
    head = validate_structure(connection)
    if connection.exec_driver_sql('PRAGMA foreign_key_check').fetchone() is not None:
        raise ValueError('恢复数据库外键校验失败，保持只读')
    if head in ('0010', '0011'):
        from backend.knowledge.service import validate_snapshot
        validate_snapshot(session)
        if connection.exec_driver_sql('SELECT 1 FROM knowledge_operation_receipts WHERE request_key=? LIMIT 1',
                                      (body['request_key'],)).fetchone() is not None:
            raise ValueError('恢复确认键与既有知识操作收据冲突')
    if head == '0011':
        from backend.knowledge.goals import validate_snapshot as validate_goals
        validate_goals(session)
    value = status(session)
    if value is None or value['status'] == 'invalid':
        raise ValueError('恢复上下文缺失或无效，保持只读')
    if (body['restore_id'], body['archive_sha256']) != (value['restore_id'], value['archive_sha256']):
        raise ValueError('恢复确认与本次恢复上下文冲突')
    if value['status'] == 'confirmed':
        if value['confirmed_request_key'] != body['request_key']:
            raise ValueError('本次恢复已由不同请求键确认')
        return dict(value, replayed=True)
    from backend.backup.v3 import supported
    from backend.review.events import require_ready
    require_ready(session)
    if supported(session):
        from backend.review.event_backup_v3 import export
        from backend.review.facts import rebuild
        from backend.review.online import rebuild_states, policy
        from backend.review.models import ReviewCommand, ReviewRequest
        if session.get(ReviewCommand, body['request_key']) or session.get(ReviewRequest, body['request_key']):
            raise ValueError('恢复确认键与既有学习请求冲突')
        export(session)  # Full whitelist, event/command/receipt closure before rebuilding.
        if policy(session) != value['source_policy']:
            raise ValueError('恢复来源策略已变化，保持只读')
        rebuild(session)
        rebuild_states(session, discard_cache=True)
    else:
        from backend.review.event_backup import export, validate
        from backend.review.replay import rebuild
        validate(export(session))
        rebuild(session)
    confirmed = dict(value, status='confirmed', confirmed_request_key=body['request_key'])
    session.get(AppSetting, KEY).value = confirmed
    session.flush()
    return dict(confirmed, replayed=False)
