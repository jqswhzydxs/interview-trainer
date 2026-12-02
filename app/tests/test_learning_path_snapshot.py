"""B1 real SQLite contracts on the runner's isolated public catalog only."""
from copy import deepcopy
import json
import pytest
from pydantic import ValidationError
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session
from backend.db import writing
from backend.catalog.models import Question
from backend.knowledge import service as knowledge
from backend.knowledge.models import Release, Scope
from backend.knowledge.path_snapshot import read_snapshot, calculate
from backend.knowledge.path_schemas import GoalDraft, ComputeRequest
from backend.knowledge.path_errors import PathError
from test_knowledge import entity, accept, publish, relation, key, manual
from test_knowledge_lifecycle import resumes


@pytest.fixture(autouse=True)
def simulations(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')


def requirement_ref(item, review):
    return dict(requirement_id=item['id'], revision_id=item['revision']['id'],
        revision_hash=item['revision']['hash'], review_id=review['id'],
        source_hashes=[s['snapshot_hash'] for s in item['revision']['payload']['sources']], priority='must', weight=2)


def draft_for(release, refs, scope='public', public_base=None):
    return GoalDraft(display_role='公开合成隔离目标', graph_release_id=release['release_id'],
        public_base_release_id=public_base, requirements=refs,
        provenance=dict(source_nature='synthetic', reference='explicit-test-fixture', source_scope=scope,
            acquired_at='2026-12-01T00:00:00Z', source_sha256='a'*64, source_url=None,
            validity='unknown', valid_until=None, accepted_snapshot_for_learning=True)).model_dump()


def seeded_goal(db):
    with Session(db) as session:
        q = session.scalar(select(Question).where(Question.active))
        qid, title = q.id, q.title
    question = entity(db, title, 'question', external_id=qid, sources=[])
    concept = entity(db, '隔离事务概念')
    required = entity(db, '合成关系数据要求', 'requirement')
    for row in (question, concept):
        accept(db, row)
    reviewed = accept(db, required)
    for a, b in ((question, concept), (required, concept)):
        accept(db, relation(db, a, b, 'covers'), 'relation')
    release = publish(db)
    return draft_for(release, [requirement_ref(required, reviewed)]), concept, required, question


def all_rows(db):
    with db.connect() as connection:
        tables = sorted(inspect(connection).get_table_names())
        return {name: sorted([list(row) for row in connection.exec_driver_sql('SELECT * FROM "'+name+'"')],
                             key=lambda row: json.dumps(row, default=str)) for name in tables}


def test_exact_members_survive_latest_candidate_and_read_does_not_write(public_engine):
    draft, concept, required, question = seeded_goal(public_engine)
    with writing(public_engine) as s:
        changed = deepcopy(concept['revision']['payload']); changed['name'] = '未审核新候选，禁止替换'
        knowledge.revise_entity(s, concept['id'], dict(scope='public', expected_revision_id=concept['revision']['id'],
                                                     payload=changed, request_key=key()))
    before = all_rows(public_engine)
    snapshot = read_snapshot(public_engine, 'public', draft, at='2026-12-01T04:00:00Z')
    result = calculate(snapshot)
    assert snapshot['actual_config']['id'] == 'legacy-fixed-v1'
    assert snapshot['sequence_cutoff'] == 0
    assert result['steps'][0]['name'] == concept['revision']['payload']['name']
    assert result['steps'][0]['evidence']['state'] == 'unknown'
    assert result['progress_mode'] == 'diagnostic_only'
    assert result['steps'][0]['can_produce_new_qualified_rating'] is False
    assert snapshot['questions'][0]['reviewed_content_versions'] == [snapshot['questions'][0]['version']]
    assert all_rows(public_engine) == before
    assert calculate(snapshot) == result


def test_requirement_reference_cannot_use_latest_or_forged_review(public_engine):
    draft, *_ = seeded_goal(public_engine)
    for field, value in (('revision_hash', 'f'*64), ('review_id', 'not-published-review'),
                         ('source_hashes', ['f'*64])):
        bad = deepcopy(draft); bad['requirements'][0][field] = value
        with pytest.raises(PathError, match='REQUIREMENT_REVISION_CHANGED'):
            read_snapshot(public_engine, 'public', bad)


def test_current_source_invalidation_is_different_from_broken_facts(public_engine):
    draft, _, _, question = seeded_goal(public_engine)
    with writing(public_engine) as session:
        q = session.get(Question, question['id']); q.active = False; q.state = 'retired'
    snapshot = read_snapshot(public_engine, 'public', draft, at='2026-12-01T04:00:00Z')
    result = calculate(snapshot)
    assert result['steps'][0]['action'] == 'study_gap'
    assert result['steps'][0]['evidence']['reason_codes'] == ['COVERAGE_INCOMPLETE']
    assert snapshot['questions'][0]['usable'] is False


def test_private_fixed_public_base_contains_public_prerequisites(resumes):
    db, _ = resumes
    public_draft, a, *_ = seeded_goal(db)
    b = entity(db, '公共后续概念'); accept(db, b)
    accept(db, relation(db, a, b), 'relation')
    public_release = publish(db)
    scope = 'resume:fixture-resume-a'
    required = entity(db, '本简历合成要求', 'requirement', scope=scope)
    reviewed = accept(db, required, scope=scope)
    accept(db, relation(db, required, b, 'covers', scope=scope), 'relation', scope=scope)
    private_release = publish(db, scope)
    draft = draft_for(private_release, [requirement_ref(required, reviewed)], scope, public_release['release_id'])
    snapshot = read_snapshot(db, scope, draft, at='2026-12-01T04:00:00Z')
    result = calculate(snapshot)
    assert result['full_order'] == [a['id'], b['id']]
    assert result['steps'][1]['blocked_by'] == [a['id']]
    assert snapshot['graph']['public_base_release']['id'] == public_release['release_id']
    assert not any(n['scope'] == 'resume:fixture-resume-b' for n in snapshot['graph']['entities'])
    # A new public head never silently rebases the private target.
    publish(db)
    with pytest.raises(PathError, match='PUBLIC_BASE_STALE'):
        read_snapshot(db, scope, draft)
    with pytest.raises(ValueError, match='SCOPE_MISMATCH'):
        read_snapshot(db, 'resume:missing-owner', draft)


def test_strict_goal_and_compute_reject_unknown_fields_and_old_anchor():
    with pytest.raises(ValidationError):
        ComputeRequest(scope='public', goal_id='g', goal_revision_id='r', T0='2026-01-01T00:00:00Z')
    for value in (True, 1.5, '20', 0, 101):
        with pytest.raises(ValidationError):
            ComputeRequest(scope='public', goal_id='g', goal_revision_id='r', page_size=value)


def test_corrupt_relation_creation_receipt_rejected_without_repair(public_engine):
    draft, *_ = seeded_goal(public_engine)
    with public_engine.begin() as conn:
        triggers = [r[0] for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='knowledge_operation_receipts'")]
        for name in triggers:
            conn.exec_driver_sql('DROP TRIGGER "'+name+'"')
        conn.exec_driver_sql("UPDATE knowledge_operation_receipts SET payload_hash=? WHERE action='create_relation'", ('f'*64,))
    before = all_rows(public_engine)
    with pytest.raises(PathError, match='GRAPH_INVALID'):
        read_snapshot(public_engine, 'public', draft)
    assert all_rows(public_engine) == before
