"""ACC-2B-001: published projects explain context without affecting learning."""
from copy import deepcopy
import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import writing
from backend.main import create_app
from backend.catalog.models import Question
from backend.resume.models import ResumeQuestion
from backend.knowledge import path_service, service as knowledge
from backend.knowledge.path import plan
from backend.knowledge.path_errors import PathError
from test_knowledge import entity, accept, relation, publish
from test_knowledge_lifecycle import resumes, revise, rebind
from test_learning_path_goals import create, isolated_signing, AT
from test_learning_path_snapshot import draft_for, requirement_ref, all_rows
from path_fixtures import node, edge


def without_dag(value):
    return {k:v for k,v in value.items() if k != 'reason_dag'}


@pytest.mark.parametrize('scope', ['public', 'resume:synthetic-owner'])
@pytest.mark.parametrize('usable', [True, False])
@pytest.mark.parametrize('ready', [True, False])
def test_project_background_preserves_all_planning_and_coverage_outputs(scope, usable, ready):
    graph = dict(entities=[node('K', scope=scope), node('X', scope=scope), node('R', 'requirement', scope=scope)],
                 relations=[edge('R-K', 'R', 'K', 'covers', scope=scope)], unavailable=[])
    inputs = dict(graph=graph, requirements=[dict(requirement_id='R', weight=1)], questions=[], local_day='2026-12-02')
    if ready:
        graph['entities'].append(node('q', 'resume_question' if scope != 'public' else 'question', scope=scope))
        graph['relations'].append(edge('q-K', 'q', 'K', 'covers', scope=scope))
        inputs['questions'] = [dict(id='q', entity_id='q', kind=graph['entities'][-1]['kind'], scope=scope,
            evidence=dict(state='ready_by_question_rule', score=70, rating_days=3))]
    before = plan(**inputs)
    graph['entities'].append(node('P', 'project', scope=scope))
    annotation = edge('P-K', 'P', 'K', 'covers', scope=scope, usable=usable,
                      reasons=[] if usable else ['SOURCE_STALE'])
    graph['relations' if usable else 'unavailable'].append(annotation)
    graph['relations'].append(edge('P-X', 'P', 'X', 'covers', scope=scope))
    frozen = deepcopy(inputs)
    result = plan(**inputs)
    assert inputs == frozen
    assert without_dag(result) == without_dag(before)
    assert result['outside_goal_ids'] == ['X']  # Project cannot seed or weight X.
    assert {e['id'] for e in result['reason_dag']['relations']} == {e['id'] for e in before['reason_dag']['relations']} | {'P-K'}
    assert next(e for e in result['reason_dag']['relations'] if e['id']=='P-K') == annotation
    assert next(n for n in result['reason_dag']['nodes'] if n['id']=='P') == graph['entities'][-1]


@pytest.mark.parametrize('action', ['assert', 'withdraw'])
def test_project_original_merge_endpoint_and_withdrawal_are_not_rewritten(action):
    graph = dict(entities=[node('K'), node('Alias', merge_to='K'), node('R', 'requirement'), node('P', 'project')],
        relations=[edge('R-K', 'R', 'K', 'covers')], retained_withdrawn=[])
    original = edge('P-Alias', 'P', 'Alias', 'covers', action=action)
    graph['retained_withdrawn' if action=='withdraw' else 'relations'].append(original)
    result = plan(graph, [dict(requirement_id='R',weight=2)], [], local_day='2026-12-02')
    assert result['path_ids'] == ['K'] and result['steps'][0]['blocked_by'] == []
    assert result['steps'][0]['evidence']['state'] == 'unknown' and result['steps'][0]['question'] is None
    assert next(e for e in result['reason_dag']['relations'] if e['id']=='P-Alias') == original
    assert {'P','Alias','K'} <= {n['id'] for n in result['reason_dag']['nodes']}
    assert next(n for n in result['reason_dag']['nodes'] if n['id']=='Alias')['revision']['payload']['merge_to'] == 'K'


def seed_project_context(db, scope='public', mode='current'):
    concept=entity(db, '项目相关知识（合成）', scope=scope)
    required=entity(db, '项目背景目标要求（合成）', 'requirement', scope=scope)
    if scope=='public':
        with Session(db) as s: source_id=s.scalar(select(Question.id).where(Question.active))
        sources=[dict(kind='catalog_question',question_uid=source_id)]
    else:
        source_id='fixture-private-question-a'
        sources=[dict(kind='resume_question_current',resume_id=scope[7:],resume_question_id=source_id,field='answer')]
    project=entity(db, '可定位来源的合成项目', 'project', scope=scope, sources=sources)
    for item in (concept,project): accept(db,item,scope=scope)
    reviewed=accept(db,required,scope=scope)
    annotation=relation(db,project,concept,'covers',scope=scope)
    for item in (annotation, relation(db,required,concept,'covers',scope=scope)):
        accept(db,item,'relation',scope=scope)
    release=publish(db,scope)
    if mode=='withdrawn':
        annotation=rebind(db,annotation,'withdraw');accept(db,annotation,'relation',scope=scope)
        release=publish(db,scope)
    if mode=='inactive':
        project=revise(db,project,active=False);accept(db,project,scope=scope);release=publish(db,scope)
    with Session(db) as s: graph=knowledge.graph(s,scope)
    goal,command=create(db,draft_for(release,[requirement_ref(required,reviewed)],scope,graph['public_base_release_id']),scope)
    if mode=='stale':
        with writing(db) as s:
            if scope=='public':s.get(Question,source_id).active=False
            else:s.get(ResumeQuestion,source_id).answer='来源已经编辑（合成失效）'
    return dict(goal=goal,project=project,edge=annotation,knowledge=concept,source_id=source_id,command=command)


@pytest.mark.parametrize('scope',['public','resume:fixture-resume-a'])
@pytest.mark.parametrize('mode',['current','stale','withdrawn','inactive'])
def test_published_project_api_identity_sources_states_and_read_only(resumes,monkeypatch,tmp_path,scope,mode):
    db,_=resumes
    fixture=seed_project_context(db,scope,mode)
    goal=fixture['goal'];monkeypatch.setattr(path_service,'now',lambda:AT)
    before=all_rows(db)
    with TestClient(create_app(db)) as client:
        response=client.post('/api/learning-path/compute',json=dict(scope=scope,goal_id=goal['id'],goal_revision_id=goal['current_revision']['id']))
    assert response.status_code==200,response.text
    result=response.json()
    assert all_rows(db)==before
    (tmp_path/'api-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    original=next(e for e in result['reason_dag']['relations'] if e['id']==fixture['edge']['id'])
    project=next(n for n in result['reason_dag']['nodes'] if n['id']==fixture['project']['id'])
    assert original['revision']['id']==fixture['edge']['revision']['id']
    assert original['review']['actor_kind']==project['review']['actor_kind']=='test_simulation'
    assert project['revision']==fixture['project']['revision'] and project['revision']['payload']['sources']
    assert result['path_ids']==[fixture['knowledge']['id']]
    step=result['steps'][0]
    assert step['evidence']['state']=='unknown' and step['evidence']['coverage']['total']==0
    assert step['weight']==2 and step['blocked_by']==[] and step['question'] is None and not step['can_open']
    if mode in ('stale','inactive'):
        assert original['usable'] is False and original['reasons']
        assert ('KNOWLEDGE_INACTIVE' if mode=='inactive' else 'QUESTION_RETIRED' if scope=='public' else 'SOURCE_STALE') in original['reasons']
    elif mode=='withdrawn':assert original['revision']['payload']['action']=='withdraw'
    else:assert original['usable'] is True


def test_project_candidates_other_owner_and_old_public_base_never_leak(resumes,monkeypatch):
    db,_=resumes
    public=seed_project_context(db)
    private=seed_project_context(db,'resume:fixture-resume-a')
    # A new candidate must not replace the published project name or sources.
    candidate=revise(db,private['project'],name='未发布项目候选哨兵')
    foreign=entity(db,'其他owner项目哨兵','project',scope='resume:fixture-resume-b')
    foreign_k=entity(db,'其他owner知识','knowledge',scope='resume:fixture-resume-b')
    for item in (foreign,foreign_k):accept(db,item,scope='resume:fixture-resume-b')
    accept(db,relation(db,foreign,foreign_k,'covers',scope='resume:fixture-resume-b'),'relation',scope='resume:fixture-resume-b')
    publish(db,'resume:fixture-resume-b')
    monkeypatch.setattr(path_service,'now',lambda:AT)
    def compute(f):
        g=f['goal'];return path_service.compute(db,dict(scope=g['scope'],goal_id=g['id'],goal_revision_id=g['current_revision']['id']))
    before=all_rows(db)
    result=compute(private)
    encoded=json.dumps(result,ensure_ascii=False)
    assert '未发布项目候选哨兵' not in encoded and candidate['revision']['id'] not in encoded
    assert '其他owner项目哨兵' not in encoded and foreign['id'] not in encoded
    assert private['project']['id'] not in json.dumps(compute(public))
    assert all_rows(db)==before
    # Changed public head must fail rather than silently exposing its projects.
    publish(db)
    with pytest.raises(PathError,match='PUBLIC_BASE_STALE'):compute(private)


def test_published_merge_preserves_original_relation_and_canonical_target(resumes,monkeypatch):
    db,_=resumes
    fixture=seed_project_context(db)
    alias=entity(db,'合并前知识名')
    alias=revise(db,alias,merge_to=fixture['knowledge']['id']);accept(db,alias)
    withdrawn=rebind(db,fixture['edge'],'withdraw');accept(db,withdrawn,'relation')
    annotation=relation(db,fixture['project'],alias,'covers');review=accept(db,annotation,'relation')
    release=publish(db)
    draft=deepcopy(fixture['goal']['current_revision']['payload']);draft['graph_release_id']=release['release_id']
    goal,_=create(db,draft)
    monkeypatch.setattr(path_service,'now',lambda:AT)
    before=all_rows(db)
    result=path_service.compute(db,dict(scope='public',goal_id=goal['id'],goal_revision_id=goal['current_revision']['id']))
    assert all_rows(db)==before
    edge_view=next(e for e in result['reason_dag']['relations'] if e['id']==annotation['id'])
    assert edge_view['to_id']==alias['id'] and edge_view['canonical_to']==fixture['knowledge']['id']
    assert edge_view['revision']==annotation['revision'] and edge_view['review']['id']==review['id']
    assert next(n for n in result['reason_dag']['nodes'] if n['id']==alias['id'])['revision']==alias['revision']
    assert next(e for e in result['reason_dag']['relations'] if e['id']==withdrawn['id'])['revision']['payload']['action']=='withdraw'
    assert result['steps'][0]['evidence']['coverage']['total']==0 and result['steps'][0]['weight']==2


def test_private_context_uses_only_its_pinned_authorized_public_projects(resumes,monkeypatch):
    db,_=resumes
    public=seed_project_context(db)
    scope='resume:fixture-resume-a'
    required=entity(db,'绑定公开知识的私有要求','requirement',scope=scope);review=accept(db,required,scope=scope)
    accept(db,relation(db,required,public['knowledge'],'covers',scope=scope),'relation',scope=scope)
    release=publish(db,scope)
    with Session(db) as s: graph=knowledge.graph(s,scope)
    goal,_=create(db,draft_for(release,[requirement_ref(required,review)],scope,graph['public_base_release_id']),scope)
    # Same public target, different owner: privacy is not incidental relevance.
    other='resume:fixture-resume-b'
    foreign=entity(db,'其他简历同终点项目哨兵','project',scope=other);accept(db,foreign,scope=other)
    accept(db,relation(db,foreign,public['knowledge'],'covers',scope=other),'relation',scope=other);publish(db,other)
    candidate=revise(db,public['project'],name='未发布的公共项目候选哨兵')
    monkeypatch.setattr(path_service,'now',lambda:AT)
    request=dict(scope=scope,goal_id=goal['id'],goal_revision_id=goal['current_revision']['id'])
    before=all_rows(db);result=path_service.compute(db,request)
    assert all_rows(db)==before
    projects=[n for n in result['reason_dag']['nodes'] if n['kind']=='project']
    assert len(projects)==1 and projects[0]['id']==public['project']['id']
    assert projects[0]['revision']==public['project']['revision']
    assert candidate['revision']['id'] not in json.dumps(result) and foreign['id'] not in json.dumps(result)
    publish(db)
    with pytest.raises(PathError,match='PUBLIC_BASE_STALE'):path_service.compute(db,request)
