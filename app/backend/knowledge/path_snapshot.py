"""Read port: detach exact published facts in one existing SQLite snapshot.

No candidates, ORM objects, clock or lazy reads escape this module. Private
projections explicitly include the pinned public release, never its new head.
"""
from copy import deepcopy
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.catalog.models import Question
from backend.resume.models import ResumeQuestion
from backend.review import online, registry
from backend.review.models import LearningEvent
from . import service as knowledge
from .models import Entity, EntityRevision, RelationRevision, Review, Member, Release, Scope
from .provenance import observe, validate_source
from .rules import RULE_VERSION, NORMALIZATION_VERSION, KnowledgeError, digest
from .mastery import EVIDENCE_RULE, PARAMETERS, instant, question_evidence, effective_events
from .path import PATH_RULE
from .path_errors import PathError, require_path

SNAPSHOT_SCHEMA = 'learning-path-snapshot-v1'


def _published(session, scope, release_id):
    """Validate the selected immutable membership, not the newest candidate."""
    release = session.get(Release, release_id) if release_id else None
    require_path(release is not None and release.scope == scope, 'SCOPE_MISMATCH', 404)
    require_path(release.rule_version == RULE_VERSION and release.normalization_version == NORMALIZATION_VERSION,
                 'GRAPH_INVALID')
    members = []
    for member in session.scalars(select(Member).where(Member.release_id == release_id).order_by(Member.id)):
        kind = 'entity' if member.entity_revision_id else 'relation'
        identity = member.entity_revision_id or member.relation_revision_id
        revision = session.get(EntityRevision if kind == 'entity' else RelationRevision, identity)
        review = session.get(Review, member.review_id)
        require_path(member.scope == scope and revision is not None and revision.scope == scope
                     and revision.hash == knowledge._revision_hash(revision, kind)
                     and review is not None and review.scope == scope and review.decision == 'accept'
                     and getattr(review, kind + '_revision_id') == identity and review.expected_hash == revision.hash
                     and review.hash == knowledge._review_hash(review), 'GRAPH_INVALID')
        for source in revision.payload['sources']:
            validate_source(source, scope)
        members.append((kind, identity, review.id))
    require_path(release.hash == knowledge._release_hash(release, members), 'GRAPH_INVALID')
    view = knowledge.graph(session, scope, release_id)
    # graph() deliberately excludes withdrawn relations. Keep them for complete
    # integrity/reason provenance, while the planner only uses asserted edges.
    _, retained = knowledge._members(session, release_id)
    visible = {e['id'] for e in view['relations'] + view['unavailable']}
    view['retained_withdrawn'] = [retained[k] for k in sorted(retained) if k not in visible]
    view['release'] = dict(id=release.id, hash=release.hash, parent_id=release.parent_id,
                           public_base_release_id=release.public_base_release_id,
                           rule_version=release.rule_version, normalization_version=release.normalization_version)
    return view


def published_graph(session, scope, release_id, public_base_release_id=None, *, require_current=True):
    """Owner validation precedes the release lookup; errors cannot enumerate owners."""
    knowledge._scope(session, scope)
    try:
        view = _published(session, scope, release_id)
        if require_current:
            require_path(view['active_release_id'] == release_id, 'GOAL_GRAPH_STALE', 409)
        if scope == 'public':
            require_path(public_base_release_id is None, 'SCOPE_MISMATCH', 404)
        else:
            require_path(view['public_base_release_id'] == public_base_release_id, 'PUBLIC_BASE_STALE', 409)
            current_public = session.get(Scope, 'public')
            require_path(not require_current or public_base_release_id == (
                current_public.active_release_id if current_public else None), 'PUBLIC_BASE_STALE', 409)
            if public_base_release_id:
                public = _published(session, 'public', public_base_release_id)
                for field in ('entities', 'relations', 'unavailable', 'retained_withdrawn'):
                    view[field] = [*public[field], *view[field]]
                view['public_base_release'] = public['release']
        return view
    except KnowledgeError as error:
        raise PathError('GRAPH_INVALID') from error


def validate_requirement_refs(graph, requirements, scope, *, require_usable=True):
    nodes = {node['id']: node for node in graph['entities']}
    for ref in requirements:
        node = nodes.get(ref['requirement_id'])
        require_path(node is not None and node['scope'] == scope and node['kind'] == 'requirement',
                     'REQUIREMENT_NOT_PUBLISHED', 409)
        revision, review = node['revision'], node['review']
        require_path(revision['id'] == ref['revision_id'] and revision['hash'] == ref['revision_hash']
                     and review['id'] == ref['review_id'] and review['decision'] == 'accept'
                     and sorted(ref['source_hashes']) == sorted(s['snapshot_hash'] for s in revision['payload']['sources']),
                     'REQUIREMENT_REVISION_CHANGED', 409)
        require_path(not require_usable or node['usable'], 'GOAL_SOURCE_UNAVAILABLE', 409)


def capture(session, scope, draft, *, at=None, require_current=True):
    """Caller owns an explicit read/write transaction; this function never writes."""
    graph = published_graph(session, scope, draft['graph_release_id'], draft['public_base_release_id'],
                            require_current=require_current)
    validate_requirement_refs(graph, draft['requirements'], scope)
    review = online.capture(session, at=at)
    sequence = {row.event_id: row.sequence for row in session.scalars(select(LearningEvent).order_by(LearningEvent.sequence))}
    evidence_snapshot = deepcopy(review)
    evidence_snapshot['events'] = [{**e, 'sequence': sequence[e['event_id']]} for e in review['events']]
    evidence_snapshot['sequence_cutoff'] = max(sequence.values(), default=0)
    effective = effective_events(evidence_snapshot['events'], review['at'], review['local_day'])
    observations, questions = {}, []
    for node in graph['entities']:
        for source in node['revision']['payload']['sources']:
            observations[source['snapshot_hash']] = observe(session, source)
        if node['kind'] not in ('question', 'resume_question'):
            continue
        public = node['kind'] == 'question'
        current = session.get(Question if public else ResumeQuestion, node['external_id'])
        usable = node['usable'] and current is not None and (
            public and current.active and current.state != 'retired'
            or not public and current.resume_id == scope[7:])
        bound_versions = [s['question_version'] for s in node['revision']['payload']['sources']
                          if s['kind'] == 'catalog_question']
        row = dict(entity_id=node['id'], id=node['external_id'], kind=node['kind'], scope=node['scope'],
                   title=node['revision']['payload']['name'], usable=bool(usable),
                   source_state='current' if usable else 'unavailable',
                   version=current.version_id if public and current else None,
                   reviewed_content_versions=sorted(set(bound_versions)))
        if public:
            row['usable'] = row['usable'] and row['version'] in bound_versions
            row['source_state'] = 'current' if row['usable'] else 'unavailable'
        row['evidence'] = question_evidence(row, evidence_snapshot, effective=effective)
        questions.append(row)
    for edge in [*graph['relations'], *graph['unavailable'], *graph['retained_withdrawn']]:
        for source in edge['revision']['payload']['sources']:
            observations[source['snapshot_hash']] = observe(session, source)
    configurations = registry.profiles()
    actual_config = next(v for v in configurations.values() if v['id'] == review['policy']['profile_id'])
    try:
        registry.validate_profiles(review['profiles'])
        require_path(actual_config in review['profiles'], 'LEARNING_FACTS_INVALID')
    except ValueError as error:
        raise PathError('LEARNING_FACTS_INVALID') from error
    return dict(snapshot_schema=SNAPSHOT_SCHEMA, scope=scope, learner_binding='local-single-user-v1',
                draft=deepcopy(draft), graph=deepcopy(graph), review=review, learning=evidence_snapshot,
                questions=questions, source_observations=observations, actual_config=actual_config,
                supports_rating=actual_config['id'] == configurations['fsrs']['id'],
                versions=dict(evidence_rule=EVIDENCE_RULE, evidence_parameters=deepcopy(PARAMETERS), path_rule=PATH_RULE,
                              source_rule=RULE_VERSION, normalization_version=NORMALIZATION_VERSION),
                at=review['at'], local_day=review['local_day'], sequence_cutoff=evidence_snapshot['sequence_cutoff'],
                events_hash=digest(evidence_snapshot['events']))


def read_snapshot(engine, scope, draft, *, at=None):
    with Session(engine) as session:
        session.connection().exec_driver_sql('BEGIN')
        return capture(session, scope, draft, at=at)


def calculate(snapshot, *, expand_prerequisites=True):
    """Compute scheduling overlays without persisting/reconfiguring phase one."""
    from .path import plan
    states = online.compute(snapshot['review'])
    questions = deepcopy(snapshot['questions'])
    for question in questions:
        state = states.get(question['id']) if question['kind'] == 'question' else None
        question['due_day'] = state['schedule']['due_day'] if state else None
        question['memory'] = deepcopy(state['_memory']) if state else None
        question['schedule'] = deepcopy(state['schedule']) if state else None
    result = plan(snapshot['graph'], snapshot['draft']['requirements'], questions,
                  local_day=snapshot['local_day'], policy_supports_rating=snapshot['supports_rating'],
                  expand_prerequisites=expand_prerequisites)
    result['progress_mode'] = 'rating_supported' if snapshot['supports_rating'] else 'diagnostic_only'
    result['actual_config'] = deepcopy(snapshot['actual_config'])
    return result
