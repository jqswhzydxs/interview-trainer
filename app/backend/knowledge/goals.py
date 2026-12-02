"""Versioned user goals and durable global idempotency; no knowledge publication."""
from copy import deepcopy
from datetime import datetime, time, timedelta, timezone
import os
from uuid import uuid4
from pydantic import ValidationError
from sqlalchemy import delete, inspect, select
from backend.learning.models import AppSetting
from backend.resume.models import ResumeDocument
from backend.review.offline_calendar import singapore_zone
from . import service as knowledge
from .models import Receipt as KnowledgeReceipt
from .path_errors import PathError, require_path
from .path_models import Goal, GoalRevision, GoalReceipt, CommandKey
from .path_schemas import GoalDraft, GoalConfirmRequest
from .path_snapshot import published_graph, validate_requirement_refs
from .path_security import (available, incarnation, key_digest, lookup, new_key_valid,
                            sign, signing_config, unsigned_payload, verify)
from .mastery import instant
from .rules import digest

CAPABILITY = 'learning-path-goals-v2'
TABLES = (Goal.__tablename__, GoalRevision.__tablename__, GoalReceipt.__tablename__, CommandKey.__tablename__)
PREVIEW_FIELDS = {'signing_schema', 'purpose', 'key_id', 'db_incarnation', 'action', 'scope', 'goal_id',
                  'expected_revision_id', 'request_key', 'draft', 'context_digest', 'issued_at', 'expires_at'}


def now():
    return datetime.now(timezone.utc).isoformat()


def capabilities(session):
    schema = inspect(session.connection())
    ready = all(schema.has_table(table) for table in TABLES)
    signing = False
    if ready:
        try:
            signing_config(); incarnation(session)
            signing = True
        except PathError:
            pass
    return dict(schema_ready=ready, signing_configured=signing,
        enabled=ready and signing and os.getenv('LEARNING_PATH_ENABLED', '1') != '0'
            and knowledge.capabilities(session)['enabled'], capability=CAPABILITY,
        evidence_rule='path-evidence-v1-proposed', path_rule='learning-path-v2-proposed',
        pagination_rule='path-pagination-v1-proposed', persistent_path_cache=False)


def require_enabled(session):
    cap = capabilities(session)
    require_path(cap['schema_ready'], 'PATH_SCHEMA_REQUIRED', 409)
    require_path(cap['signing_configured'], 'SIGNING_NOT_CONFIGURED', 409)
    require_path(cap['enabled'], 'PATH_DISABLED', 409)
    from backend.review.restore import status
    restored = status(session)
    require_path(restored is None or restored['status'] == 'confirmed', 'RESTORE_PENDING', 409)


def _scope(session, scope):
    try:
        knowledge._scope(session, scope)
    except ValueError as error:
        raise PathError('SCOPE_MISMATCH', 404) from error


def authorized(session, identity, scope):
    _scope(session, scope)
    row = session.get(Goal, identity)
    require_path(row is not None and row.scope == scope, 'GOAL_NOT_FOUND', 404)
    return row


def revision_hash(row):
    return digest(dict(id=row.id, goal_id=row.goal_id, parent_id=row.parent_id, ordinal=row.ordinal,
        payload=row.payload, created_at=row.created_at, reviewer_label=row.reviewer_label,
        actor_kind=row.actor_kind, confirmed=row.confirmed))


def revision_dto(row):
    require_path(row is not None and row.payload_hash == revision_hash(row), 'GOAL_FACT_INVALID')
    require_path(row.confirmed is True, 'GOAL_UNCONFIRMED', 409)
    try:
        GoalDraft.model_validate(row.payload)
    except ValidationError as error:
        raise PathError('GOAL_FACT_INVALID') from error
    return dict(id=row.id, parent_id=row.parent_id, ordinal=row.ordinal, payload=deepcopy(row.payload),
                hash=row.payload_hash, confirmed=row.confirmed, actor_kind=row.actor_kind,
                reviewer_label=row.reviewer_label, created_at=row.created_at)


def dto(session, row):
    revision = session.get(GoalRevision, row.current_revision_id)
    require_path(revision is not None and revision.goal_id == row.id and revision.ordinal == row.revision_counter,
                 'GOAL_FACT_INVALID')
    return dict(id=row.id, scope=row.scope, owner_resume_id=row.owner_resume_id,
                revision_counter=row.revision_counter, current_revision=revision_dto(revision))


def get(session, identity, scope, *, history=False):
    require_enabled(session)
    row = authorized(session, identity, scope)
    result = dto(session, row)
    if history:
        result['history'] = [revision_dto(r) for r in session.scalars(select(GoalRevision).where(
            GoalRevision.goal_id == identity).order_by(GoalRevision.ordinal))]
    return result


def list_goals(session, scope):
    require_enabled(session); _scope(session, scope)
    return dict(scope=scope, items=[dto(session, g) for g in session.scalars(select(Goal).where(
        Goal.scope == scope).order_by(Goal.id))])


def _owner_context(session, scope):
    if scope == 'public':
        return None
    doc = session.get(ResumeDocument, scope[7:])
    require_path(doc is not None, 'SCOPE_MISMATCH', 404)
    return dict(id=doc.id, sha256=doc.sha256, analysis_version=doc.analysis_version,
                created_at=doc.created_at, updated_at=doc.updated_at)


def draft_context(session, scope, payload, *, require_current=True, require_usable=True):
    try:
        draft = GoalDraft.model_validate(payload).model_dump()
    except ValidationError as error:
        raise PathError('GOAL_SCHEMA_INVALID') from error
    _scope(session, scope)
    require_path(draft['provenance']['source_scope'] == scope, 'SCOPE_MISMATCH', 404)
    graph = published_graph(session, scope, draft['graph_release_id'], draft['public_base_release_id'],
                            require_current=require_current)
    validate_requirement_refs(graph, draft['requirements'], scope, require_usable=require_usable)
    return draft, dict(graph=graph, owner=_owner_context(session, scope))


def deadline(timestamp, valid_until=None):
    anchor = instant(timestamp)
    day = anchor.astimezone(singapore_zone()).date()
    midnight = datetime.combine(day + timedelta(days=1), time(), tzinfo=singapore_zone()).astimezone(timezone.utc)
    values = [anchor + timedelta(minutes=30), midnight]
    if valid_until:
        values.append(instant(valid_until))
    return min(values).isoformat()


def preview(session, scope, payload=None, *, identity=None, expected_revision_id=None, action='create', at=None):
    require_enabled(session); _scope(session, scope)
    require_path(action in ('create', 'revise', 'delete') and (action == 'create') == (identity is None), 'GOAL_COMMAND_INVALID')
    current = None
    if identity is not None:
        current = authorized(session, identity, scope)
        require_path(current.current_revision_id == expected_revision_id, 'GOAL_REVISION_CHANGED', 409)
    else:
        require_path(expected_revision_id is None, 'GOAL_COMMAND_INVALID')
    if action == 'delete':
        require_path(payload is None, 'GOAL_COMMAND_INVALID')
        draft, context = None, dict(goal=dto(session, current), owner=_owner_context(session, scope))
    else:
        draft, context = draft_context(session, scope, payload)
        context['goal'] = dto(session, current) if current else None
    timestamp = at or now()
    claims = dict(signing_schema=1, purpose='goal-preview', key_id=signing_config()[0], db_incarnation=incarnation(session),
        action=action, scope=scope, goal_id=identity or 'goal-'+str(uuid4()), expected_revision_id=expected_revision_id,
        request_key=str(uuid4()), draft=draft, context_digest=digest(context), issued_at=timestamp,
        expires_at=deadline(timestamp, draft['provenance']['valid_until'] if draft else None))
    require_path(lookup(session, claims['request_key']) is None, 'REQUEST_CONFLICT', 409)
    _other_key_conflict(session, claims['request_key'])
    if action == 'create':
        require_path(session.get(Goal, claims['goal_id']) is None, 'REQUEST_CONFLICT', 409)
    return dict(scope=scope, action=action, goal_id=claims['goal_id'], request_key=claims['request_key'],
        preview=sign(claims), draft=deepcopy(draft), expected_revision_id=expected_revision_id,
        expires_at=claims['expires_at'], context_digest=claims['context_digest'],
        deletion_notice='删除正文与内容收据；最小退役占键无限期保留，旧备份不随当前删除清理。' if action == 'delete' else None)


def _other_key_conflict(session, key):
    from backend.review.models import ReviewCommand, ReviewRequest, LearningEvent
    from backend.review.restore import status
    restored = status(session)
    require_path(not restored or restored.get('confirmed_request_key') != key, 'REQUEST_CONFLICT', 409)
    require_path(session.get(ReviewCommand, key) is None and session.get(ReviewRequest, key) is None
        and session.scalar(select(LearningEvent.event_id).where(LearningEvent.request_key == key)) is None
        and session.scalar(select(KnowledgeReceipt.request_key).where(KnowledgeReceipt.request_key == key)) is None,
        'REQUEST_CONFLICT', 409)


def confirm(session, action, body, *, identity=None, at=None):
    try:
        body = GoalConfirmRequest.model_validate(body).model_dump()
    except ValidationError as error:
        raise PathError('GOAL_COMMAND_INVALID') from error
    key, scope = body['request_key'], body['scope']
    require_path(new_key_valid(key), 'INVALID_REQUEST_KEY')
    guard = lookup(session, key)
    if guard and guard.state == 'retired':
        raise PathError('REQUEST_KEY_RETIRED', 409)
    require_enabled(session)
    command = dict(action=action, identity=identity, body=deepcopy(body))
    if guard:
        receipt = session.get(GoalReceipt, key)
        require_path(receipt is not None and receipt.key_digest == guard.key_digest, 'REQUEST_GUARD_INVALID', 503)
        authorized(session, receipt.goal_id, scope)
        require_path(receipt.payload_hash == digest(receipt.payload) and receipt.payload == command,
                     'REQUEST_CONFLICT', 409)
        return deepcopy(receipt.result)
    _other_key_conflict(session, key)
    claims = verify(body['preview'], session, 'goal-preview', PREVIEW_FIELDS)
    require_path(claims['request_key'] == key and claims['scope'] == scope and claims['action'] == action
        and ((action == 'create' and identity is None) or (action != 'create' and identity == claims['goal_id'])),
        'REQUEST_CONFLICT', 409)
    timestamp = at or now()
    require_path(instant(timestamp) >= instant(claims['issued_at']), 'PAGE_CLOCK_CHANGED', 409)
    require_path(instant(timestamp) < instant(claims['expires_at']), 'PREVIEW_EXPIRED', 409)
    _scope(session, scope)
    row = None
    if action != 'create':
        row = authorized(session, identity, scope)
        require_path(row.current_revision_id == claims['expected_revision_id'], 'GOAL_REVISION_CHANGED', 409)
    if action == 'delete':
        context = dict(goal=dto(session, row), owner=_owner_context(session, scope))
        require_path(claims['draft'] is None and digest(context) == claims['context_digest'], 'GOAL_PREVIEW_CHANGED', 409)
        session.add(CommandKey(key_digest=key_digest(key), guard_schema=1, state='retired'))
        session.flush()
        # DB trigger retires all live keys before parent/cascaded content removal.
        session.execute(delete(Goal).where(Goal.id == row.id)); session.flush(); session.expire_all()
        return dict(deleted=True)
    require_path(action in ('create', 'revise'), 'GOAL_COMMAND_INVALID')
    draft, context = draft_context(session, scope, claims['draft'])
    context['goal'] = dto(session, row) if row else None
    require_path(digest(context) == claims['context_digest'], 'GOAL_PREVIEW_CHANGED', 409)
    require_path(bool(body['reviewer_label'].strip()), 'REVIEW_DECLARATION_REQUIRED')
    if row is None:
        require_path(session.get(Goal, claims['goal_id']) is None, 'REQUEST_CONFLICT', 409)
        row = Goal(id=claims['goal_id'], scope=scope, owner_resume_id=None if scope == 'public' else scope[7:],
                   current_revision_id=None, revision_counter=1)
        session.add(row); session.flush()
    revision = GoalRevision(id='goalrev-'+str(uuid4()), goal_id=row.id, parent_id=row.current_revision_id,
        ordinal=row.revision_counter + (1 if action == 'revise' else 0), payload=draft, payload_hash='',
        created_at=timestamp, reviewer_label=body['reviewer_label'],
        actor_kind='test_simulation' if knowledge.test_mode() else 'local_human_confirmation', confirmed=True)
    revision.payload_hash = revision_hash(revision)
    session.add(revision); session.flush()
    row.current_revision_id, row.revision_counter = revision.id, revision.ordinal
    session.add(CommandKey(key_digest=key_digest(key), guard_schema=1, state='live')); session.flush()
    result = dto(session, row)
    session.add(GoalReceipt(request_key=key, key_digest=key_digest(key), goal_id=row.id, scope=scope, action=action,
        payload=command, payload_hash=digest(command), result=deepcopy(result)))
    session.flush()
    return result


def purge_resume(session, owner):
    if available(session):
        session.execute(delete(Goal).where(Goal.owner_resume_id == owner))
        session.flush()
        session.expire_all()


def validate_snapshot(session):
    """Backup closure validates facts, tolerating legitimate old/stale sources."""
    try:
        _validate_snapshot(session)
    except (ValidationError, KeyError, TypeError, AttributeError) as error:
        # Corrupt private payloads must never be included in public backup
        # errors (Pydantic otherwise includes the rejected input value).
        raise PathError('GOAL_FACT_INVALID') from error


def _validate_snapshot(session):
    require_path(all(inspect(session.connection()).has_table(table) for table in TABLES), 'GOAL_SCHEMA_REQUIRED')
    incarnation(session)
    goals = list(session.scalars(select(Goal).order_by(Goal.id)))
    seen_revisions, seen_keys = set(), set()
    for goal in goals:
        require_path((goal.scope == 'public' and goal.owner_resume_id is None) or (
            goal.owner_resume_id is not None and goal.scope == 'resume:'+goal.owner_resume_id
            and session.get(ResumeDocument, goal.owner_resume_id) is not None), 'GOAL_OWNER_INVALID')
        revisions = list(session.scalars(select(GoalRevision).where(GoalRevision.goal_id == goal.id).order_by(GoalRevision.ordinal)))
        require_path(bool(revisions) and len(revisions) == goal.revision_counter
                     and revisions[-1].id == goal.current_revision_id, 'GOAL_REVISION_INVALID')
        prior = None
        for ordinal, row in enumerate(revisions, 1):
            require_path(row.ordinal == ordinal and row.parent_id == prior and row.payload_hash == revision_hash(row)
                and row.confirmed is True and row.actor_kind in ('test_simulation', 'local_human_confirmation')
                and bool(row.reviewer_label.strip()), 'GOAL_REVISION_INVALID')
            instant(row.created_at)
            draft_context(session, goal.scope, row.payload, require_current=False, require_usable=False)
            prior = row.id; seen_revisions.add(row.id)
        receipts = list(session.scalars(select(GoalReceipt).where(GoalReceipt.goal_id == goal.id)))
        require_path(len(receipts) == len(revisions), 'GOAL_RECEIPT_INVALID')
        linked = set()
        for receipt in receipts:
            require_path(receipt.scope == goal.scope and new_key_valid(receipt.request_key)
                and receipt.key_digest == key_digest(receipt.request_key) and receipt.key_digest not in seen_keys
                and receipt.payload_hash == digest(receipt.payload), 'GOAL_RECEIPT_INVALID')
            guard = session.get(CommandKey, receipt.key_digest)
            require_path(guard is not None and guard.state == 'live' and guard.guard_schema == 1, 'REQUEST_GUARD_INVALID')
            _other_key_conflict(session, receipt.request_key)
            command = receipt.payload
            require_path(type(command) is dict and set(command) == {'action', 'identity', 'body'}
                and command['action'] == receipt.action, 'GOAL_RECEIPT_INVALID')
            body = GoalConfirmRequest.model_validate(command['body']).model_dump()
            require_path(body['scope'] == goal.scope and body['request_key'] == receipt.request_key,
                         'GOAL_RECEIPT_INVALID')
            claims = unsigned_payload(body['preview'])
            require_path(set(claims) == PREVIEW_FIELDS and claims['purpose'] == 'goal-preview'
                and claims['signing_schema'] == 1 and claims['goal_id'] == goal.id and claims['scope'] == goal.scope
                and claims['action'] == receipt.action and claims['request_key'] == receipt.request_key,
                'GOAL_RECEIPT_INVALID')
            result = receipt.result
            require_path(type(result) is dict and result.get('id') == goal.id and result.get('scope') == goal.scope,
                         'GOAL_RECEIPT_INVALID')
            revision = session.get(GoalRevision, result.get('current_revision', {}).get('id'))
            require_path(revision is not None and revision.goal_id == goal.id and revision.id not in linked
                and result == dict(id=goal.id, scope=goal.scope, owner_resume_id=goal.owner_resume_id,
                    revision_counter=revision.ordinal, current_revision=revision_dto(revision))
                and claims['draft'] == revision.payload and claims['expected_revision_id'] == revision.parent_id
                and ((receipt.action == 'create' and revision.ordinal == 1 and command['identity'] is None)
                    or (receipt.action == 'revise' and revision.ordinal > 1 and command['identity'] == goal.id))
                and body['reviewer_label'] == revision.reviewer_label, 'GOAL_RECEIPT_INVALID')
            linked.add(revision.id); seen_keys.add(receipt.key_digest)
    require_path(seen_revisions == set(session.scalars(select(GoalRevision.id))), 'GOAL_REVISION_INVALID')
    require_path(len(seen_keys) == len(list(session.scalars(select(GoalReceipt.request_key)))), 'GOAL_RECEIPT_INVALID')
    for guard in session.scalars(select(CommandKey)):
        require_path(guard.guard_schema == 1 and guard.state in ('live', 'retired')
            and ((guard.state == 'live') == (guard.key_digest in seen_keys)), 'REQUEST_GUARD_INVALID')
    # A retired digest must not collide with any existing command fact, even
    # though it deliberately has no recoverable raw key/owner association.
    from backend.review.models import ReviewCommand, ReviewRequest, LearningEvent
    keys = set(session.scalars(select(ReviewCommand.request_key))) | set(session.scalars(select(ReviewRequest.request_key)))
    keys |= set(session.scalars(select(KnowledgeReceipt.request_key)))
    keys |= {k for k in session.scalars(select(LearningEvent.request_key)) if k is not None}
    from backend.review.restore import status
    restored = status(session)
    if restored and restored.get('confirmed_request_key'):
        keys.add(restored['confirmed_request_key'])
    for key in keys:
        require_path(session.get(CommandKey, key_digest(key)) is None, 'REQUEST_GUARD_CONFLICT')
