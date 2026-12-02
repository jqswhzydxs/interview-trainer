"""Fictional 2B Chrome data, exclusively in an explicit fresh execution copy."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import os
import sys

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP/'tests'))


def main():
    root = Path(sys.argv[1]).resolve()
    assert root.is_relative_to(APP/'artifacts/2b-implementation') and not root.exists()
    root.mkdir(parents=True)
    assert os.environ['KNOWLEDGE_TEST_MODE'] == '1'
    assert Path(os.environ['IMAGE_ROOT']).resolve().is_relative_to(root)
    assert os.environ['DATABASE_URL'] == 'sqlite:///'+(root/'study.db').as_posix()
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from fastapi.testclient import TestClient
    from pytest import MonkeyPatch
    from backend.db import make_engine, writing
    from backend.main import create_app
    from backend.catalog.models import Question
    from backend.resume.models import ResumeDocument
    from backend.review import online
    from backend.review.offline_calendar import singapore_zone
    from backend.knowledge import goals, path_service
    from importer.build import publish as publish_catalog
    from test_knowledge import entity, accept, relation, publish
    from test_knowledge_lifecycle import question_row
    from test_learning_path_snapshot import draft_for, requirement_ref
    from test_review_online import switch, state, body
    command.upgrade(Config(str(APP/'alembic.ini')), '0011')
    db = make_engine(os.environ['DATABASE_URL'])
    with writing(db) as session:
        publish_catalog(session)
    with Session(db) as session:
        rows = list(session.scalars(select(Question).where(Question.active).order_by(Question.id)))[:3]
        qrefs = [(r.id, r.title) for r in rows]
    assert len(qrefs) == 3
    concepts, qnodes = [], []
    for label, (identity, title) in zip(('A基础（合成）', 'B桥接（合成）', 'C目标（合成）'), qrefs):
        concept = entity(db, label); q = entity(db, title, 'question', external_id=identity, sources=[])
        for item in (concept, q): accept(db, item)
        accept(db, relation(db, q, concept, 'covers'), 'relation')
        concepts.append(concept); qnodes.append(q)
    required = entity(db, '浏览器合成岗位要求', 'requirement'); review = accept(db, required)
    for left, right in zip(concepts, concepts[1:]):
        accept(db, relation(db, left, right), 'relation')
    accept(db, relation(db, required, concepts[2], 'covers'), 'relation')
    release = publish(db)
    draft = draft_for(release, [requirement_ref(required, review)])
    draft['display_role'] = 'Chrome公开合成目标'
    instant = datetime.now(timezone.utc)
    # Historical feedback below is deliberately simulated setup, never claimed
    # to have been submitted by the user. Chrome submits today's new A rating.
    with TestClient(create_app(db)) as client:
        switch(client)
        for i, days in ((0, (2, 1)), (1, (2, 1, 0))):
            for delta in days:
                at = (instant-timedelta(days=delta, seconds=10)).isoformat()
                with MonkeyPatch.context() as patch:
                    patch.setattr(online, 'now', lambda at=at: at)
                    result = client.post('/api/review/'+qrefs[i][0]+'/ratings', json=body(state(client, qrefs[i][0]), 3))
                    result.raise_for_status()
        result = client.post('/api/learning/'+qrefs[2][0]+'/progress', json=dict(action='weak'))
        result.raise_for_status()
    def goal(scope, draft):
        with Session(db) as session: p = goals.preview(session, scope, draft)
        with writing(db) as session:
            return goals.confirm(session, 'create', dict(scope=scope, request_key=p['request_key'], preview=p['preview'],
                confirmed=True, reviewer_label='Chrome工程模拟，非真人标签'))
    public_goal = goal('public', draft)
    # Two entirely fictional owners; only owner A's question belongs to its path.
    with writing(db) as session:
        for owner in ('browser-owner-a', 'browser-owner-b'):
            session.add(ResumeDocument(id=owner, display_name=owner, filename='synthetic.md', content='合成浏览器样本',
                sha256='b'*64, status='completed', progress=100, created_at=instant.isoformat(), updated_at=instant.isoformat(),
                analysis_version=1, prompt_version='synthetic', provider='none', model='none'))
        session.flush()
        session.add(question_row('browser-owner-a', 'browser-private-a', title='A范围合成私有题'))
        session.add(question_row('browser-owner-b', 'browser-private-b', title='B范围隔离哨兵题'))
    scope = 'resume:browser-owner-a'
    pk = entity(db, '私有知识（合成）', scope=scope)
    pq = entity(db, 'A范围合成私有题', 'resume_question', scope=scope, external_id='browser-private-a', sources=[])
    pr = entity(db, '私有学习要求（合成）', 'requirement', scope=scope)
    for item in (pk, pq): accept(db, item, scope=scope)
    prv = accept(db, pr, scope=scope)
    for item in (pr, pq): accept(db, relation(db, item, pk, 'covers', scope=scope), 'relation', scope=scope)
    private_release = publish(db, scope)
    private_draft = draft_for(private_release, [requirement_ref(pr, prv)], scope, release['release_id'])
    private_draft['display_role'] = 'Chrome私有合成目标'
    private_goal = goal(scope, private_draft)
    result = path_service.compute(db, dict(scope='public', goal_id=public_goal['id'],
        goal_revision_id=public_goal['current_revision']['id'], page_size=1))
    assert result['full_path_ids'] == [concepts[0]['id'], concepts[2]['id']]
    assert result['steps'][0]['evidence']['state'] == 'unknown'
    data = dict(schema_head='0011', nature='test_simulation only; all prerequisite semantics synthetic',
        day=instant.astimezone(singapore_zone()).date().isoformat(), public_goal=public_goal, private_goal=private_goal,
        requirement_id=required['id'], knowledge_ids=[r['id'] for r in concepts], public_question_ids=[q[0] for q in qrefs],
        private_question_id='browser-private-a', other_owner_question_id='browser-private-b')
    (root/'prepared.json').write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    db.dispose()
    print('ISOLATED_2B_BROWSER_READY', root)


if __name__ == '__main__': main()
