"""2A public synthetic contracts; simulated confirmations never human labels."""
from copy import deepcopy
import importlib
import json
from uuid import uuid4
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import writing
from backend.catalog.models import Question

def k():return importlib.import_module('backend.knowledge.service')
def key():return str(uuid4())
def manual(text='公开合成知识依据'):
    return dict(kind='manual',reference='public-test-fixture-v1',text=text)
@pytest.fixture(autouse=True)
def explicit_test_reviewer(monkeypatch):monkeypatch.setenv('KNOWLEDGE_TEST_MODE','1')
def entity(db,name='事务',kind='knowledge',scope='public',external_id=None,sources=None):
    with writing(db) as s:
        return k().create_entity(s,dict(scope=scope,kind=kind,external_id=external_id,
            payload=dict(name=name,domain='public-test',aliases=[],active=True,merge_to=None,
                sources=([manual()] if sources is None else sources)),prepared_by_kind='test',request_key=key()))
def accept(db,item,kind='entity',scope='public'):
    with writing(db) as s:
        return k().review(s,dict(scope=scope,target_kind=kind,revision_id=item['revision']['id'],
            expected_hash=item['revision']['hash'],decision='accept',reviewer_label='公开测试模拟审核员',
            reason='工程夹具模拟，非真实用户语义标签',confirmed=True,request_key=key()))
def publish(db,scope='public'):
    with Session(db) as s:p=k().preview(s,dict(scope=scope))
    with writing(db) as s:return k().confirm(s,dict(scope=scope,preview=p,confirmed=True,reviewer_label='测试模拟发布',request_key=key()))
def relation(db,a,b,kind='prerequisite',scope='public'):
    with writing(db) as s:return k().create_relation(s,dict(scope=scope,type=kind,from_id=a['id'],to_id=b['id'],sources=[],reason='合成结构验证',prepared_by_kind='test',request_key=key()))

def test_candidate_does_not_enter_graph_and_simulation_is_explicit(public_engine):
    item=entity(public_engine)
    with Session(public_engine) as s:assert k().graph(s,'public')['relations']==[]
    record=accept(public_engine,item)
    assert record['actor_kind']=='test_simulation'
    publish(public_engine)
    with Session(public_engine) as s:assert len(k().graph(s,'public')['entities'])==1

def test_aliases_namespaces_stable_revision_and_conflict(public_engine):
    a=entity(public_engine,'事务')
    with writing(public_engine) as s:
        payload=deepcopy(a['revision']['payload']);payload['name']='数据库事务';payload['aliases']=['事务']
        payload['sources']=[manual()]
        revised=k().revise_entity(s,a['id'],dict(scope='public',expected_revision_id=a['revision']['id'],payload=payload,request_key=key()))
    assert revised['id']==a['id'] and revised['revision']['id']!=a['revision']['id']
    accept(public_engine,revised);publish(public_engine)
    b=entity(public_engine,'事务');accept(public_engine,b)
    with pytest.raises(ValueError,match='ALIAS_CONFLICT'):
        with Session(public_engine) as s:k().preview(s,dict(scope='public'))

@pytest.mark.parametrize('kind',['prerequisite','related_to'])
def test_self_loop_rejected(public_engine,kind):
    a=entity(public_engine)
    with pytest.raises(ValueError,match='SELF_LOOP'):relation(public_engine,a,a,kind)

def test_prerequisite_batch_cycle_and_related_reverse_duplicate(public_engine):
    a=entity(public_engine,'合成A');b=entity(public_engine,'合成B')
    accept(public_engine,a);accept(public_engine,b)
    ab=relation(public_engine,a,b);ba=relation(public_engine,b,a)
    accept(public_engine,ab,'relation');accept(public_engine,ba,'relation')
    with pytest.raises(ValueError,match='PREREQUISITE_CYCLE'):
        with Session(public_engine) as s:k().preview(s,dict(scope='public'))
    related=relation(public_engine,a,b,'related_to')
    with pytest.raises(ValueError,match='DUPLICATE_RELATION'):relation(public_engine,b,a,'related_to')

def test_publish_source_cas_and_idempotent_receipt(public_engine):
    a=entity(public_engine);accept(public_engine,a)
    with Session(public_engine) as s:p=k().preview(s,dict(scope='public'))
    body=dict(scope='public',preview=p,confirmed=True,reviewer_label='测试模拟发布',request_key=key())
    with writing(public_engine) as s:first=k().confirm(s,body)
    with writing(public_engine) as s:assert k().confirm(s,body)==first
    conflict=deepcopy(body);conflict['reviewer_label']='不同载荷'
    with pytest.raises(ValueError,match='REQUEST_CONFLICT'):
        with writing(public_engine) as s:k().confirm(s,conflict)
    with pytest.raises(ValueError,match='STALE_PREVIEW'):
        with writing(public_engine) as s:k().confirm(s,{**body,'request_key':key()})

def test_inactive_endpoints_preserve_edge_history_and_rollback(public_engine):
    a=entity(public_engine,'合成A');b=entity(public_engine,'合成B')
    accept(public_engine,a);accept(public_engine,b)
    ab=relation(public_engine,a,b);accept(public_engine,ab,'relation');initial=publish(public_engine)
    with writing(public_engine) as s:
        payload=deepcopy(b['revision']['payload']);payload.update(active=False,sources=[manual()])
        disabled=k().revise_entity(s,b['id'],dict(scope='public',expected_revision_id=b['revision']['id'],payload=payload,request_key=key()))
    accept(public_engine,disabled);publish(public_engine)
    with Session(public_engine) as s:
        graph=k().graph(s,'public');assert not graph['relations']
        assert graph['unavailable'][0]['reasons']==['KNOWLEDGE_INACTIVE']
        old=k().graph(s,'public',initial['release_id']);assert old['historical']
        p=k().preview(s,dict(scope='public',rollback_release_id=initial['release_id']))
    with writing(public_engine) as s:k().confirm(s,dict(scope='public',preview=p,confirmed=True,reviewer_label='测试回滚',request_key=key()))
    with Session(public_engine) as s:
        assert len(k().graph(s,'public')['relations'])==1
        k().validate_snapshot(s)

def test_question_sources_use_existing_uid_and_do_not_change_learning(public_engine):
    with Session(public_engine) as s:
        q=s.scalar(select(Question).where(Question.active))
        identity,title=q.id,q.title
        from backend.backup.service import export
        before=export(s)['learning']
    q=entity(public_engine,title,'question',external_id=identity,sources=[])
    assert q['id']==identity
    concept=entity(public_engine);accept(public_engine,q);accept(public_engine,concept)
    edge=relation(public_engine,q,concept,'covers');accept(public_engine,edge,'relation');publish(public_engine)
    with Session(public_engine) as s:
        assert export(s)['learning']==before
        assert len(k().graph(s,'public')['relations'])==1
