"""D-015 lifecycle contracts on fictional data; review records are simulations.

Frozen design samples are inputs, never automatically promoted human labels.
Every fixture uses public_engine's explicit temporary SQLite connection.
"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.orm import Session

from backend.db import writing
from backend.knowledge import service as k
from backend.knowledge.models import Entity, EntityRevision, Member, Receipt, Relation, RelationRevision, Release, Review, Scope
from backend.knowledge.provenance import capture, private_content, validate_source
from backend.knowledge.rules import KnowledgeError, digest
from backend.resume.models import ResumeDocument, ResumeQuestion
from backend.resume.schemas import QuestionEdit
from backend.resume.service import ResumeService

ROOT = Path(__file__).resolve().parents[1]
NORM = 'resume-question-content-v1'
TITLE = '什么是幂等性？'
ANSWER = '同一请求重复执行多次，业务结果与执行一次相同。'


def key():
    return str(uuid4())


def manual(text_value='明确标注的公开合成测试依据'):
    return dict(kind='manual', reference='2a-lifecycle-test-v1', text=text_value)


@pytest.fixture(autouse=True)
def simulation_only(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')


@pytest.fixture
def resumes(public_engine):
    """No real resume, LLM request or formal database is used."""
    with writing(public_engine) as s:
        for owner in ('fixture-resume-a', 'fixture-resume-b'):
            s.add(ResumeDocument(id=owner, display_name='公开合成简历', filename='fixture.md',
                content='公开合成输入', sha256='a'*64, status='completed', progress=100,
                created_at='2026-11-30T00:00:00+00:00', updated_at='2026-11-30T00:00:00+00:00',
                analysis_version=1, prompt_version='fixture-v1', provider='none', model='none'))
        s.flush()
        for owner, identity in (('fixture-resume-a', 'fixture-private-question-a'),
                                ('fixture-resume-a', 'fixture-private-question-copy'),
                                ('fixture-resume-b', 'fixture-private-question-b')):
            s.add(question_row(owner, identity))
    service = ResumeService(public_engine, None)
    yield public_engine, service
    service.close()


def question_row(owner, identity, title=TITLE, answer=ANSWER):
    return ResumeQuestion(id=identity, resume_id=owner, directory_id=None, source_question_id=None,
        origin='uploaded', source_title_snapshot=title, source_answer_snapshot=answer,
        source_metadata_snapshot={}, title=title, answer=answer, match_reason='synthetic',
        resume_evidence={}, confidence=1.0, match_method='test_fixture', position=1,
        user_modified=False, user_organized=False, created_at='2026-11-30T00:00:00+00:00',
        updated_at='2026-11-30T00:00:00+00:00')


def entity(db, name, scope='public', kind='knowledge', external_id=None, sources=None, domain='fixture-domain', aliases=None, prepared='test'):
    with writing(db) as s:
        return k.create_entity(s, dict(scope=scope, kind=kind, external_id=external_id,
            payload=dict(name=name, domain=domain, aliases=aliases or [], sources=[manual()] if sources is None else sources),
            prepared_by_kind=prepared, request_key=key()))


def review(db, item, kind='entity', decision='accept'):
    with writing(db) as s:
        return k.review(s, dict(scope=item['scope'], target_kind=kind, revision_id=item['revision']['id'],
            expected_hash=item['revision']['hash'], decision=decision, reviewer_label='公开工程模拟审核员',
            reason='明确模拟，不是用户语义标签', confirmed=True, request_key=key()))


def edge(db, a, b, kind='covers', scope=None):
    with writing(db) as s:
        return k.create_relation(s, dict(scope=scope or a['scope'], type=kind, from_id=a['id'], to_id=b['id'],
            sources=[], reason='合成测试关系依据', prepared_by_kind='test', request_key=key()))


def preview(db, scope='public', **extra):
    with Session(db) as s:
        return k.preview(s, dict(scope=scope, **extra))


def confirm(db, proposal, request_key=None):
    with writing(db) as s:
        return k.confirm(s, dict(scope=proposal['scope'], preview=proposal, confirmed=True,
            reviewer_label='公开模拟发布员', request_key=request_key or key()))


def publish(db, scope='public'):
    return confirm(db, preview(db, scope))


def graph(db, scope='public', release_id=None):
    with Session(db) as s:
        return k.graph(s, scope, release_id)


def revise(db, item, **changes):
    payload = deepcopy(item['revision']['payload'])
    payload.update(changes)
    with writing(db) as s:
        return k.revise_entity(s, item['id'], dict(scope=item['scope'], payload=payload,
            expected_revision_id=item['revision']['id'], request_key=key()))


def rebind(db, item, action='assert'):
    with writing(db) as s:
        return k.revise_relation(s, item['id'], dict(scope=item['scope'], action=action,
            sources=[], reason='明确重新绑定端点并待模拟审核', expected_revision_id=item['revision']['id'], request_key=key()))


def private_fixture(db, scope='resume:fixture-resume-a', identity='fixture-private-question-a'):
    q = entity(db, '合成私有题', scope, 'resume_question', identity, [])
    concept = entity(db, '私有幂等性', scope)
    review(db, q); review(db, concept)
    relation = edge(db, q, concept); review(db, relation, 'relation')
    release = publish(db, scope)
    return q, concept, relation, release


def facts(db, scope=None):
    """Compare exact persisted rows, including receipts and active head."""
    with db.connect() as conn:
        result = {}
        for table in sorted(inspect(conn).get_table_names()):
            if not table.startswith('knowledge_'):
                continue
            rows = conn.exec_driver_sql('SELECT * FROM "' + table + '"').mappings().all()
            if scope is not None:
                rows = [row for row in rows if row.get('scope', row.get('key')) == scope]
            result[table] = sorted([dict(row) for row in rows], key=lambda row: json.dumps(row, sort_keys=True))
        return result


@pytest.mark.parametrize('field,new_value', [('title', '什么是事务？'), ('answer', '事务是一组整体提交或回滚的操作。')])
def test_lc001_current_private_edit_invalidates_without_resume_digest_change(resumes, field, new_value):
    db, service = resumes
    q, _, relation, release = private_fixture(db)
    before = facts(db)
    service.edit_question(q['external_id'], QuestionEdit(resume_id='fixture-resume-a', **{field: new_value}))
    current = graph(db, q['scope'])
    assert current['relations'] == []
    assert current['unavailable'][0]['id'] == relation['id']
    assert 'SOURCE_STALE' in current['unavailable'][0]['reasons']
    assert facts(db) == before
    with Session(db) as s:
        assert s.get(ResumeDocument, 'fixture-resume-a').sha256 == 'a'*64
        assert s.get(ResumeDocument, 'fixture-resume-a').analysis_version == 1
        assert s.get(EntityRevision, q['revision']['id']).payload['sources'][0]['content']['answer'] == ANSWER
        k.validate_snapshot(s)


def test_lc002_zero_new_edges_source_edit_rejects_preview_atomically(resumes):
    db, service = resumes
    q, _, _, _ = private_fixture(db)
    p = preview(db, q['scope'])
    assert p['changes']['new_relations'] == 0
    before = facts(db)
    service.edit_question(q['external_id'], QuestionEdit(resume_id='fixture-resume-a', answer='不同内容'))
    with pytest.raises(KnowledgeError) as error:
        confirm(db, p)
    assert error.value.status == 409
    assert facts(db) == before


def test_lc003_single_question_delete_keeps_exact_history_but_excludes_current(resumes):
    db, service = resumes
    q, _, relation, release = private_fixture(db)
    p = preview(db, q['scope']); before = facts(db)
    service.delete_question(q['external_id'], 'fixture-resume-a')
    current = graph(db, q['scope'])
    assert current['relations'] == []
    assert current['unavailable'][0]['reasons'] == ['SOURCE_DELETED']
    assert graph(db, q['scope'], release['release_id'])['unavailable'][0]['id'] == relation['id']
    assert facts(db) == before
    with pytest.raises(KnowledgeError) as error:
        confirm(db, p)
    assert error.value.status == 409
    assert facts(db) == before
    with Session(db) as s:
        k.validate_snapshot(s)


def test_lc004_exact_restore_and_content_aba_reuses_original_review_without_forged_history(resumes):
    db, service = resumes
    q, _, relation, _ = private_fixture(db)
    before = facts(db); p = preview(db, q['scope'])
    service.edit_question(q['external_id'], QuestionEdit(resume_id='fixture-resume-a', title='临时编辑'))
    assert not graph(db, q['scope'])['relations']
    service.restore(q['external_id'], 'fixture-resume-a')
    assert [r['id'] for r in graph(db, q['scope'])['relations']] == [relation['id']]
    assert facts(db) == before
    # CAS is current tuple equality, not a claim to detect vanished intermediate edits.
    confirm(db, p)
    with Session(db) as s:
        assert len(list(s.scalars(select(Review)))) == 3


def test_lc005_restore_name_does_not_validate_different_source_snapshot(resumes):
    db, service = resumes
    service.edit_question('fixture-private-question-a', QuestionEdit(resume_id='fixture-resume-a', title='不同审核标题'))
    q, _, _, _ = private_fixture(db)
    service.restore(q['external_id'], 'fixture-resume-a')
    assert graph(db, q['scope'])['unavailable'][0]['reasons'] == ['SOURCE_STALE']


def test_lc006_same_text_other_id_or_owner_never_inherits_source_authority(resumes):
    db, service = resumes
    q, _, _, _ = private_fixture(db)
    service.delete_question(q['external_id'], 'fixture-resume-a')
    current = graph(db, q['scope'])
    assert not current['relations']
    with Session(db) as s:
        assert s.get(ResumeQuestion, 'fixture-private-question-copy').answer == ANSWER
        assert s.get(ResumeQuestion, 'fixture-private-question-b').answer == ANSWER
        assert k.candidates(s, 'resume:fixture-resume-b')['entities'] == []
    with pytest.raises(KnowledgeError, match='SCOPE_MISMATCH'):
        entity(db, '不能继承', 'resume:fixture-resume-b', 'resume_question', q['external_id'], [])


@pytest.mark.parametrize('title,answer,equivalent', [
    ('A\r\nB\r', 'X\r\nY\r', True), ('A\nB\n', 'X\nY\n', True),
    (' A\nB\n', 'X\nY\n', False), ('a\nB\n', 'X\nY\n', False),
    ('Ａ\nB\n', 'X\nY\n', False), ('A\nB\n', 'X\nY\n ', False),
])
def test_lc007_private_content_exact_norm_and_excerpts(resumes, title, answer, equivalent):
    db, service = resumes
    service.edit_question('fixture-private-question-a', QuestionEdit(resume_id='fixture-resume-a', title='A\nB\n', answer='X\nY\n'))
    source_input = dict(kind='resume_question_current', resume_id='fixture-resume-a', resume_question_id='fixture-private-question-a', field='answer', start_line=2, end_line=3)
    with Session(db) as s:
        source = capture(s, 'resume:fixture-resume-a', source_input)
        expected = dict(normalization_version=NORM, title='A\nB\n', answer='X\nY\n')
        assert source['content_sha256'] == sha256(json.dumps(expected, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
        assert source['text'] == 'Y\n'
        assert source['excerpt_sha256'] == sha256(b'Y\n').hexdigest()
    q, _, _, _ = private_fixture(db)
    service.edit_question('fixture-private-question-a', QuestionEdit(resume_id='fixture-resume-a', title=title, answer=answer))
    with Session(db) as s:
        assert (digest(private_content(s.get(ResumeQuestion, 'fixture-private-question-a'))) == source['content_sha256']) is equivalent
    current = graph(db, q['scope'])
    assert bool(current['relations']) is equivalent
    if not equivalent:
        assert current['unavailable'][0]['reasons'] == ['SOURCE_STALE']
    unknown = deepcopy(source); unknown['normalization_version'] = 'unknown-v99'
    unknown['snapshot_hash'] = digest({name: value for name, value in unknown.items() if name != 'snapshot_hash'})
    with pytest.raises(KnowledgeError, match='UNKNOWN_NORMALIZATION'):
        validate_source(unknown, 'resume:fixture-resume-a')


def test_lc008_inactive_canonical_all_three_relations_keep_history(public_engine):
    db = public_engine
    a, b, c = [entity(db, name) for name in ('合成A', '合成B', '合成C')]
    project = entity(db, '合成公开项目', kind='project')
    for node in (a, b, c, project): review(db, node)
    relations = [edge(db, project, b), edge(db, a, b, 'prerequisite'), edge(db, b, c, 'prerequisite'), edge(db, b, c, 'related_to')]
    for relation in relations: review(db, relation, 'relation')
    initial = publish(db)
    disabled = revise(db, b, active=False); review(db, disabled)
    p = preview(db)
    assert len(p['impacts']['unavailable']) == 4
    publish(db)
    current = graph(db)
    assert not current['relations'] and len(current['unavailable']) == 4
    assert all(item['reasons'] == ['KNOWLEDGE_INACTIVE'] for item in current['unavailable'])
    with Session(db) as s:
        assert len(list(s.scalars(select(RelationRevision)))) == 4
        assert len(list(s.scalars(select(Review)))) == 9
    assert len(graph(db, release_id=initial['release_id'])['relations']) == 4


def test_lc009_merge_target_inactive_preserves_canonical_history_and_blocks_new_assertions(public_engine):
    db = public_engine
    a, b = entity(db, '合成A'), entity(db, '合成B')
    project = entity(db, '合成项目', kind='project')
    a = revise(db, a, merge_to=b['id'])
    for node in (a, b, project): review(db, node)
    relation = edge(db, project, a); review(db, relation, 'relation'); publish(db)
    disabled = revise(db, b, active=False); review(db, disabled); publish(db)
    current = graph(db)
    assert current['unavailable'][0]['canonical_to'] == b['id']
    assert current['unavailable'][0]['reasons'] == ['KNOWLEDGE_INACTIVE']
    c = entity(db, '合成C'); review(db, c)
    c = revise(db, c, merge_to=b['id']); review(db, c)
    before = facts(db)
    with pytest.raises(KnowledgeError, match='KNOWLEDGE_INACTIVE'):
        preview(db)
    assert facts(db) == before


def test_lc009_inactive_does_not_hide_prerequisite_cycle(public_engine):
    db = public_engine
    a, b = entity(db, '合成A'), entity(db, '合成B')
    ab = edge(db, a, b, 'prerequisite'); ba = edge(db, b, a, 'prerequisite')
    for node in (a, b): review(db, node)
    for relation in (ab, ba): review(db, relation, 'relation')
    b = revise(db, b, active=False); review(db, b)
    with pytest.raises(KnowledgeError, match='PREREQUISITE_CYCLE'):
        preview(db)


def test_lc010_rollback_old_node_state_rechecks_current_private_source(resumes):
    db, service = resumes
    q, concept, _, initial = private_fixture(db)
    disabled = revise(db, concept, active=False); review(db, disabled); stopped = publish(db, q['scope'])
    assert not graph(db, q['scope'])['relations']
    assert len(graph(db, q['scope'], initial['release_id'])['relations']) == 1
    service.edit_question(q['external_id'], QuestionEdit(resume_id='fixture-resume-a', answer='新的当前答案'))
    p = preview(db, q['scope'], rollback_release_id=initial['release_id'])
    confirm(db, p)
    assert graph(db, q['scope'])['active_release_id'] == initial['release_id']
    assert graph(db, q['scope'])['unavailable'][0]['reasons'] == ['SOURCE_STALE']
    assert set(graph(db, q['scope'], stopped['release_id'])['unavailable'][0]['reasons']) == {'SOURCE_STALE', 'KNOWLEDGE_INACTIVE'}


def test_private_public_base_change_requires_explicit_rebase_and_stale_preview_rejects(resumes):
    db, _ = resumes
    concept = entity(db, '公共幂等性'); review(db, concept); public_first = publish(db)
    project = entity(db, 'A私有项目', 'resume:fixture-resume-a', 'project'); review(db, project)
    relation = edge(db, project, concept); review(db, relation, 'relation'); first = publish(db, project['scope'])
    p = preview(db, project['scope'])
    publish(db)
    assert graph(db, project['scope'])['unavailable'][0]['reasons'] == ['PUBLIC_BASE_STALE']
    before = facts(db)
    with pytest.raises(KnowledgeError) as error: confirm(db, p)
    assert error.value.status == 409 and facts(db) == before
    rebased = publish(db, project['scope'])
    assert len(rebased['graph']['relations']) == 1
    assert rebased['graph']['public_base_release_id'] != public_first['release_id']
    assert not graph(db)['relations'] and not graph(db, 'resume:fixture-resume-b')['relations']


def test_endpoint_meaning_change_requires_explicit_relation_revision_and_review(public_engine):
    db = public_engine
    a, b = entity(db, '合成A'), entity(db, '合成B')
    for node in (a, b): review(db, node)
    relation = edge(db, a, b, 'prerequisite'); review(db, relation, 'relation'); publish(db)
    changed = revise(db, b, name='含义修改后的B'); review(db, changed)
    before = facts(db)
    with pytest.raises(KnowledgeError, match='ENDPOINT_REVIEW_STALE'): preview(db)
    assert facts(db) == before
    revised_edge = rebind(db, relation)
    with pytest.raises(KnowledgeError, match='ENDPOINT_REVIEW_STALE'): preview(db)
    review(db, revised_edge, 'relation'); publish(db)
    assert graph(db)['relations'][0]['revision']['payload']['endpoint_revisions']['to'] == changed['revision']['id']


def test_ai_prepared_candidate_never_publishes_and_test_reviews_not_real_human(public_engine, monkeypatch):
    db = public_engine
    candidate = entity(db, 'AI整理待审候选', prepared='ai')
    assert preview(db)['entity_revision_ids'] == []
    assert graph(db)['entities'] == []
    record = review(db, candidate)
    assert record['actor_kind'] == 'test_simulation'
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '0')
    with pytest.raises(KnowledgeError, match='REVIEW_REQUIRED'): preview(db)
    assert graph(db)['entities'] == []


def test_lc016_delete_whole_resume_scope_only_and_preserves_independent_backup_copy(resumes, tmp_path):
    import sqlite3
    db, service = resumes
    a, _, _, _ = private_fixture(db)
    private_fixture(db, 'resume:fixture-resume-b', 'fixture-private-question-b')
    public = entity(db, '公共知识不变'); review(db, public); publish(db)
    public_before, b_before = facts(db, 'public'), facts(db, 'resume:fixture-resume-b')
    copy_path = tmp_path / 'historical-privacy-copy.db'
    with sqlite3.connect(db.url.database) as source, sqlite3.connect(copy_path) as target:
        source.backup(target)
    copy_hash = sha256(copy_path.read_bytes()).hexdigest()
    service.delete('fixture-resume-a')
    assert facts(db, 'public') == public_before and facts(db, 'resume:fixture-resume-b') == b_before
    assert all(not rows for rows in facts(db, a['scope']).values())
    assert sha256(copy_path.read_bytes()).hexdigest() == copy_hash
    with sqlite3.connect(copy_path) as historical:
        assert historical.execute("SELECT count(*) FROM knowledge_entity_revisions WHERE scope='resume:fixture-resume-a'").fetchone()[0] == 2
    with Session(db) as s:
        assert s.get(ResumeDocument, 'fixture-resume-a') is None
        k.validate_snapshot(s)


def test_parallel_identical_confirm_has_single_release_and_receipt(public_engine):
    db = public_engine
    a = entity(db, '并发合成知识'); review(db, a)
    p, request = preview(db), key()
    ready = Barrier(2)
    def run():
        ready.wait(timeout=10)
        return confirm(db, p, request)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: run(), range(2)))
    assert results[0] == results[1]
    with Session(db) as s:
        assert len(list(s.scalars(select(Release)))) == 1
        assert s.get(Scope, 'public').head_revision == 1
        assert len(list(s.scalars(select(Receipt).where(Receipt.request_key == request)))) == 1


def test_failed_member_insert_rolls_back_entire_publish(public_engine):
    db = public_engine
    candidate = entity(db, '失败原子性合成知识'); review(db, candidate)
    p = preview(db); before = facts(db)
    with db.begin() as conn:
        conn.exec_driver_sql("CREATE TRIGGER fixture_abort_member BEFORE INSERT ON knowledge_release_members BEGIN SELECT RAISE(ABORT, 'synthetic publish interruption'); END")
    with pytest.raises(Exception, match='synthetic publish interruption'):
        confirm(db, p)
    assert facts(db) == before
    with db.begin() as conn: conn.exec_driver_sql('DROP TRIGGER fixture_abort_member')
    assert confirm(db, p)['ok'] is True


def test_alias_normalization_namespace_and_no_punctuation_loss(public_engine):
    db = public_engine
    for name in ('C++', 'C#', 'C.', 'C'):
        review(db, entity(db, name))
    review(db, entity(db, 'C++', domain='different-domain'))
    publish(db)
    conflict = entity(db, '  Ｃ++  '); review(db, conflict)
    with pytest.raises(KnowledgeError, match='ALIAS_CONFLICT'): preview(db)


def test_current_private_scope_and_source_options_never_leak_other_resume(resumes):
    db, _ = resumes
    private_fixture(db)
    public = entity(db, '公开节点'); review(db, public); publish(db)
    with Session(db) as s:
        a = k.candidates(s, 'resume:fixture-resume-a')
        b = k.candidates(s, 'resume:fixture-resume-b')
        public_candidates = k.candidates(s, 'public')
        assert len(a['entities']) == 2
        assert b['entities'] == [] and b['relations'] == []
        assert [item['id'] for item in public_candidates['entities']] == [public['id']]
        assert {item['id'] for item in k.source_options(s, 'resume:fixture-resume-a')['questions']} == {'fixture-private-question-a', 'fixture-private-question-copy'}
        assert {item['id'] for item in k.source_options(s, 'resume:fixture-resume-b')['questions']} == {'fixture-private-question-b'}
        assert all(item['scope'] == 'public' for item in b['public_entities'])


def test_same_private_id_reassigned_to_other_owner_does_not_restore_eligibility(resumes):
    db, _ = resumes
    q, _, _, _ = private_fixture(db)
    with writing(db) as s:
        s.get(ResumeQuestion, q['external_id']).resume_id = 'fixture-resume-b'
    assert graph(db, q['scope'])['relations'] == []
    assert graph(db, q['scope'])['unavailable'][0]['reasons'] == ['SOURCE_DELETED']
    with Session(db) as s:
        assert k.candidates(s, 'resume:fixture-resume-b')['entities'] == []
    with writing(db) as s:
        s.get(ResumeQuestion, q['external_id']).resume_id = 'fixture-resume-a'
    assert len(graph(db, q['scope'])['relations']) == 1


def test_private_stale_candidate_cannot_gain_new_accepted_review(resumes):
    db, service = resumes
    q = entity(db, '私有未审候选', 'resume:fixture-resume-a', 'resume_question', 'fixture-private-question-a', [])
    before = facts(db)
    service.edit_question(q['external_id'], QuestionEdit(resume_id='fixture-resume-a', answer='新内容'))
    with pytest.raises(KnowledgeError, match='SOURCE_STALE') as error:
        review(db, q)
    assert error.value.status == 409 and facts(db) == before


def test_pending_semantic_edit_does_not_replace_previous_accepted_version(public_engine):
    db = public_engine
    original = entity(db, '原审核含义'); review(db, original); publish(db)
    revised = revise(db, original, name='尚未确认含义')
    p = preview(db)
    assert p['entity_revision_ids'] == [original['revision']['id']]
    publish(db)
    assert graph(db)['entities'][0]['revision']['id'] == original['revision']['id']
    review(db, revised, decision='request_changes')
    assert preview(db)['entity_revision_ids'] == [original['revision']['id']]


def test_parallel_revision_cas_preserves_one_winner_without_partial_receipt(public_engine):
    db = public_engine
    original = entity(db, '并发修订原稿')
    ready = Barrier(2)
    def run(index):
        ready.wait(timeout=10)
        try:
            return revise(db, original, name='修订' + str(index))
        except KnowledgeError as error:
            return error
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    assert len([result for result in results if isinstance(result, dict)]) == 1
    assert [result.code for result in results if isinstance(result, KnowledgeError)] == ['STALE_REVISION']
    with Session(db) as s:
        assert len(list(s.scalars(select(EntityRevision)))) == 2
        assert len(list(s.scalars(select(Receipt)))) == 2


def test_merge_self_loop_cycle_and_canonical_duplicate_are_not_silently_dropped(public_engine):
    db = public_engine
    a, b, c = [entity(db, name) for name in ('合成A', '合成B', '合成C')]
    for node in (a, b, c): review(db, node)
    ab = edge(db, a, b, 'prerequisite'); review(db, ab, 'relation')
    merged = revise(db, b, merge_to=a['id']); review(db, merged)
    with pytest.raises(KnowledgeError, match='SELF_LOOP'): preview(db)
    unmerged = revise(db, merged, merge_to=None); review(db, unmerged)
    # Two asserted edges would share the same key after C -> B merge.
    ac = edge(db, a, c, 'prerequisite'); review(db, ac, 'relation')
    c = revise(db, c, merge_to=b['id']); review(db, c)
    with pytest.raises(KnowledgeError, match='DUPLICATE_RELATION'): preview(db)


def test_api_source_change_is_409_and_preserves_persisted_knowledge_rows(resumes):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    db, service = resumes
    q, _, _, _ = private_fixture(db)
    with TestClient(create_app(db)) as client:
        response = client.post('/api/knowledge/publish/preview', json={'scope': q['scope']})
        assert response.status_code == 200
        p = response.json(); before = facts(db)
        service.edit_question(q['external_id'], QuestionEdit(resume_id='fixture-resume-a', title='预览后改题'))
        response = client.post('/api/knowledge/publish/confirm', json=dict(scope=q['scope'], preview=p,
            confirmed=True, reviewer_label='模拟API确认', request_key=key()))
        assert response.status_code == 409
        assert facts(db) == before


@pytest.mark.parametrize('sample_id', ['2A-P01', '2A-P02', '2A-P03', '2A-L01', '2A-B01', '2A-B02', '2A-B03', '2A-B04', '2A-B05', '2A-B06', '2A-B07', '2A-B08', '2A-B09', '2A-B10', '2A-B11'])
def test_frozen_fifteen_candidate_structural_contracts(resumes, sample_id):
    """Materialize frozen input in temporary DB; no semantics automatically accepted."""
    db, _ = resumes
    frozen = json.loads((ROOT / 'docs/2a-review-samples.json').read_text(encoding='utf-8'))
    sample = next(item for item in frozen['candidates'] if item['sample_id'] == sample_id)
    assert sample['reviewer'] is None and sample['approved_revision'] is None
    contract = sample['relation']; scope = contract['scope']
    nodes = {}
    for node in sample['knowledge_candidates']:
        if node['id'] not in nodes:
            node_scope = 'resume:fixture-resume-b' if sample_id == '2A-B06' else ('public' if sample_id == '2A-B10' else scope)
            nodes[node['id']] = entity(db, node['name'], node_scope, aliases=node['aliases'], prepared='ai')
    def endpoint(identity, is_target=False):
        if identity in nodes: return nodes[identity]
        if identity.startswith('q-'):
            return entity(db, '公开原题', 'public', 'question', identity, [])
        return entity(db, '合成私有项目' if 'project' in identity else '合成要求',
            'resume:fixture-resume-a' if ('project' in identity and sample_id in ('2A-B06', '2A-B07', '2A-B10')) else scope,
            'project' if 'project' in identity else 'requirement')
    if sample_id == '2A-B10':
        for node in nodes.values(): review(db, node)
        publish(db)
    a, b = endpoint(contract['from_id']), endpoint(contract['to_id'], True)
    if sample_id in ('2A-B02', '2A-B06', '2A-B07', '2A-B08'):
        expected = {'2A-B02': 'SELF_LOOP', '2A-B06': 'SCOPE_MISMATCH', '2A-B07': 'SCOPE_MISMATCH', '2A-B08': 'INVALID_ENDPOINT_TYPE'}[sample_id]
        before = facts(db)
        with pytest.raises(KnowledgeError, match=expected): edge(db, a, b, contract['type'], scope)
        assert facts(db) == before
        return
    if sample_id == '2A-B04':
        source = deepcopy(a['revision']['payload']['sources'][0]); source['snapshot_hash'] = 'f'*64
        with pytest.raises(KnowledgeError, match='SOURCE_HASH_MISMATCH'):
            entity(db, '伪摘要不允许', sources=[source])
        return
    relation = edge(db, a, b, contract['type'], scope)
    # Even legacy K01 inference and valid shape are candidates until actual explicit review.
    assert graph(db, scope)['relations'] == []
    with Session(db) as s:
        assert s.get(RelationRevision, relation['revision']['id']).payload['action'] == 'assert'
        assert s.scalar(select(Review).where(Review.relation_revision_id == relation['revision']['id'])) is None
    if sample_id in ('2A-B01', '2A-B09'):
        with pytest.raises(KnowledgeError, match='DUPLICATE_RELATION'):
            edge(db, b if sample_id == '2A-B09' else a, a if sample_id == '2A-B09' else b, contract['type'], scope)
    if sample_id == '2A-B03':
        reverse = edge(db, b, a, 'prerequisite')
        for node in (a, b): review(db, node)
        for item in (relation, reverse): review(db, item, 'relation')
        with pytest.raises(KnowledgeError, match='PREREQUISITE_CYCLE'): preview(db)
    if sample_id == '2A-B05':
        for node in (a, b): review(db, node)
        review(db, relation, 'relation'); publish(db)
        from backend.catalog.models import Question
        with writing(db) as s: s.get(Question, a['id']).active = False
        assert graph(db)['unavailable'][0]['reasons'] == ['QUESTION_RETIRED']
        with writing(db) as s: s.get(Question, a['id']).active = True
        assert len(graph(db)['relations']) == 1
