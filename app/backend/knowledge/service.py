"""Append-only knowledge commands and deterministic, uncached graph projection."""
from datetime import datetime, timezone
from copy import deepcopy
import os
import unicodedata
from uuid import uuid4
from sqlalchemy import delete, inspect, select
from backend.catalog.models import Question
from backend.resume.models import ResumeDocument, ResumeQuestion
from backend.review.models import ReviewCommand, ReviewRequest
from .models import Scope, Entity, EntityRevision, Relation, RelationRevision, Review, Release, Member, Receipt
from .rules import (RULE_VERSION, NORMALIZATION_VERSION, NAMES_VERSION, KnowledgeError,
                    canonical, digest, endpoint_rules, require, term, validate_graph)
from .provenance import capture, observe, validate_source


def now():
    return datetime.now(timezone.utc).isoformat()


def uid(prefix):
    return prefix + '-' + str(uuid4())


def test_mode():
    return os.getenv('KNOWLEDGE_TEST_MODE') == '1'


def capabilities(session):
    ready = inspect(session.connection()).has_table('knowledge_scopes')
    return dict(enabled=ready and os.getenv('KNOWLEDGE_ENABLED', '1') != '0', schema_ready=ready,
                test_mode=test_mode(), normalization_version=NORMALIZATION_VERSION, rule_version=RULE_VERSION)


def _scope(session, key, create=False):
    require(isinstance(key, str) and (key == 'public' or key.startswith('resume:')), 'SCOPE_MISMATCH', 404)
    if key != 'public':
        require(session.get(ResumeDocument, key[7:]) is not None, 'SCOPE_MISMATCH', 404)
    require(capabilities(session)['schema_ready'], 'KNOWLEDGE_SCHEMA_REQUIRED', 409)
    row = session.get(Scope, key)
    if row is None and create:
        row = Scope(key=key, owner_resume_id=None if key == 'public' else key[7:], head_revision=0)
        session.add(row)
        session.flush()
    return row


def _command(session, body, action):
    from .path_security import reject_reserved
    reject_reserved(session, body.get('request_key'))
    scope = body.get('scope')
    _scope(session, scope)
    require(capabilities(session)['enabled'], 'KNOWLEDGE_DISABLED', 409)
    key = body.get('request_key')
    require(isinstance(key, str) and 1 <= len(key) <= 200, 'INVALID_REQUEST_KEY')
    from backend.review.restore import status as restore_status
    restored = restore_status(session)
    require(not restored or restored.get('confirmed_request_key') != key, 'REQUEST_CONFLICT', 409)
    payload = dict(action=action, body=deepcopy(body))
    existing = session.get(Receipt, (scope, key))
    if existing:
        require(existing.payload_hash == digest(payload) and existing.payload == payload, 'REQUEST_CONFLICT', 409)
        return existing.result, payload
    require(not session.scalar(select(Receipt.request_key).where(Receipt.request_key == key))
            and session.get(ReviewCommand, key) is None and session.get(ReviewRequest, key) is None,
            'REQUEST_CONFLICT', 409)
    _scope(session, scope, create=True)
    return None, payload


def _finish(session, body, payload, result):
    session.add(Receipt(scope=body['scope'], request_key=body['request_key'], action=payload['action'],
                        payload=payload, payload_hash=digest(payload), result=deepcopy(result)))
    session.flush()
    return result


def _latest(session, model, field, identity):
    return session.scalar(select(model).where(getattr(model, field) == identity).order_by(model.ordinal.desc()))


def _review(session, revision, kind):
    column = Review.entity_revision_id if kind == 'entity' else Review.relation_revision_id
    return session.scalar(select(Review).where(column == revision.id).order_by(Review.created_at.desc(), Review.id.desc()))


def _review_dto(row):
    return None if row is None else dict(id=row.id, decision=row.decision, reviewer_label=row.reviewer_label,
                                        actor_kind=row.actor_kind, expected_hash=row.expected_hash,
                                        reason=row.reason, created_at=row.created_at)


def _dto(session, row, revision=None, review_row=None, public_base=None):
    kind = 'entity' if isinstance(row, Entity) else 'relation'
    revision = revision or _latest(session, EntityRevision if kind == 'entity' else RelationRevision, kind + '_id', row.id)
    result = dict(id=row.id, scope=row.scope, revision=dict(id=revision.id, ordinal=revision.ordinal,
                  hash=revision.hash, payload=deepcopy(revision.payload)), review=_review_dto(review_row or _review(session, revision, kind)))
    result.update(dict(kind=row.kind, external_id=row.external_id) if kind == 'entity' else
                  dict(type=row.type, from_id=row.from_id, to_id=row.to_id))
    if kind == 'relation':
        result['bound_endpoints'] = {}
        result['public_base_release_id'] = public_base
        for side, identity in (('from', row.from_id), ('to', row.to_id)):
            bound = session.get(EntityRevision, revision.payload['endpoint_revisions'][side])
            endpoint = session.get(Entity, identity)
            require(bound is not None and endpoint is not None and bound.entity_id == identity
                    and endpoint.scope in (row.scope, 'public'), 'BROKEN_ENDPOINT_BINDING')
            value = _dto(session, endpoint, bound)
            value['release_ids'] = list(session.scalars(select(Member.release_id).join(
                Release, Release.id == Member.release_id).where(
                Member.entity_revision_id == bound.id, Release.scope == endpoint.scope).order_by(Member.release_id)))
            result['bound_endpoints'][side] = value
    return result


def _revision_hash(revision, kind):
    return digest(dict(id=revision.id, scope=revision.scope, object_id=getattr(revision, kind + '_id'),
                       parent_id=revision.parent_id, ordinal=revision.ordinal, payload=revision.payload, created_at=revision.created_at))


def _relation_identity(session, row, receipts=None):
    """Bind the immutable identity to its original command, without rehashing 0010 facts."""
    receipts = receipts if receipts is not None else session.scalars(select(Receipt).where(
        Receipt.scope == row.scope, Receipt.action == 'create_relation'))
    anchors = [r for r in receipts if r.action == 'create_relation' and type(r.result) is dict and r.result.get('id') == row.id]
    require(len(anchors) == 1, 'RELATION_IDENTITY_UNPROVEN')
    receipt = anchors[0]
    require(type(receipt.payload) is dict and type(receipt.payload.get('body')) is dict, 'RELATION_IDENTITY_MISMATCH')
    body, result = receipt.payload['body'], receipt.result
    require(receipt.payload_hash == digest(receipt.payload) and receipt.payload.get('action') == receipt.action
            and body.get('request_key') == receipt.request_key and body.get('scope') == row.scope == receipt.scope,
            'RELATION_IDENTITY_MISMATCH')
    left, right = body.get('from_id'), body.get('to_id')
    if body.get('type') == 'related_to':
        require(isinstance(left, str) and isinstance(right, str), 'RELATION_IDENTITY_MISMATCH')
        left, right = sorted((left, right))
    identity = dict(scope=row.scope, type=row.type, from_id=row.from_id, to_id=row.to_id)
    require(identity == dict(scope=body.get('scope'), type=body.get('type'), from_id=left, to_id=right)
            and all(result.get(k) == v for k, v in identity.items()), 'RELATION_IDENTITY_MISMATCH')
    recorded = result.get('revision', {})
    require(type(recorded) is dict, 'RELATION_IDENTITY_MISMATCH')
    first = session.get(RelationRevision, recorded.get('id'))
    require(first is not None and first.relation_id == row.id and first.scope == row.scope
            and first.ordinal == 1 and first.parent_id is None
            and recorded == dict(id=first.id, ordinal=first.ordinal, hash=first.hash, payload=first.payload)
            and first.hash == _revision_hash(first, 'relation'), 'RELATION_IDENTITY_MISMATCH')


def _node_payload(session, scope, kind, external_id, body):
    payload = deepcopy(body.get('payload'))
    require(type(payload) is dict and set(payload) <= {'name', 'domain', 'aliases', 'active', 'merge_to', 'sources', 'prepared_by_kind', 'names_version', 'unicode_version'}, 'INVALID_ENTITY_PAYLOAD')
    term(payload.get('name')); term(payload.get('domain'))
    aliases = payload.get('aliases', [])
    require(type(aliases) is list and len(aliases) <= 100, 'INVALID_ALIASES')
    for alias in aliases:
        term(alias)
    require(type(payload.get('active', True)) is bool, 'INVALID_ACTIVE')
    merge_to = payload.get('merge_to')
    require(merge_to is None or (kind == 'knowledge' and isinstance(merge_to, str) and merge_to), 'INVALID_MERGE')
    sources = payload.get('sources', [])
    require(type(sources) is list and len(sources) <= 100, 'INVALID_SOURCE')
    if kind in ('question', 'resume_question'):
        # Supplementary human evidence never replaces a question's authoritative
        # identity/content binding. Reused immutable snapshots remain snapshots;
        # they are not silently refreshed on edit or review.
        required = dict(kind='catalog_question', question_uid=external_id) if kind == 'question' else dict(
            kind='resume_question_current', resume_id=scope[7:], resume_question_id=external_id)
        if not any(all(source.get(k) == v for k, v in required.items()) for source in sources if type(source) is dict):
            sources = [required, *sources]
    require(bool(sources), 'SOURCE_REQUIRED')
    prepared = body.get('prepared_by_kind', 'human')
    require(prepared in ('human', 'ai', 'test'), 'INVALID_PREPARER')
    return dict(name=payload['name'], domain=payload['domain'], aliases=aliases,
                active=payload.get('active', True), merge_to=merge_to,
                sources=[capture(session, scope, s) for s in sources], prepared_by_kind=prepared,
                names_version=NAMES_VERSION, unicode_version=unicodedata.unidata_version)


def create_entity(session, body):
    previous, command = _command(session, body, 'create_entity')
    if previous is not None:
        return previous
    scope, kind, external = body['scope'], body.get('kind'), body.get('external_id')
    require(kind in ('knowledge', 'question', 'resume_question', 'project', 'requirement'), 'INVALID_ENTITY_TYPE')
    require((kind not in ('question', 'resume_question') and external is None)
            or (isinstance(external, str) and external), 'INVALID_EXTERNAL_ID')
    if kind == 'question':
        q = session.get(Question, external)
        require(scope == 'public' and q is not None and q.active, 'SCOPE_MISMATCH', 404)
    if kind == 'resume_question':
        q = session.get(ResumeQuestion, external)
        require(scope != 'public' and q is not None and q.resume_id == scope[7:], 'SCOPE_MISMATCH', 404)
    require(external is None or not session.scalar(select(Entity.id).where(Entity.scope == scope, Entity.kind == kind, Entity.external_id == external)), 'ENTITY_ALREADY_REGISTERED', 409)
    identity = external if kind == 'question' else uid({'knowledge': 'kp', 'project': 'pj', 'requirement': 'jr', 'resume_question': 'rq'}[kind])
    row = Entity(id=identity, scope=scope, kind=kind, external_id=external)
    session.add(row); session.flush()
    revision = EntityRevision(id=uid('er'), scope=scope, entity_id=identity, parent_id=None, ordinal=1,
                              payload=_node_payload(session, scope, kind, external, body), created_at=now(), hash='')
    revision.hash = _revision_hash(revision, 'entity')
    session.add(revision); session.flush()
    return _finish(session, body, command, _dto(session, row, revision))


def revise_entity(session, identity, body):
    previous, command = _command(session, body, 'revise_entity:' + identity)
    if previous is not None:
        return previous
    row = session.get(Entity, identity)
    require(row is not None and row.scope == body['scope'], 'SCOPE_MISMATCH', 404)
    old = _latest(session, EntityRevision, 'entity_id', identity)
    require(old.id == body.get('expected_revision_id'), 'STALE_REVISION', 409)
    revision = EntityRevision(id=uid('er'), scope=row.scope, entity_id=identity, parent_id=old.id, ordinal=old.ordinal+1,
                              payload=_node_payload(session, row.scope, row.kind, row.external_id, body), created_at=now(), hash='')
    revision.hash = _revision_hash(revision, 'entity')
    session.add(revision); session.flush()
    return _finish(session, body, command, _dto(session, row, revision))


def _public_nodes(session, release_id=None):
    scope = session.get(Scope, 'public')
    release_id = release_id or (scope.active_release_id if scope else None)
    return _members(session, release_id)[0] if release_id else {}


def _endpoint(session, identity, scope):
    row = session.get(Entity, identity)
    require(row is not None and row.scope in (scope, 'public'), 'SCOPE_MISMATCH', 404)
    if row.scope == 'public' and scope != 'public':
        result = _public_nodes(session).get(identity)
        require(result is not None and result['kind'] == 'knowledge', 'MISSING_PUBLIC_ENDPOINT')
        return result
    return _dto(session, row)


def _edge_payload(session, row, body):
    a, b = _endpoint(session, row.from_id, row.scope), _endpoint(session, row.to_id, row.scope)
    endpoint_rules(row.scope, row.type, a, b)
    action = body.get('action', 'assert')
    require(action in ('assert', 'withdraw'), 'INVALID_RELATION_ACTION')
    if action == 'assert':
        require(a['revision']['payload']['active'] and b['revision']['payload']['active'], 'KNOWLEDGE_INACTIVE')
        nodes = _public_nodes(session) if row.scope != 'public' else {}
        nodes.update({e.id: _dto(session, e) for e in session.scalars(select(Entity).where(Entity.scope == row.scope))})
        for endpoint in (a, b):
            require(nodes[canonical(endpoint['id'], nodes)]['revision']['payload']['active'], 'KNOWLEDGE_INACTIVE')
    sources = body.get('sources', [])
    require(type(sources) is list and len(sources) <= 100, 'INVALID_SOURCE')
    if not sources:
        sources = list({s['snapshot_hash']: s for s in [*a['revision']['payload']['sources'], *b['revision']['payload']['sources']]}.values())
    require(bool(sources), 'SOURCE_REQUIRED')
    reason = body.get('reason')
    require(isinstance(reason, str) and reason.strip(), 'REASON_REQUIRED')
    prepared = body.get('prepared_by_kind', 'human')
    require(prepared in ('human', 'ai', 'test'), 'INVALID_PREPARER')
    return dict(action=action, sources=[capture(session, row.scope, s) for s in sources], reason=reason,
                endpoint_revisions={'from': a['revision']['id'], 'to': b['revision']['id']}, prepared_by_kind=prepared)


def create_relation(session, body):
    previous, command = _command(session, body, 'create_relation')
    if previous is not None:
        return previous
    scope, kind, left, right = body['scope'], body.get('type'), body.get('from_id'), body.get('to_id')
    a, b = _endpoint(session, left, scope), _endpoint(session, right, scope)
    endpoint_rules(scope, kind, a, b)
    if kind == 'related_to':
        left, right = sorted((left, right))
    for other in session.scalars(select(Relation).where(Relation.scope == scope, Relation.type == kind, Relation.from_id == left, Relation.to_id == right)):
        # An existing identity is revised to assert/withdraw; never create a
        # second identity for the same directional fact.
        require(False, 'DUPLICATE_RELATION', 409)
    row = Relation(id=uid('kr'), scope=scope, type=kind, from_id=left, to_id=right)
    session.add(row); session.flush()
    revision = RelationRevision(id=uid('rr'), scope=scope, relation_id=row.id, parent_id=None, ordinal=1,
                                payload=_edge_payload(session, row, body), created_at=now(), hash='')
    revision.hash = _revision_hash(revision, 'relation')
    session.add(revision); session.flush()
    return _finish(session, body, command, _dto(session, row, revision))


def revise_relation(session, identity, body):
    previous, command = _command(session, body, 'revise_relation:' + identity)
    if previous is not None:
        return previous
    row = session.get(Relation, identity)
    require(row is not None and row.scope == body['scope'], 'SCOPE_MISMATCH', 404)
    _relation_identity(session, row)
    old = _latest(session, RelationRevision, 'relation_id', identity)
    require(old.id == body.get('expected_revision_id'), 'STALE_REVISION', 409)
    revision = RelationRevision(id=uid('rr'), scope=row.scope, relation_id=identity, parent_id=old.id, ordinal=old.ordinal+1,
                                payload=_edge_payload(session, row, body), created_at=now(), hash='')
    revision.hash = _revision_hash(revision, 'relation')
    session.add(revision); session.flush()
    return _finish(session, body, command, _dto(session, row, revision))


def _review_hash(row):
    return digest({key: getattr(row, key) for key in ('id', 'scope', 'entity_revision_id', 'relation_revision_id', 'decision',
                   'reviewer_label', 'actor_kind', 'reason', 'expected_hash', 'created_at')})


def review(session, body):
    previous, command = _command(session, body, 'review')
    if previous is not None:
        return previous
    kind = body.get('target_kind')
    require(kind in ('entity', 'relation') and body.get('confirmed') is True, 'EXPLICIT_CONFIRMATION_REQUIRED')
    model = EntityRevision if kind == 'entity' else RelationRevision
    revision = session.get(model, body.get('revision_id'))
    require(revision is not None and revision.scope == body['scope'], 'SCOPE_MISMATCH', 404)
    require(revision.hash == body.get('expected_hash'), 'STALE_REVISION', 409)
    if kind == 'relation':
        _relation_identity(session, session.get(Relation, revision.relation_id))
    require(_latest(session, model, kind + '_id', getattr(revision, kind + '_id')).id == revision.id, 'STALE_REVISION', 409)
    decision = body.get('decision')
    require(decision in ('accept', 'reject', 'request_changes'), 'INVALID_DECISION')
    for field in ('reviewer_label', 'reason'):
        require(isinstance(body.get(field), str) and body[field].strip(), 'REVIEW_DECLARATION_REQUIRED')
    if decision == 'accept':
        for source in revision.payload['sources']:
            require(observe(session, source)['state'] == 'current', 'SOURCE_STALE', 409)
    row = Review(id=uid('rv'), scope=body['scope'], entity_revision_id=revision.id if kind == 'entity' else None,
                 relation_revision_id=revision.id if kind == 'relation' else None, decision=decision,
                 reviewer_label=body['reviewer_label'], actor_kind='test_simulation' if test_mode() else 'local_human_confirmation',
                 reason=body['reason'], expected_hash=revision.hash, created_at=now(), hash='')
    row.hash = _review_hash(row)
    session.add(row); session.flush()
    return _finish(session, body, command, _review_dto(row))


def _members(session, release_id):
    nodes, edges = {}, {}
    if release_id is None:
        return nodes, edges
    release = session.get(Release, release_id)
    require(release is not None, 'BROKEN_RELEASE_CLOSURE')
    for member in session.scalars(select(Member).where(Member.release_id == release_id).order_by(Member.id)):
        revision = session.get(EntityRevision if member.entity_revision_id else RelationRevision, member.entity_revision_id or member.relation_revision_id)
        require(revision is not None, 'BROKEN_RELEASE_CLOSURE')
        entity = session.get(Entity if member.entity_revision_id else Relation, revision.entity_id if member.entity_revision_id else revision.relation_id)
        require(entity is not None, 'BROKEN_RELEASE_CLOSURE')
        value = _dto(session, entity, revision, session.get(Review, member.review_id), release.public_base_release_id)
        target = nodes if member.entity_revision_id else edges
        require(entity.id not in target, 'DUPLICATE_RELEASE_MEMBER')
        target[entity.id] = value
    return nodes, edges


def _semantic(payload):
    return {k: v for k, v in payload.items() if k not in ('active', 'prepared_by_kind')}


def _node_view(session, node, nodes, observations=None):
    target = canonical(node['id'], nodes)
    reasons = set()
    if not nodes[target]['revision']['payload']['active']:
        reasons.add('KNOWLEDGE_INACTIVE')
    for source in [*node['revision']['payload']['sources'], *nodes[target]['revision']['payload']['sources']]:
        state = (observations[source['snapshot_hash']] if observations is not None else observe(session, source))['state']
        if state != 'current':
            reasons.add(state)
    return {**node, 'usable': not reasons, 'reasons': sorted(reasons), 'canonical_id': target}


def _project(session, scope, nodes, edges, public_base, enforce_new=False, prior_nodes=None, prior_edges=None):
    all_nodes = {**(_public_nodes(session, public_base) if scope != 'public' and public_base else {}), **nodes}
    validate_graph(all_nodes, list(edges.values()))
    observations = {}
    for node in all_nodes.values():
        for source in node['revision']['payload']['sources']:
            observations[source['snapshot_hash']] = observe(session, source)
    for edge in edges.values():
        for source in edge['revision']['payload']['sources']:
            observations[source['snapshot_hash']] = observe(session, source)
    if enforce_new:
        for node in nodes.values():
            old = (prior_nodes or {}).get(node['id'])
            if old is None or old['revision']['id'] != node['revision']['id']:
                require(all(observations[s['snapshot_hash']]['state'] == 'current' for s in node['revision']['payload']['sources']), 'SOURCE_STALE', 409)
                if node['revision']['payload']['merge_to'] and (old is None or old['revision']['payload']['merge_to'] != node['revision']['payload']['merge_to']):
                    require(node['revision']['payload']['active'] and all_nodes[canonical(node['id'], all_nodes)]['revision']['payload']['active'], 'KNOWLEDGE_INACTIVE')
    usable, unavailable = [], []
    current_public = session.get(Scope, 'public')
    base_stale = scope != 'public' and public_base != (current_public.active_release_id if current_public else None)
    for edge in sorted(edges.values(), key=lambda e: e['id']):
        _relation_identity(session, session.get(Relation, edge['id']))
        if edge['revision']['payload']['action'] == 'withdraw':
            continue
        reasons = set()
        left, right = canonical(edge['from_id'], all_nodes), canonical(edge['to_id'], all_nodes)
        for name, endpoint in (('from', edge['from_id']), ('to', edge['to_id'])):
            bound = session.get(EntityRevision, edge['revision']['payload']['endpoint_revisions'][name])
            require(bound is not None and bound.entity_id == endpoint, 'BROKEN_ENDPOINT_BINDING')
            if _semantic(bound.payload) != _semantic(all_nodes[endpoint]['revision']['payload']):
                reasons.add('ENDPOINT_REVIEW_STALE')
        if not all_nodes[left]['revision']['payload']['active'] or not all_nodes[right]['revision']['payload']['active']:
            reasons.add('KNOWLEDGE_INACTIVE')
        for source in [*edge['revision']['payload']['sources'], *all_nodes[left]['revision']['payload']['sources'], *all_nodes[right]['revision']['payload']['sources']]:
            state = observations[source['snapshot_hash']]['state']
            if state != 'current':
                reasons.add(state)
        if base_stale:
            reasons.add('PUBLIC_BASE_STALE')
        old = (prior_edges or {}).get(edge['id'])
        if enforce_new:
            require('ENDPOINT_REVIEW_STALE' not in reasons, 'ENDPOINT_REVIEW_STALE', 409)
            if old is None or old['revision']['id'] != edge['revision']['id']:
                require(not reasons, next(iter(sorted(reasons)), 'INVALID_NEW_RELATION'), 409)
        view = {**edge, 'usable': not reasons, 'reasons': sorted(reasons), 'canonical_from': left, 'canonical_to': right}
        (unavailable if reasons else usable).append(view)
    return dict(entities=[_node_view(session, n, all_nodes, observations) for n in sorted(nodes.values(), key=lambda e: e['id'])],
                relations=usable, unavailable=unavailable), observations


def graph(session, scope='public', release_id=None):
    row = _scope(session, scope)
    active = row.active_release_id if row else None
    selected = release_id or active
    release = session.get(Release, selected) if selected else None
    require(selected is None or (release is not None and release.scope == scope), 'SCOPE_MISMATCH', 404)
    nodes, edges = _members(session, selected)
    base = release.public_base_release_id if release else None
    result, _ = _project(session, scope, nodes, edges, base)
    return dict(scope=scope, active_release_id=active, head_revision=row.head_revision if row else 0,
                public_base_release_id=base, historical=release_id is not None, **result)


def candidates(session, scope='public'):
    row = _scope(session, scope)
    public = _public_nodes(session) if scope != 'public' else {}
    public_entities = [_node_view(session, e, public) for e in public.values() if e['kind'] == 'knowledge']
    return dict(scope=scope, head_revision=row.head_revision if row else 0,
                active_release_id=row.active_release_id if row else None,
                entities=[_dto(session, e) for e in session.scalars(select(Entity).where(Entity.scope == scope).order_by(Entity.id))],
                relations=[_dto(session, r) for r in session.scalars(select(Relation).where(Relation.scope == scope).order_by(Relation.id))],
                public_entities=[e for e in public_entities if e['usable']])


def releases(session, scope='public'):
    row = _scope(session, scope)
    return dict(items=[dict(id=r.id, scope=r.scope, parent_id=r.parent_id, public_base_release_id=r.public_base_release_id,
                           hash=r.hash, created_at=r.created_at) for r in session.scalars(select(Release).where(Release.scope == scope).order_by(Release.created_at, Release.id))],
                active_release_id=row.active_release_id if row else None, head_revision=row.head_revision if row else 0)


def source_options(session, scope='public'):
    _scope(session, scope)
    if scope == 'public':
        return dict(questions=[dict(id=q.id, title=q.title, kind='question') for q in session.scalars(select(Question).where(Question.active == True).order_by(Question.id))])
    return dict(questions=[dict(id=q.id, title=q.title, kind='resume_question') for q in session.scalars(select(ResumeQuestion).where(ResumeQuestion.resume_id == scope[7:]).order_by(ResumeQuestion.id))])


def _selection(session, scope, kind, base, explicit):
    model, revision_model = (Entity, EntityRevision) if kind == 'entity' else (Relation, RelationRevision)
    selected = dict(base)
    if explicit is not None:
        require(type(explicit) is list and len(explicit) == len(set(explicit)), 'INVALID_SELECTION')
        selected = {}
        for identity in explicit:
            revision = session.get(revision_model, identity)
            require(revision is not None and revision.scope == scope, 'SCOPE_MISMATCH', 404)
            row = session.get(model, getattr(revision, kind + '_id'))
            record = _review(session, revision, kind)
            require(record is not None and record.decision == 'accept', 'REVIEW_REQUIRED')
            require(row.id not in selected, 'DUPLICATE_RELEASE_MEMBER')
            selected[row.id] = _dto(session, row, revision, record)
        return selected
    for row in session.scalars(select(model).where(model.scope == scope).order_by(model.id)):
        for revision in session.scalars(select(revision_model).where(getattr(revision_model, kind + '_id') == row.id).order_by(revision_model.ordinal.desc())):
            record = _review(session, revision, kind)
            if record is not None and record.decision == 'accept':
                selected[row.id] = _dto(session, row, revision, record)
                break
    return selected


def _changes(prior_nodes, prior_edges, nodes, edges, rollback):
    entries = []
    for kind, before, after in (('entity', prior_nodes, nodes), ('relation', prior_edges, edges)):
        for identity in sorted(set(before) | set(after)):
            old, new = before.get(identity), after.get(identity)
            if old and new and old['revision']['id'] == new['revision']['id']:
                continue
            action = 'add' if old is None else 'remove' if new is None else 'revise'
            if new is not None and old is not None:
                payload, previous = new['revision']['payload'], old['revision']['payload']
                if kind == 'relation' and payload['action'] == 'withdraw':
                    action = 'withdraw'
                elif kind == 'entity' and payload.get('merge_to') != previous.get('merge_to') and payload.get('merge_to'):
                    action = 'merge'
                elif kind == 'entity' and previous['active'] and not payload['active']:
                    action = 'stop'
            entries.append(dict(kind=kind, id=identity, action=action,
                operation='rollback' if rollback else 'publish',
                old_revision_id=old['revision']['id'] if old else None,
                new_revision_id=new['revision']['id'] if new else None, before=old, after=new))
    return dict(entities=len(nodes), relations=len(edges), new_entities=len(set(nodes)-set(prior_nodes)),
                new_relations=len(set(edges)-set(prior_edges)), entries=entries)


def _affected_relations(before_nodes, after_nodes, before_edges, after_edges, changes, base_changed):
    changed = {c['id'] for c in changes['entries']}

    def touches(identity, nodes):
        seen = set()
        while identity in nodes and identity not in seen:
            if identity in changed:
                return True
            seen.add(identity)
            identity = nodes[identity]['revision']['payload']['merge_to']
        return False

    return [edge for edge in sorted({**before_edges, **after_edges}.values(), key=lambda x: x['id'])
            if edge['id'] in changed or any(touches(endpoint, context)
                for endpoint in (edge['from_id'], edge['to_id']) for context in (before_nodes, after_nodes))
            or base_changed and edge['scope'] != 'public' and any(
                e['scope'] == 'public' for e in edge['bound_endpoints'].values())]


def preview(session, body):
    scope = body.get('scope')
    row = _scope(session, scope)
    active, head = (row.active_release_id, row.head_revision) if row else (None, 0)
    prior_nodes, prior_edges = _members(session, active)
    rollback = body.get('rollback_release_id')
    if rollback:
        release = session.get(Release, rollback)
        require(release is not None and release.scope == scope, 'SCOPE_MISMATCH', 404)
        nodes, edges = _members(session, rollback)
        base = release.public_base_release_id
    else:
        nodes = _selection(session, scope, 'entity', prior_nodes, body.get('entity_revision_ids'))
        edges = _selection(session, scope, 'relation', prior_edges, body.get('relation_revision_ids'))
        public = session.get(Scope, 'public')
        base = public.active_release_id if public and scope != 'public' else None
    edges = {identity: {**edge, 'public_base_release_id': base} for identity, edge in edges.items()}
    projected, observations = _project(session, scope, nodes, edges, base, enforce_new=not bool(rollback), prior_nodes=prior_nodes, prior_edges=prior_edges)
    for item in [*nodes.values(), *edges.values()]:
        require(item['review'] is not None and item['review']['decision'] == 'accept'
                and (test_mode() or item['review']['actor_kind'] == 'local_human_confirmation'), 'REVIEW_REQUIRED')
    changes = _changes(prior_nodes, prior_edges, nodes, edges, bool(rollback))
    prior_release = session.get(Release, active) if active else None
    prior_base = prior_release.public_base_release_id if prior_release else None
    before_all = {**(_public_nodes(session, prior_base) if scope != 'public' and prior_base else {}), **prior_nodes}
    after_all = {**(_public_nodes(session, base) if scope != 'public' and base else {}), **nodes}
    result = dict(scope=scope, mode='rollback' if rollback else 'publish', head_revision=head, active_release_id=active,
                  public_base_release_id=base, entity_revision_ids=sorted(n['revision']['id'] for n in nodes.values()),
                  relation_revision_ids=sorted(e['revision']['id'] for e in edges.values()), rollback_release_id=rollback,
                  input_hash=digest(dict(observations=observations, nodes=nodes, edges=edges, rules=RULE_VERSION, normalization=NORMALIZATION_VERSION)),
                  changes=changes,
                  impacts=dict(unavailable=projected['unavailable'], usable_count=len(projected['relations']),
                      affected_relations=_affected_relations(before_all, after_all, prior_edges, edges,
                                                            changes, prior_base != base)), graph=projected)
    result['preview_digest'] = digest(result)
    return result


def _release_hash(row, members):
    return digest(dict(id=row.id, scope=row.scope, parent_id=row.parent_id, public_base_release_id=row.public_base_release_id,
                       rule_version=row.rule_version, normalization_version=row.normalization_version, created_at=row.created_at,
                       members=sorted(members)))


def confirm(session, body):
    previous, command = _command(session, body, 'confirm')
    if previous is not None:
        return previous
    require(body.get('confirmed') is True and isinstance(body.get('reviewer_label'), str) and body['reviewer_label'].strip(), 'EXPLICIT_CONFIRMATION_REQUIRED')
    old = body.get('preview')
    require(type(old) is dict and old.get('scope') == body['scope'], 'STALE_PREVIEW', 409)
    require(old.get('preview_digest') == digest({k: v for k, v in old.items() if k != 'preview_digest'}), 'STALE_PREVIEW', 409)
    current = preview(session, dict(scope=body['scope'], entity_revision_ids=old.get('entity_revision_ids'),
                                   relation_revision_ids=old.get('relation_revision_ids'), rollback_release_id=old.get('rollback_release_id')))
    require(current == old, 'STALE_PREVIEW', 409)
    scope = _scope(session, body['scope'], create=True)
    if old['mode'] == 'rollback':
        release_id = old['rollback_release_id']
    else:
        release_id = uid('kl')
        release = Release(id=release_id, scope=scope.key, parent_id=scope.active_release_id,
                          public_base_release_id=old['public_base_release_id'], rule_version=RULE_VERSION,
                          normalization_version=NORMALIZATION_VERSION, created_at=now(), hash='')
        members = []
        for kind, identities in (('entity', old['entity_revision_ids']), ('relation', old['relation_revision_ids'])):
            for identity in identities:
                revision = session.get(EntityRevision if kind == 'entity' else RelationRevision, identity)
                record = _review(session, revision, kind)
                members.append((kind, identity, record.id))
        release.hash = _release_hash(release, members)
        session.add(release); session.flush()
        for kind, identity, record_id in members:
            session.add(Member(id=uid('km'), scope=scope.key, release_id=release_id,
                               entity_revision_id=identity if kind == 'entity' else None,
                               relation_revision_id=identity if kind == 'relation' else None, review_id=record_id))
        session.flush()
    scope.active_release_id, scope.head_revision = release_id, scope.head_revision+1
    session.flush()
    return _finish(session, body, command, dict(ok=True, release_id=release_id, head_revision=scope.head_revision,
                                               mode=old['mode'], graph=graph(session, scope.key)))


def purge_resume_scope(session, resume_id):
    if capabilities(session)['schema_ready']:
        session.execute(delete(Scope).where(Scope.key == 'resume:' + resume_id))


def validate_snapshot(session):
    """All facts and historical releases, independent of current eligibility."""
    require(capabilities(session)['schema_ready'], 'KNOWLEDGE_SCHEMA_REQUIRED')
    require(session.get(Scope, 'public') is not None, 'MISSING_PUBLIC_SCOPE')
    for entity in session.scalars(select(Entity)):
        require(_latest(session, EntityRevision, 'entity_id', entity.id) is not None, 'BROKEN_ENTITY_CLOSURE')
        if entity.kind == 'question':
            require(entity.scope == 'public' and entity.id == entity.external_id, 'INVALID_QUESTION_IDENTITY')
        elif entity.kind == 'resume_question':
            require(entity.scope.startswith('resume:') and isinstance(entity.external_id, str)
                    and bool(entity.external_id), 'INVALID_QUESTION_IDENTITY')
        else:
            require(entity.kind in ('knowledge', 'project', 'requirement') and entity.external_id is None, 'INVALID_ENTITY_TYPE')
    identity_receipts = list(session.scalars(select(Receipt).where(Receipt.action == 'create_relation')))
    for relation in session.scalars(select(Relation)):
        _relation_identity(session, relation, identity_receipts)
        require(_latest(session, RelationRevision, 'relation_id', relation.id) is not None, 'BROKEN_RELATION_CLOSURE')
        a, b = session.get(Entity, relation.from_id), session.get(Entity, relation.to_id)
        require(a is not None and b is not None, 'MISSING_ENDPOINT')
        endpoint_rules(relation.scope, relation.type, _dto(session, a), _dto(session, b))
        require(relation.type != 'related_to' or relation.from_id < relation.to_id, 'INVALID_UNDIRECTED_IDENTITY')
    for scope in session.scalars(select(Scope)):
        require((scope.key == 'public' and scope.owner_resume_id is None)
                or (scope.owner_resume_id is not None and scope.key == 'resume:' + scope.owner_resume_id
                    and session.get(ResumeDocument, scope.owner_resume_id) is not None), 'INVALID_SCOPE')
        if scope.active_release_id:
            release = session.get(Release, scope.active_release_id)
            require(release is not None and release.scope == scope.key, 'BROKEN_RELEASE_CLOSURE')
    for model, parent_model, kind in ((EntityRevision, Entity, 'entity'), (RelationRevision, Relation, 'relation')):
        for revision in session.scalars(select(model)):
            parent = session.get(parent_model, getattr(revision, kind + '_id'))
            require(parent is not None and parent.scope == revision.scope and revision.hash == _revision_hash(revision, kind), 'FACT_HASH_MISMATCH')
            prior = session.get(model, revision.parent_id) if revision.parent_id else None
            require((prior is None and revision.parent_id is None and revision.ordinal == 1)
                    or (prior is not None and prior.scope == revision.scope and getattr(prior, kind + '_id') == getattr(revision, kind + '_id') and prior.ordinal+1 == revision.ordinal), 'BROKEN_REVISION_CHAIN')
            require(type(revision.payload.get('sources')) is list and bool(revision.payload['sources']), 'SOURCE_REQUIRED')
            for source in revision.payload['sources']:
                validate_source(source, revision.scope)
            if kind == 'entity':
                payload = revision.payload
                if parent.kind in ('question', 'resume_question'):
                    required = dict(kind='catalog_question', question_uid=parent.external_id) if parent.kind == 'question' else dict(
                        kind='resume_question_current', resume_id=parent.scope[7:], resume_question_id=parent.external_id)
                    require(any(all(source.get(k) == v for k, v in required.items()) for source in payload['sources']), 'MISSING_QUESTION_SOURCE_BINDING')
                term(payload.get('name')); term(payload.get('domain'))
                require(payload.get('names_version') == NAMES_VERSION and isinstance(payload.get('unicode_version'), str), 'UNKNOWN_NAMES_VERSION')
                require(type(payload.get('active')) is bool and type(payload.get('aliases')) is list, 'INVALID_ENTITY_PAYLOAD')
                for name in payload['aliases']: term(name)
            else:
                require(revision.payload.get('action') in ('assert', 'withdraw'), 'INVALID_RELATION_ACTION')
                for key, identity in (('from', parent.from_id), ('to', parent.to_id)):
                    endpoint = session.get(EntityRevision, revision.payload.get('endpoint_revisions', {}).get(key))
                    require(endpoint is not None and endpoint.entity_id == identity and endpoint.scope in (revision.scope, 'public'), 'BROKEN_ENDPOINT_BINDING')
    for record in session.scalars(select(Review)):
        revision = session.get(EntityRevision if record.entity_revision_id else RelationRevision, record.entity_revision_id or record.relation_revision_id)
        require(revision is not None and record.scope == revision.scope and record.expected_hash == revision.hash
                and record.hash == _review_hash(record) and record.decision in ('accept', 'reject', 'request_changes')
                and record.actor_kind in ('local_human_confirmation', 'test_simulation')
                and bool(record.reviewer_label.strip()) and bool(record.reason.strip()), 'INVALID_REVIEW')
    for release in session.scalars(select(Release)):
        require(release.rule_version == RULE_VERSION and release.normalization_version == NORMALIZATION_VERSION, 'UNKNOWN_KNOWLEDGE_VERSION')
        parent = session.get(Release, release.parent_id) if release.parent_id else None
        require(parent is None and release.parent_id is None or parent is not None and parent.scope == release.scope, 'BROKEN_RELEASE_CLOSURE')
        public = session.get(Release, release.public_base_release_id) if release.public_base_release_id else None
        require(release.public_base_release_id is None or (release.scope != 'public' and public is not None and public.scope == 'public'), 'INVALID_PUBLIC_BASE')
        members = []
        for member in session.scalars(select(Member).where(Member.release_id == release.id)):
            kind = 'entity' if member.entity_revision_id else 'relation'
            identity = member.entity_revision_id or member.relation_revision_id
            revision = session.get(EntityRevision if kind == 'entity' else RelationRevision, identity)
            record = session.get(Review, member.review_id)
            require(member.scope == release.scope and revision is not None and revision.scope == release.scope and record is not None
                    and record.decision == 'accept' and getattr(record, kind + '_revision_id') == identity, 'BROKEN_REVIEW_CLOSURE')
            members.append((kind, identity, record.id))
        require(release.hash == _release_hash(release, members), 'RELEASE_HASH_MISMATCH')
        nodes, edges = _members(session, release.id)
        all_nodes = {**(_public_nodes(session, release.public_base_release_id) if release.scope != 'public' and release.public_base_release_id else {}), **nodes}
        validate_graph(all_nodes, list(edges.values()))
        for edge in edges.values():
            if edge['revision']['payload']['action'] == 'withdraw':
                continue
            for side, endpoint_id in (('from', edge['from_id']), ('to', edge['to_id'])):
                bound = session.get(EntityRevision, edge['revision']['payload']['endpoint_revisions'][side])
                require(bound is not None and bound.entity_id == endpoint_id
                        and _semantic(bound.payload) == _semantic(all_nodes[endpoint_id]['revision']['payload']),
                        'ENDPOINT_REVIEW_STALE')
    for receipt in session.scalars(select(Receipt)):
        require(receipt.payload_hash == digest(receipt.payload) and receipt.payload.get('action') == receipt.action
                and receipt.payload.get('body', {}).get('scope') == receipt.scope
                and receipt.payload.get('body', {}).get('request_key') == receipt.request_key
                and type(receipt.result) is dict, 'INVALID_KNOWLEDGE_RECEIPT')
