"""D-016 counterexamples preserved as positive contracts; public/synthetic isolated DBs."""
from pathlib import Path
import sys
APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / 'tests'))
from conftest import frozen_registered_notes, public_baseline, public_engine
from copy import deepcopy
from contextlib import closing
import hashlib
import json
import sqlite3
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.db import writing, make_engine
from backend.catalog.models import BankVersion, Question, QuestionSource, SourceDocument
from backend.knowledge import service as k
from backend.knowledge.provenance import capture, observe
from backend.knowledge.rules import digest
from backend.knowledge.models import Entity, Relation
from backend.knowledge.structure import validate_structure
from backend.images.full_backup import export_full, restore_full
from backend.review.restore import confirm as restore_confirm, status
from test_knowledge_lifecycle import resumes, entity, review, edge, publish, graph
from test_knowledge_backup import service as image_service, tampered_archive
from test_sync import sync_app, scan as sync_scan, publish as sync_publish


@pytest.fixture(autouse=True)
def simulated(monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')


def public_identity(db):
    with Session(db) as s:
        return s.scalar(select(Question.id).where(Question.active).order_by(Question.id))


def question_relation(db):
    q = entity(db, 'public question', kind='question', external_id=public_identity(db), sources=[])
    c = entity(db, 'public concept')
    review(db, q); review(db, c)
    relation = edge(db, q, c)
    review(db, relation, 'relation'); publish(db)
    return q, relation


def advance_catalog_version(db, identity):
    """Mirror sync's append-new-version/preserve-history source storage."""
    with writing(db) as s:
        q = s.get(Question, identity)
        prior = s.scalar(select(QuestionSource).where(QuestionSource.question_id == identity,
                        QuestionSource.version_id == q.version_id).order_by(QuestionSource.id))
        doc = s.get(SourceDocument, prior.document_id)
        new_raw = '## ' + q.title + '\n\nSynthetic changed answer B; the title and stable UID stay identical.\n'
        version = 'coord-version-2'
        s.add(BankVersion(id=version, created_at='2026-12-01T00:00:00Z', report={}))
        s.flush()
        s.add(SourceDocument(id='coord-document-v2', path=doc.path, content_hash=hashlib.sha256(new_raw.encode()).hexdigest(),
                             version_id=version, document_uid=doc.document_uid))
        s.flush()
        values = {c.name: getattr(prior, c.name) for c in QuestionSource.__table__.columns if c.name != 'id'}
        values.update(document_id='coord-document-v2', version_id=version, markdown=new_raw, raw_markdown=new_raw,
                      content_hash=hashlib.sha256(new_raw.encode()).hexdigest(), verification='current_source', unlocated=False)
        newer = QuestionSource(**values)
        s.add(newer); s.flush()
        q.version_id, q.primary_source = version, newer.id
        q.content_fingerprint = hashlib.sha256(new_raw.encode()).hexdigest()
        return dict(question_uid=identity, old_source_id=prior.id, old_version=prior.version_id,
                    new_source_id=newer.id, new_version=version, old_text=prior.raw_markdown, new_text=new_raw)


def test_answer_only_version_update_invalidates_old_knowledge(public_engine, tmp_path):
    q, relation = question_relation(public_engine)
    versions = advance_catalog_version(public_engine, q['external_id'])
    actual = graph(public_engine)
    with Session(public_engine) as s:
        observation = observe(s, q['revision']['payload']['sources'][0])
    save(tmp_path/'observed.json', dict(versions=versions, observation=observation, graph=actual, relation_id=relation['id']))
    assert actual['relations'] == [], 'Old V1 answer must not remain currently usable after V2 changed its answer'


def test_new_capture_selects_current_version_source(public_engine, tmp_path):
    identity = public_identity(public_engine)
    versions = advance_catalog_version(public_engine, identity)
    q = entity(public_engine, 'new current question', kind='question', external_id=identity, sources=[])
    actual = q['revision']['payload']['sources'][0]
    save(tmp_path/'observed.json', dict(versions=versions, captured=actual))
    assert actual['source_id'] == versions['new_source_id'], 'New capture must select the active question version source'
    assert actual['text'] == versions['new_text']


def test_real_sync_answer_publish_invalidates_old_relation(sync_app, tmp_path):
    env = sync_app
    db, identity = env['db'], env['uid']
    q = entity(db, 'real sync question', kind='question', external_id=identity, sources=[])
    c = entity(db, 'real sync concept')
    review(db, q); review(db, c)
    relation = edge(db, q, c); review(db, relation, 'relation'); publish(db)
    before = graph(db)
    text = env['file'].read_text(encoding='utf-8')
    assert '事务保持一致性。' in text
    env['file'].write_text(text.replace('事务保持一致性。', '事务答案已更新为新内容B。'), encoding='utf-8')
    run = sync_scan(env)
    result = sync_publish(env, run)
    actual = graph(db)
    with Session(db) as s:
        current = s.get(Question, identity)
        captured = capture(s, 'public', dict(kind='catalog_question', question_uid=identity))
        sources = [dict(id=row.id, version=row.version_id, verification=row.verification, text=row.raw_markdown)
                   for row in s.scalars(select(QuestionSource).where(QuestionSource.question_id==identity))]
        version = current.version_id
    save(tmp_path/'observed.json', dict(sync_scan=run, publish=result, before=before, after=actual,
        current_version=version, sources=sources, new_capture=captured, old_relation_id=relation['id']))
    assert actual['relations'] == [], 'Actual sync answer publication must invalidate V1 knowledge evidence'


def test_forged_location_is_not_current_authority(public_engine, tmp_path):
    with Session(public_engine) as s:
        source = capture(s, 'public', dict(kind='catalog_question', question_uid=public_identity(public_engine)))
    forged = deepcopy(source)
    forged.update(path='nonexistent-coordinator-forged.md', start_line=999, end_line=1000,
                  document_hash='f'*64, source_id=987654321, question_version='not-a-real-version')
    forged['snapshot_hash'] = digest({k:v for k,v in forged.items() if k != 'snapshot_hash'})
    rejected = None
    try:
        node = entity(public_engine, 'forged metadata', sources=[forged])
        review(public_engine, node); publish(public_engine)
        actual = graph(public_engine)
        with Session(public_engine) as s:
            observation = observe(s, forged)
    except ValueError as error:
        rejected = str(error); actual = None; observation = None
    save(tmp_path/'observed.json', dict(original=source, forged=forged, rejection=rejected, observation=observation, graph=actual))
    assert rejected is not None or observation['state'] != 'current', 'Forged path/lines/source/version must never be presented as current verified source'


def mutate_relation(path, statement):
    with closing(sqlite3.connect(path)) as conn:
        declared_head = conn.execute('SELECT version_num FROM alembic_version').fetchone()[0]
        triggers = conn.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name='knowledge_relations'").fetchall()
        for name, _ in triggers:
            conn.execute('DROP TRIGGER "'+name+'"')
        conn.execute(statement)
        for _, sql in triggers:
            conn.execute(sql)
        conn.commit()
        if declared_head == '0010':
            assert validate_structure(conn) == '0010'
        else:
            assert declared_head == '0011' and validate_structure(conn) == '0011'
        assert conn.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def supported_2a_head(db, head, monkeypatch):
    """Exercise original 0010 contracts AND the additive current schema."""
    if head == '0010':
        from alembic import command
        from alembic.config import Config
        monkeypatch.setenv('DATABASE_URL', str(db.url))
        command.downgrade(Config(str(APP/'alembic.ini')), '0010')
    with db.connect() as connection:
        assert validate_structure(connection) == head


@pytest.mark.parametrize('schema_head', ['0010', '0011'])
@pytest.mark.parametrize('entrypoint', ['export', 'restore', 'confirm'])
def test_unreviewed_relation_type_change_is_rejected(public_engine, tmp_path, entrypoint, schema_head, monkeypatch):
    supported_2a_head(public_engine, schema_head, monkeypatch)
    a, b = entity(public_engine, 'type A'), entity(public_engine, 'type B')
    review(public_engine, a); review(public_engine, b)
    relation = edge(public_engine, a, b, 'related_to')
    review(public_engine, relation, 'relation'); publish(public_engine)
    source = image_service(Path(public_engine.url.database), tmp_path/'source-images')
    statement = "UPDATE knowledge_relations SET type='prerequisite'"
    accepted = False; rejection = None; target = None
    try:
        if entrypoint == 'export':
            mutate_relation(Path(public_engine.url.database), statement)
            archive = export_full(source, tmp_path/'unexpected-accepted.zip')
            accepted = archive.exists()
        else:
            archive = export_full(source, tmp_path/'valid.zip')
            if entrypoint == 'restore':
                archive = tampered_archive(archive, tmp_path/'tampered.zip', tmp_path/'tampered.db',
                                          lambda p: mutate_relation(p, statement))
            restored, _ = restore_full(archive, tmp_path/'restored')
            if entrypoint == 'confirm':
                mutate_relation(restored, statement)
                target = make_engine('sqlite:///'+restored.as_posix())
                with writing(target) as s:
                    marker = status(s)
                    response = restore_confirm(s, dict(request_key='coord-type-change',
                        restore_id=marker['restore_id'], archive_sha256=marker['archive_sha256']))
                accepted = response['status'] == 'confirmed'
            else:
                accepted = restored.is_file()
    except ValueError as error:
        rejection = str(error)
    finally:
        source.engine.dispose()
        if target is not None:
            target.dispose()
    save(tmp_path/'observed.json', dict(entrypoint=entrypoint, accepted=accepted, rejection=rejection,
        original_relation=relation, mutation=statement, original_hashes_were_not_changed=True))
    assert not accepted, 'An accepted related_to must not silently become an unreviewed prerequisite at '+entrypoint


def test_restore_confirm_key_remains_idempotent_after_knowledge_command(public_engine, tmp_path):
    source = image_service(Path(public_engine.url.database), tmp_path/'source-images')
    archive = export_full(source, tmp_path/'valid.zip')
    restored, _ = restore_full(archive, tmp_path/'restored')
    source.engine.dispose()
    target = make_engine('sqlite:///'+restored.as_posix())
    try:
        with writing(target) as s:
            marker = status(s)
            body = dict(request_key='coord-original-restore-key', restore_id=marker['restore_id'], archive_sha256=marker['archive_sha256'])
            first = restore_confirm(s, body)
        command_rejected = None
        try:
            with writing(target) as s:
                created = k.create_entity(s, dict(scope='public', request_key=body['request_key'], kind='knowledge',
                    payload=dict(name='collision concept', domain='coord', aliases=[], sources=[dict(kind='manual',reference='coord',text='explicit synthetic')]),
                    prepared_by_kind='test'))
        except ValueError as error:
            command_rejected = str(error); created = None
        retry_error = None; retry = None
        try:
            with writing(target) as s:
                retry = restore_confirm(s, body)
        except ValueError as error:
            retry_error = str(error)
        save(tmp_path/'observed.json', dict(first=first, knowledge_command_rejected=command_rejected,
             created=created, restore_retry=retry, retry_error=retry_error))
        assert retry_error is None and retry['replayed'] is True, 'An unrelated knowledge command must not break the original restore-confirm retry'
        assert command_rejected == 'REQUEST_CONFLICT' and created is None
    finally:
        target.dispose()


@pytest.mark.parametrize('field,value', [
    ('path', 'forged.md'), ('start_line', 1), ('end_line', 1000),
    ('document_hash', 'f'*64), ('source_id', 987654321),
    ('question_version', 'invented-version'), ('document_id', 'invented-document'),
    ('document_uid', 'invented-uid'), ('title', 'invented title'),
    ('verification', 'current_source_forged'), ('text', 'invented excerpt'),
    ('content_hash', 'e'*64),
])
def test_expanded_catalog_each_authority_field(public_engine, field, value):
    with Session(public_engine) as s:
        original = capture(s, 'public', dict(kind='catalog_question', question_uid=public_identity(public_engine)))
        assert capture(s, 'public', original) == original
    forged = deepcopy(original); forged[field] = value
    # Even all client-calculable hashes being internally consistent is insufficient.
    forged['current_fingerprint'] = digest(dict(title=forged['title'], markdown=forged['markdown'],
        raw=forged['text'], content_hash=forged['content_hash'], document_uid=forged['document_uid']))
    forged['snapshot_hash'] = digest({k:v for k,v in forged.items() if k != 'snapshot_hash'})
    with Session(public_engine) as s:
        with pytest.raises(ValueError, match='SOURCE_AUTHORITY_MISMATCH'):
            capture(s, 'public', forged)
        assert observe(s, forged)['state'] == 'SOURCE_STALE'


def test_current_capture_prefers_located_authority_over_snapshot_only(public_engine):
    identity = public_identity(public_engine)
    with writing(public_engine) as s:
        q = s.get(Question, identity)
        prior = s.scalar(select(QuestionSource).where(QuestionSource.question_id==identity, QuestionSource.version_id==q.version_id))
        prior.verification, prior.unlocated = 'snapshot_only', True
        values = {c.name:getattr(prior,c.name) for c in QuestionSource.__table__.columns if c.name!='id'}
        values.update(start_line=prior.start_line+10,end_line=prior.end_line+10,verification='current_source',unlocated=False,position=99)
        current=QuestionSource(**values);s.add(current);s.flush();current_id=current.id
    with Session(public_engine) as s:
        source=capture(s,'public',dict(kind='catalog_question',question_uid=identity))
        assert source['source_id']==current_id and observe(s,source)['state']=='current'


def test_real_sync_history_exact_relocation_and_catalog_rollback(sync_app, tmp_path):
    env = sync_app; db = env['db']
    q, relation = question_relation(db)
    # question_relation may choose the second UID; use a content-preserving
    # insertion affecting both locators before changing the full file answers.
    source = q['revision']['payload']['sources'][0]
    original = env['file'].read_text(encoding='utf-8')
    env['file'].write_text('<!-- exact relocation -->\n\n'+original, encoding='utf-8')
    sync_publish(env, sync_scan(env))
    with Session(db) as s:
        assert observe(s, source)['state'] == 'current'
        assert capture(s, 'public', source) == source
        relocated = capture(s, 'public', dict(kind='catalog_question', question_uid=q['external_id']))
        assert relocated['start_line'] != source['start_line']
        assert relocated['text'] == source['text']
    env['file'].write_text(original.replace('事务保持一致性。', 'Changed transaction answer.').replace('索引用于检索。', 'Changed index answer.'), encoding='utf-8')
    sync_publish(env, sync_scan(env))
    assert graph(db)['relations'] == []
    with Session(db) as s:
        assert observe(s, source)['state'] == 'SOURCE_STALE'
        assert capture(s, 'public', source) == source  # legitimate immutable history
    response = env['client'].post('/api/sync/versions/'+env['base']+'/rollback')
    assert response.status_code == 200, response.text
    restored = graph(db)
    assert [e['id'] for e in restored['relations']] == [relation['id']]
    with Session(db) as s:
        assert capture(s, 'public', dict(kind='catalog_question', question_uid=q['external_id'])) == source
    save(tmp_path/'history-relocation-rollback.json', dict(source=source, relocated=relocated, restored=restored))


@pytest.mark.parametrize('schema_head', ['0010', '0011'])
@pytest.mark.parametrize('entrypoint', ['export', 'restore', 'confirm'])
def test_direction_change_is_rejected_atomically(public_engine, tmp_path, entrypoint, schema_head, monkeypatch):
    supported_2a_head(public_engine, schema_head, monkeypatch)
    a, b = entity(public_engine, 'direction A'), entity(public_engine, 'direction B')
    review(public_engine, a); review(public_engine, b)
    e = edge(public_engine, a, b, 'prerequisite'); review(public_engine, e, 'relation'); publish(public_engine)
    source = image_service(Path(public_engine.url.database), tmp_path/'images')
    mutation = 'UPDATE knowledge_relations SET from_id=to_id, to_id=from_id'
    target = None; destination = tmp_path/'restored'; output = tmp_path/'rejected.zip'
    try:
        if entrypoint == 'export':
            mutate_relation(Path(public_engine.url.database), mutation)
            with pytest.raises(ValueError, match='RELATION_IDENTITY_MISMATCH'): export_full(source, output)
            assert not output.exists()
        else:
            archive = export_full(source, tmp_path/'valid.zip')
            if entrypoint == 'restore':
                archive = tampered_archive(archive, tmp_path/'mutant.zip', tmp_path/'mutant.db', lambda p: mutate_relation(p, mutation))
                with pytest.raises(ValueError, match='RELATION_IDENTITY_MISMATCH'): restore_full(archive, destination)
                assert not destination.exists()
            else:
                restored, _ = restore_full(archive, destination); mutate_relation(restored, mutation)
                target = make_engine('sqlite:///'+restored.as_posix())
                with writing(target) as s:
                    marker = status(s)
                    with pytest.raises(ValueError, match='RELATION_IDENTITY_MISMATCH'):
                        restore_confirm(s, dict(request_key='direction-confirm', restore_id=marker['restore_id'], archive_sha256=marker['archive_sha256']))
                    assert status(s) == marker and marker['status'] == 'pending'
    finally:
        source.engine.dispose()
        if target: target.dispose()


@pytest.mark.parametrize('schema_head', ['0010', '0011'])
def test_missing_identity_anchor_is_explicitly_rejected(public_engine, schema_head, monkeypatch):
    supported_2a_head(public_engine, schema_head, monkeypatch)
    from backend.knowledge.models import Receipt
    a,b = entity(public_engine, 'anchor A'),entity(public_engine, 'anchor B')
    e = edge(public_engine, a,b,'related_to')
    with Session(public_engine) as s:
        anchor = s.scalar(select(Receipt).where(Receipt.action == 'create_relation'))
        anchor_key = anchor.request_key
    path = Path(public_engine.url.database)
    with closing(sqlite3.connect(path)) as c:
        triggers = c.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name='knowledge_operation_receipts'").fetchall()
        for name,_ in triggers: c.execute('DROP TRIGGER "'+name+'"')
        c.execute('DELETE FROM knowledge_operation_receipts WHERE request_key=?',(anchor_key,))
        for _,sql in triggers: c.execute(sql)
        c.commit()
        if schema_head == '0010':
            assert validate_structure(c) == '0010'
        else:
            assert validate_structure(c) == '0011'
    with Session(public_engine) as s:
        with pytest.raises(ValueError, match='RELATION_IDENTITY_UNPROVEN'): k.validate_snapshot(s)


def test_bound_endpoint_dto_preserves_private_public_base_and_unreviewed_candidate(resumes):
    from test_knowledge_lifecycle import revise
    db,_=resumes
    a=entity(db,'BOUND_PUBLIC_V1',aliases=['alias-v1']);review(db,a);first=publish(db)
    scope='resume:fixture-resume-a'
    q=entity(db,'private',scope,'resume_question','fixture-private-question-a',[]);review(db,q)
    e=edge(db,q,a,'covers',scope);review(db,e,'relation');private=publish(db,scope)
    changed=revise(db,a,name='PUBLIC_V2',aliases=['alias-v2']);review(db,changed);publish(db)
    unreviewed=revise(db,changed,name='UNREVIEWED_V3')
    with Session(db) as s:
        current=k.graph(s,scope);historic=k.graph(s,scope,private['release_id'])
        candidate=next(x for x in k.candidates(s,scope)['relations'] if x['id']==e['id'])
        for item in [current['unavailable'][0],historic['unavailable'][0],candidate]:
            endpoint=item['bound_endpoints']['to']
            assert endpoint['revision']['payload']['name']=='BOUND_PUBLIC_V1'
            assert endpoint['revision']['payload']['aliases']==['alias-v1']
            assert endpoint['revision']['id']==a['revision']['id']
            assert first['release_id'] in endpoint['release_ids']
        assert current['unavailable'][0]['public_base_release_id']==first['release_id']
    stopped=revise(db,unreviewed,name='PUBLIC_V2',active=False);review(db,stopped);publish(db)
    assert graph(db,scope)['unavailable'][0]['bound_endpoints']['to']['revision']['payload']['name']=='BOUND_PUBLIC_V1'


@pytest.mark.parametrize('action', ['revise','stop','merge','withdraw','remove'])
def test_final_diff_content_and_cas(public_engine, action, tmp_path):
    from test_knowledge_lifecycle import revise, rebind, confirm
    db=public_engine
    a,b=entity(db,'before A'),entity(db,'before B');review(db,a);review(db,b)
    first=publish(db)
    e=edge(db,a,b,'related_to');review(db,e,'relation');second=publish(db)
    if action=='remove':
        body=dict(scope='public',rollback_release_id=first['release_id']);identity=e['id'];old=e;new=None
    elif action=='withdraw':
        new=rebind(db,e,action='withdraw');review(db,new,'relation');identity=e['id'];old=e;body=dict(scope='public')
    else:
        new=revise(db,a,**dict(revise=dict(name='after A'),stop=dict(active=False),merge=dict(merge_to=b['id']))[action]);review(db,new)
        # Explicitly exclude the old edge when rebinding meaning (normal CAS rules).
        identity=a['id'];old=a;body=dict(scope='public',relation_revision_ids=[])
    with Session(db) as s: proposal=k.preview(s,body)
    change=next(c for c in proposal['changes']['entries'] if c['id']==identity)
    assert change['action']==action
    assert change['old_revision_id']==old['revision']['id']
    assert change['new_revision_id']==(new['revision']['id'] if new else None)
    assert change['before']['revision']['payload']==old['revision']['payload']
    assert change['operation']==('rollback' if action=='remove' else 'publish')
    assert any(x['id']==e['id'] for x in proposal['impacts']['affected_relations'])
    tampered=deepcopy(proposal);tampered['changes']['entries']=[]
    tampered['preview_digest']=digest({k:v for k,v in tampered.items() if k!='preview_digest'})
    with pytest.raises(ValueError,match='STALE_PREVIEW'): confirm(db,tampered)
    save(tmp_path/'diff.json',proposal)
    confirm(db,proposal)


def test_final_impacts_include_indirect_canonical_endpoints(public_engine):
    from test_knowledge_lifecycle import revise
    db=public_engine
    a,b,c,d=[entity(db,name) for name in ('alias A','canonical B','canonical C','endpoint D')]
    for n in (a,b,c,d):review(db,n)
    merged=revise(db,a,merge_to=b['id']);review(db,merged)
    e=edge(db,merged,d,'related_to');review(db,e,'relation');publish(db)
    changed=revise(db,b,merge_to=c['id']);review(db,changed)
    with Session(db) as s:proposal=k.preview(s,dict(scope='public'))
    assert [x['id'] for x in proposal['impacts']['affected_relations']]==[e['id']]
