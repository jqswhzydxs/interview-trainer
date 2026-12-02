"""Review findings: authoritative source binding and historical closure."""
from copy import deepcopy
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.catalog.models import Question, QuestionSource
from backend.db import writing
from backend.knowledge import service as k
from backend.knowledge.models import EntityRevision, RelationRevision, Release, Member, Scope
from backend.knowledge.rules import digest
from backend.resume.schemas import QuestionEdit
from test_knowledge_lifecycle import resumes, entity, review, edge, publish, graph, revise, manual


@pytest.fixture(autouse=True)
def simulated(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')


@pytest.mark.parametrize('action', ['edit', 'delete'])
def test_manual_evidence_cannot_replace_private_current_binding(resumes, action):
    db, service = resumes
    scope = 'resume:fixture-resume-a'
    q = entity(db, '私有问题', scope, 'resume_question', 'fixture-private-question-a', [manual()])
    c = entity(db, '概念', scope)
    review(db, q); review(db, c)
    # A second explicit human source on the relation cannot replace endpoint liveness either.
    with writing(db) as s:
        e = k.create_relation(s, dict(scope=scope, type='covers', from_id=q['id'], to_id=c['id'],
                              sources=[manual()], reason='合成补充证据', request_key='edge-' + action))
    review(db, e, 'relation'); publish(db, scope)
    if action == 'edit':
        service.edit_question(q['external_id'], QuestionEdit(resume_id='fixture-resume-a', answer='完全不同的新答案'))
    else:
        service.delete_question(q['external_id'], 'fixture-resume-a')
    result = graph(db, scope)
    assert result['relations'] == []
    assert result['unavailable'][0]['reasons'] == ['SOURCE_STALE' if action == 'edit' else 'SOURCE_DELETED']


def test_incomplete_expanded_catalog_source_is_rejected_on_input(public_engine):
    bad = dict(kind='catalog_question', scope='public', normalization_version='resume-question-content-v1')
    bad['snapshot_hash'] = digest(bad)
    with pytest.raises(ValueError):
        entity(public_engine, '损坏来源不能保存', sources=[bad])


def test_forged_catalog_excerpt_cannot_reuse_current_fingerprint(public_engine):
    with Session(public_engine) as s:
        q = s.scalar(select(Question).where(Question.active))
        identity = q.id
    q = entity(public_engine, '公开问题', 'public', 'question', identity, [])
    source = deepcopy(q['revision']['payload']['sources'][0])
    source['text'] = '与权威题目无关的伪造来源摘录'
    source['snapshot_hash'] = digest({k: v for k, v in source.items() if k != 'snapshot_hash'})
    with pytest.raises(ValueError):
        entity(public_engine, '伪造摘录不能保存', sources=[source])


def test_snapshot_only_catalog_evidence_is_not_current_authority(public_engine):
    with writing(public_engine) as s:
        q = s.scalar(select(Question).where(Question.active))
        identity = q.id
        for source in s.scalars(select(QuestionSource).where(QuestionSource.question_id == identity)):
            source.verification, source.unlocated = 'snapshot_only', True
    q = entity(public_engine, '旧来源候选可保留但不能接受', 'public', 'question', identity, [])
    with pytest.raises(ValueError, match='SOURCE_STALE'):
        review(public_engine, q)
    assert graph(public_engine)['entities'] == []


def test_snapshot_release_cannot_combine_new_meaning_with_old_endpoint_review(public_engine):
    a, b = entity(public_engine, '旧含义A'), entity(public_engine, 'B')
    review(public_engine, a); review(public_engine, b)
    e = edge(public_engine, a, b, 'prerequisite'); review(public_engine, e, 'relation')
    first = publish(public_engine)
    changed = revise(public_engine, a, name='全新含义A'); review(public_engine, changed)
    with writing(public_engine) as s:
        release = Release(id='kl-synthetic-bad-closure', scope='public', parent_id=first['release_id'],
                          public_base_release_id=None, rule_version='knowledge-relations-v1',
                          normalization_version='resume-question-content-v1', created_at=k.now(), hash='')
        rows = []
        for kind, item in [('entity', changed), ('entity', b), ('relation', e)]:
            revision = s.get(EntityRevision if kind == 'entity' else RelationRevision, item['revision']['id'])
            record = k._review(s, revision, kind)
            rows.append((kind, revision.id, record.id))
        release.hash = k._release_hash(release, rows)
        s.add(release); s.flush()
        for i, (kind, revision, record) in enumerate(rows):
            s.add(Member(id='km-synthetic-' + str(i), scope='public', release_id=release.id,
                         entity_revision_id=revision if kind == 'entity' else None,
                         relation_revision_id=revision if kind == 'relation' else None, review_id=record))
        s.flush()
        scope = s.get(Scope, 'public')
        scope.active_release_id, scope.head_revision = release.id, scope.head_revision+1
    with Session(public_engine) as s:
        with pytest.raises(ValueError, match='ENDPOINT_REVIEW_STALE'):
            k.validate_snapshot(s)
