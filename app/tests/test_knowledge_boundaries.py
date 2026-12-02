"""Public-node liveness and selectable endpoint boundaries, fictional DB only."""
from copy import deepcopy
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.catalog.models import Question
from backend.db import writing
from backend.knowledge import service as k
from test_knowledge import entity, accept, publish, relation, key, manual
from test_knowledge_lifecycle import resumes  # noqa: F401 - isolated fictional owners


@pytest.fixture(autouse=True)
def simulation(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')


def source_question(db):
    with Session(db) as s:
        q = s.scalar(select(Question).where(Question.active))
        identity, title = q.id, q.title
    item = entity(db, title, 'question', external_id=identity, sources=[])
    accept(db, item)
    return item


def revise(db, node, **changes):
    with writing(db) as s:
        payload = deepcopy(node['revision']['payload'])
        payload.update(changes)
        item = k.revise_entity(s, node['id'], dict(scope='public', expected_revision_id=node['revision']['id'],
                                payload=payload, request_key=key()))
    accept(db, item)
    return item


def test_published_node_reports_current_source_staleness_without_edges(public_engine):
    q = source_question(public_engine)
    publish(public_engine)
    with writing(public_engine) as s:
        s.get(Question, q['id']).title += '（公开合成编辑）'
    with Session(public_engine) as s:
        node = k.graph(s, 'public')['entities'][0]
        assert node.get('usable') is False
        assert node.get('reasons') == ['SOURCE_STALE']


def test_private_endpoint_options_only_include_current_public_knowledge(resumes):
    db, _ = resumes
    q = source_question(db)
    current = entity(db, '可引用概念')
    stopped = entity(db, '已停用概念')
    accept(db, current); accept(db, stopped); publish(db)
    revise(db, stopped, active=False); publish(db)
    with Session(db) as s:
        options = k.candidates(s, 'resume:fixture-resume-a')['public_entities']
    assert {node['id'] for node in options} == {current['id']}
    assert all(node['kind'] == 'knowledge' for node in options)


def test_new_edge_rejects_inactive_canonical_target_at_candidate_creation(public_engine):
    q = source_question(public_engine)
    alias = entity(public_engine, '合并前概念')
    target = entity(public_engine, '合并目标概念')
    accept(public_engine, alias); accept(public_engine, target); publish(public_engine)
    revise(public_engine, alias, merge_to=target['id']); publish(public_engine)
    revise(public_engine, target, active=False); publish(public_engine)
    with pytest.raises(ValueError, match='KNOWLEDGE_INACTIVE'):
        relation(public_engine, q, alias, 'covers')
