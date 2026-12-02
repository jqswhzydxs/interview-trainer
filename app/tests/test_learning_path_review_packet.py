"""Produce the first six reviewable explanation chains on isolated fixtures.

The output is a pending review packet, not a human label or a production release.
"""
from copy import deepcopy
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import writing
from backend.catalog.models import Question
from backend.review.registry import profiles
from backend.knowledge.mastery import question_evidence
from backend.knowledge.path_snapshot import read_snapshot, calculate
from backend.knowledge.path import plan
from backend.knowledge.rules import digest
from test_knowledge import entity, accept, publish, relation
from test_knowledge_lifecycle import resumes
from test_learning_path_snapshot import draft_for, requirement_ref
from path_fixtures import pure_fixture


def test_emit_pending_six_chain_review_packet(resumes, monkeypatch, tmp_path):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')
    db, _ = resumes
    app = Path(__file__).resolve().parents[1]
    requirements_path = app / 'docs/2b-custom-role-requirements-v1.json'
    accepted_path = app / 'docs/2b-custom-role-requirements-acceptance-v1.json'
    requirements = json.loads(requirements_path.read_text(encoding='utf-8'))
    accepted = json.loads(accepted_path.read_text(encoding='utf-8'))
    assert sha256(requirements_path.read_bytes()).hexdigest() == accepted['frozen_inputs'][
        'app/docs/2b-custom-role-requirements-v1.json']
    material = next(r for r in requirements['requirements'] if r['id'] == 'R03')
    missing = next(r for r in requirements['requirements'] if r['id'] == 'R02')
    with Session(db) as session:
        q = session.scalar(select(Question).where(Question.title == '什么是事务？'))
        qid, title = q.id, q.title
    question = entity(db, title, 'question', external_id=qid, sources=[])
    concept = entity(db, '事务的整组提交与回滚', sources=[dict(kind='manual',
        reference='examples/notes/示例题库.md:3-5', text='事务把一组数据库操作作为一个整体提交或回滚。')])
    req = entity(db, material['title'], 'requirement', sources=[dict(kind='manual',
        reference='app/docs/2b-custom-role-requirements-v1.json#/requirements/2', text=material['text'])])
    missing_req = entity(db, missing['title'], 'requirement', sources=[dict(kind='manual',
        reference='app/docs/2b-custom-role-requirements-v1.json#/requirements/1', text=missing['text'])])
    reviews = {}
    for item in (question, concept, req, missing_req):
        reviews[item['id']] = accept(db, item)
    for a, b in ((question, concept), (req, concept)):
        accept(db, relation(db, a, b, 'covers'), 'relation')
    release = publish(db)
    draft = draft_for(release, [requirement_ref(req, reviews[req['id']])])
    draft['display_role'] = '应届/初级AI应用开发：R03公开解释样本'
    draft['provenance'].update(source_nature='self_authored', reference=requirements['dataset_id'],
        source_sha256=sha256(requirements_path.read_bytes()).hexdigest())
    normal = read_snapshot(db, 'public', draft, at='2026-12-01T04:00:00Z')
    cases = []
    def add(ident, title_text, explanation, snapshot, output, *, nature, sources):
        cases.append(dict(id=ident, title=title_text, explanation=explanation, nature=nature,
            exact_input=snapshot, input_sha256=digest(snapshot), output=output, output_sha256=digest(output),
            sources=sources, rule_refs=dict(evidence='path-evidence-v1-proposed',
                path='learning-path-v2-proposed'),
            publication='engineering test_simulation only; never promoted to real target',
            human_review=dict(status='pending_human_review', reviewer=None, raw_reply=None,
                reviewed_at=None, decision=None, dimensions={}, golden_label=False)))
    add('H01', '公共题及岗位相关原因',
        'R03要求解释事务；候选covers指向整组提交/回滚，再由公开合成题提供练习入口。当前无评分，'
        '结论unknown；fixed可诊断/打卡，不能新增四级评分或保证自动ready。', normal, calculate(normal),
        nature='R03文本已获D-022接受；本次精确实体/关系/发布为隔离模拟，语义待审',
        sources=['app/docs/2b-custom-role-requirements-v1.json#/requirements/2', 'examples/notes/示例题库.md:3-5'])
    bridge = pure_fixture('G203')
    add('H02', '多个前置、共享祖先及ready桥接',
        '仅在明确给定的合成图前提下：A→B→D和A→C→E，B/C ready、A unknown、D/E weak。'
        '完整序列A,B,D,C,E；待学A,D,E；D/E均被A阻断。原因DAG保留原边，不补造A→D/E事实。'
        '此样本只审解释逻辑；公开三题未提供真实先修来源，因此不会把这些合成先修发布为真实岗位关系。',
        bridge, plan(**bridge), nature='纯合成图与上游离散状态；不是用户学习、真实知识先修或数据库发布',
        sources=['app/docs/2b-path-scenarios-v2.json#/candidate_graph_fixtures/G203'])
    conflict = deepcopy(normal)
    events = []
    for offset, rating in enumerate((1, 3, 3)):
        day = (date(2026, 12, 1) - timedelta(days=offset)).isoformat()
        events.append(dict(event_id=f'fixture:H03:{offset}', sequence=offset+1, question_id=qid,
            event_type='rating', rating=rating, local_day=day, occurred_at=day+'T03:00:00Z',
            recorded_at=day+'T03:00:00Z', timezone='Asia/Singapore', time_precision='instant',
            source='explicit-synthetic-review-packet', profile_id=profiles()['fsrs']['id'],
            bank_version_id=normal['questions'][0]['version'], question_version_id=None,
            request_key=None, retracts_event_id=None, prior_status=''))
    conflict['learning'].update(events=events, sequence_cutoff=3,
                               mastery=[dict(uid=qid, viewed=True, status='mastered')])
    conflict['review']['events'] = [{k: v for k, v in e.items() if k != 'sequence'} for e in events]
    conflict['review']['profiles'] = list(profiles().values())
    conflict['learning']['profiles'] = list(profiles().values())
    conflict['review']['mastery'] = deepcopy(conflict['learning']['mastery'])
    for q in conflict['questions']:
        q['evidence'] = question_evidence(q, conflict['learning'])
    conflict['events_hash'] = digest(events); conflict['sequence_cutoff'] = 3
    add('H03', '显式掌握与近期评分冲突',
        '合成mastered与三日Again/Good/Good并存，分子210/分母7=30，判conflict并保留双方。'
        '不是对用户能力的真实判断，不改标记或评分；诊断动作也不承诺fixed能补新评分。',
        conflict, calculate(conflict), nature='实际隔离图叠加明确合成反馈/标记；未写入学习事实',
        sources=['app/docs/2b-learning-path-proposal.md#5.2', 'examples/notes/示例题库.md:3-5'])
    no_map_draft = draft_for(release, [requirement_ref(missing_req, reviews[missing_req['id']])])
    no_map = read_snapshot(db, 'public', no_map_draft, at='2026-12-01T04:00:00Z')
    add('H04', '无映射缺口', 'R02已确认文本在本图没有已审核covers；返回partial和UNMAPPED_REQUIREMENT，'
        '不从HTTP名称或目录补边，不把空路径称为已掌握。下一步是补来源并审核映射。', no_map, calculate(no_map),
        nature='已接受R02文本的隔离版本；缺映射是真实工程输入缺口',
        sources=['app/docs/2b-custom-role-requirements-v1.json#/requirements/1'])
    with writing(db) as session:
        current = session.get(Question, qid); current.active = False; current.state = 'retired'
    stale = read_snapshot(db, 'public', draft, at='2026-12-01T04:00:00Z')
    add('H05', '来源退役保留覆盖缺口', '仅在隔离副本停用公共题。原审核/发布保留，但练习及正向证据不可用；'
        '知识为unknown/COVERAGE_INCOMPLETE，步骤study_gap，不因排除题目便判ready。', stale, calculate(stale),
        nature='隔离合成目录的实际退役操作及来源读取；不操作正式数据',
        sources=['examples/notes/示例题库.md:3-5', 'app/docs/2b-learning-path-proposal.md#7'])
    scope = 'resume:fixture-resume-a'
    private_q = entity(db, '什么是幂等性？', 'resume_question', scope=scope,
                       external_id='fixture-private-question-a', sources=[])
    private_k = entity(db, '合成私有项目中的幂等说明', scope=scope)
    private_r = entity(db, '合成私有样本要求', 'requirement', scope=scope)
    for item in (private_q, private_k, private_r):
        reviews[item['id']] = accept(db, item, scope=scope)
    for a, b in ((private_q, private_k), (private_r, private_k)):
        accept(db, relation(db, a, b, 'covers', scope=scope), 'relation', scope=scope)
    private_release = publish(db, scope)
    private_draft = draft_for(private_release, [requirement_ref(private_r, reviews[private_r['id']])],
                              scope, release['release_id'])
    private = read_snapshot(db, scope, private_draft, at='2026-12-01T04:00:00Z')
    add('H06', '合成私有范围及只读限制', '仅使用fixture-resume-a的虚构题目和私有图，并固定公共基础版本。'
        '私有题无独立评分：unknown、read_only_gap，可打开但不可当作先修可执行，也不能评分。'
        '阅读/公共原题反馈不授予私有掌握；另一个合成owner的私有题不出现。', private, calculate(private),
        nature='全部私有文本及owner均为公开工程合成；不改变用户已选公共业务目标',
        sources=['app/tests/test_knowledge_lifecycle.py#question_row', 'app/docs/2b-learning-path-proposal.md#5.4'])
    assert cases[2]['output']['steps'][0]['evidence']['state'] == 'conflict'
    assert cases[3]['output']['unmapped_requirements']
    assert cases[4]['output']['steps'][0]['action'] == 'study_gap'
    assert cases[5]['output']['steps'][0]['action'] == 'read_only_gap'
    assert not any(n['scope'] == 'resume:fixture-resume-b' for n in cases[5]['output']['reason_dag']['nodes'])
    payload = dict(format='2b-human-explanation-review-packet-v1', version=1,
        authority='D-022', reviewer=None, actual_human_labels=[],
        scope='first six source-backed explanation chains; no production publication approval',
        requirement_acceptance_reference='app/docs/2b-custom-role-requirements-acceptance-v1.json',
        input_files_sha256={p.relative_to(app).as_posix(): sha256(p.read_bytes()).hexdigest() for p in (
            requirements_path, accepted_path, app/'docs/2b-path-scenarios-v2.json', app/'docs/2b-learning-path-proposal.md')},
        cases=cases)
    (tmp_path/'review-packet.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
