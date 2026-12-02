"""K5 schema and ZIP checks in disposable public databases only."""
from contextlib import closing
from copy import deepcopy
from types import SimpleNamespace
import hashlib
import json
import sqlite3
import zipfile

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from backend.config import ROOT
from backend.db import make_engine, writing
from backend.images.full_backup import export_full, restore_full
from backend.images.storage import LocalImageStorage


def migrate(path, monkeypatch, revision='0009'):
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///' + path.as_posix())
    command.upgrade(Config(str(ROOT / 'alembic.ini')), revision)


@pytest.fixture
def old_db(tmp_path, monkeypatch):
    path = tmp_path / 'old-0009.db'
    migrate(path, monkeypatch)
    return path


def service(path, folder):
    return SimpleNamespace(engine=make_engine('sqlite:///' + path.as_posix()),
                           storage=LocalImageStorage(folder / 'images'))


def mutate(path, kind):
    with closing(sqlite3.connect(path)) as conn:
        if kind == 'table':
            conn.execute('CREATE TABLE knowledge_unannounced(id TEXT PRIMARY KEY)')
        elif kind == 'column':
            conn.execute('ALTER TABLE questions ADD COLUMN knowledge_payload JSON')
        elif kind == 'missing-table':
            conn.execute('DROP TABLE review_policy_previews')
        elif kind == 'trigger':
            conn.execute('DROP TRIGGER review_commands_immutable_update')
        elif kind == 'index':
            conn.execute('DROP INDEX ix_scheduler_states_profile')
        elif kind in ('type', 'primary-key', 'foreign-key', 'constraint'):
            table, old, new = {
                'type': ('review_commands', 'payload JSON NOT NULL', 'payload TEXT NOT NULL'),
                'primary-key': ('review_commands', 'request_key TEXT PRIMARY KEY NOT NULL', 'request_key TEXT UNIQUE NOT NULL'),
                'foreign-key': ('scheduler_states', 'REFERENCES scheduler_profiles(id)', 'REFERENCES questions(id)'),
                'constraint': ('review_commands', 'CHECK (length(payload_hash)=64)', 'CHECK (length(payload_hash)=32)'),
            }[kind]
            ddl = conn.execute('SELECT sql FROM sqlite_master WHERE name=?', (table,)).fetchone()[0]
            assert old in ddl
            conn.execute('PRAGMA writable_schema=ON')
            conn.execute('UPDATE sqlite_master SET sql=? WHERE name=?', (ddl.replace(old, new), table))
            version = conn.execute('PRAGMA schema_version').fetchone()[0]
            conn.execute('PRAGMA schema_version=' + str(version + 1))
        elif kind == 'unknown-head':
            conn.execute("UPDATE alembic_version SET version_num='9999'")
        elif kind == 'missing-head':
            conn.execute('DELETE FROM alembic_version')
        else:
            raise AssertionError(kind)
        conn.commit()


@pytest.mark.parametrize('kind', ['table', 'column', 'missing-table', 'trigger', 'index',
                                 'type', 'primary-key', 'foreign-key', 'constraint', 'unknown-head', 'missing-head'])
def test_export_rejects_real_structure_hidden_by_known_old_head(old_db, tmp_path, kind):
    mutate(old_db, kind)
    source = service(old_db, tmp_path)
    try:
        with pytest.raises(ValueError, match='结构|schema'):
            export_full(source, tmp_path / 'must-not-publish.zip')
        assert not (tmp_path / 'must-not-publish.zip').exists()
    finally:
        source.engine.dispose()


def tampered_archive(source, output, staged_db, mutate_db, mutate_manifest=None):
    with zipfile.ZipFile(source) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    staged_db.write_bytes(contents['study.db'])
    mutate_db(staged_db)
    contents['study.db'] = staged_db.read_bytes()
    manifest = json.loads(contents['manifest.json'])
    manifest['database_sha256'] = hashlib.sha256(contents['study.db']).hexdigest()
    if mutate_manifest:
        manifest = mutate_manifest(manifest)
    contents['manifest.json'] = json.dumps(manifest).encode()
    with zipfile.ZipFile(output, 'w') as archive:
        for name, value in contents.items():
            archive.writestr(name, value)
    return output


@pytest.mark.parametrize('kind', ['table', 'column', 'missing-table', 'trigger', 'index',
                                 'type', 'primary-key', 'foreign-key', 'constraint', 'unknown-head', 'missing-head'])
def test_restore_rejects_disguised_old_zip_before_directory_publish(old_db, tmp_path, kind):
    source = service(old_db, tmp_path)
    try:
        archive = export_full(source, tmp_path / 'source.zip')
    finally:
        source.engine.dispose()
    damaged = tampered_archive(archive, tmp_path / 'damaged.zip', tmp_path / 'mutant.db',
                               lambda path: mutate(path, kind))
    destination = tmp_path / 'rejected'
    with pytest.raises(ValueError, match='结构|schema'):
        restore_full(damaged, destination)
    assert not destination.exists()


def test_old_0009_keeps_exact_reader_v3_capabilities(old_db, tmp_path):
    from backend.review.event_backup_v3 import CAPABILITIES
    source = service(old_db, tmp_path)
    try:
        archive = export_full(source, tmp_path / 'known-old.zip')
    finally:
        source.engine.dispose()
    with zipfile.ZipFile(archive) as zipped:
        manifest = json.loads(zipped.read('manifest.json'))
    assert manifest['version'] == 2 and manifest['schema_head'] == '0009'
    assert manifest['minimum_reader'] == 'interview-study-reader-v3'
    assert manifest['required_capabilities'] == CAPABILITIES
    restored_db, _ = restore_full(archive, tmp_path / 'restored')
    with closing(sqlite3.connect(restored_db)) as conn:
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def test_confirm_rechecks_structure_and_keeps_pending(old_db, tmp_path):
    from backend.review.restore import confirm, status, is_pending
    source = service(old_db, tmp_path)
    try:
        archive = export_full(source, tmp_path / 'confirm-source.zip')
    finally:
        source.engine.dispose()
    restored_db, _ = restore_full(archive, tmp_path / 'restored')
    target = make_engine('sqlite:///' + restored_db.as_posix())
    try:
        with Session(target) as session:
            marker = status(session)
        mutate(restored_db, 'column')
        with pytest.raises(ValueError, match='结构|schema'):
            with writing(target) as session:
                confirm(session, dict(request_key='public-confirm', restore_id=marker['restore_id'],
                                      archive_sha256=marker['archive_sha256']))
        assert is_pending(target)
    finally:
        target.dispose()


def test_migration_rejects_existing_global_foreign_key_damage(tmp_path, monkeypatch):
    path = tmp_path / 'bad-old-0008.db'
    migrate(path, monkeypatch, '0008')
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("INSERT INTO question_catalog_nodes(question_id,node_id,position) VALUES ('missing-question','missing-node',0)")
        conn.commit()
        assert conn.execute('PRAGMA foreign_key_check').fetchone() is not None
    with pytest.raises(ValueError, match='外键'):
        migrate(path, monkeypatch, '0009')
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute('SELECT version_num FROM alembic_version').fetchone() == ('0008',)
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='review_commands'").fetchone()


@pytest.mark.parametrize('head', [f'{number:04d}' for number in range(1, 10)])
def test_every_known_legacy_head_structure_and_zip_roundtrip(tmp_path, monkeypatch, head):
    from backend.knowledge.structure import validate_structure
    path = tmp_path / (head + '.db')
    migrate(path, monkeypatch, head)
    with closing(sqlite3.connect(path)) as conn:
        assert validate_structure(conn) == head
    source = service(path, tmp_path)
    try:
        archive = export_full(source, tmp_path / (head + '.zip'))
    finally:
        source.engine.dispose()
    with zipfile.ZipFile(archive) as zipped:
        assert json.loads(zipped.read('manifest.json'))['version'] == (2 if head == '0009' else 1)
    restored, _ = restore_full(archive, tmp_path / 'restored')
    with closing(sqlite3.connect(restored)) as conn:
        assert validate_structure(conn) == head


@pytest.fixture
def knowledge_db(tmp_path, monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')
    path = tmp_path / 'knowledge-0010.db'
    migrate(path, monkeypatch, '0010')
    return path


def test_new_head_exact_reader_v4_and_lossless_zip(knowledge_db, tmp_path):
    from backend.review.event_backup_v3 import CAPABILITIES
    from backend.knowledge.structure import validate_structure
    source = service(knowledge_db, tmp_path)
    try:
        archive = export_full(source, tmp_path / 'new.zip')
    finally:
        source.engine.dispose()
    with zipfile.ZipFile(archive) as zipped:
        manifest = json.loads(zipped.read('manifest.json'))
    assert manifest['version'] == 2 and manifest['schema_head'] == '0010'
    assert manifest['minimum_reader'] == 'interview-study-reader-v4'
    assert manifest['required_capabilities'] == [*CAPABILITIES, 'knowledge-relations-v1']
    restored, _ = restore_full(archive, tmp_path / 'restored')
    with closing(sqlite3.connect(restored)) as conn:
        assert validate_structure(conn) == '0010'


def test_new_tables_disguised_as_0009_rejected_at_export(knowledge_db, tmp_path):
    with closing(sqlite3.connect(knowledge_db)) as conn:
        conn.execute("UPDATE alembic_version SET version_num='0009'")
        conn.commit()
    source = service(knowledge_db, tmp_path)
    try:
        with pytest.raises(ValueError, match='结构'):
            export_full(source, tmp_path / 'disguised.zip')
    finally:
        source.engine.dispose()


@pytest.mark.parametrize('kind', ['old-head-and-manifest', 'old-container', 'old-reader', 'missing-capability', 'unknown-capability'])
def test_new_zip_rejects_disguised_schema_and_inexact_capabilities(knowledge_db, tmp_path, kind):
    from backend.review.event_backup_v3 import CAPABILITIES
    source = service(knowledge_db, tmp_path)
    try:
        archive = export_full(source, tmp_path / 'new.zip')
    finally:
        source.engine.dispose()
    def change_db(path):
        if kind == 'old-head-and-manifest':
            with closing(sqlite3.connect(path)) as conn:
                conn.execute("UPDATE alembic_version SET version_num='0009'")
                conn.commit()
    def change_manifest(manifest):
        if kind == 'old-head-and-manifest':
            manifest.update(schema_head='0009', minimum_reader='interview-study-reader-v3', required_capabilities=CAPABILITIES)
        elif kind == 'old-container':
            return {**{key: manifest[key] for key in ('format', 'database_sha256', 'images')}, 'version': 1}
        elif kind == 'old-reader':
            manifest['minimum_reader'] = 'interview-study-reader-v3'
        elif kind == 'missing-capability':
            manifest['required_capabilities'] = CAPABILITIES
        else:
            manifest['required_capabilities'].append('unknown-knowledge-v99')
        return manifest
    damaged = tampered_archive(archive, tmp_path / 'damaged.zip', tmp_path / 'mutant.db', change_db, change_manifest)
    with pytest.raises(ValueError):
        restore_full(damaged, tmp_path / 'rejected')
    assert not (tmp_path / 'rejected').exists()


def add_broken_entity(path):
    # FKs and physical schema remain valid: the missing revision is a semantic
    # closure error, so integrity/FK-only validation cannot detect it.
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("INSERT INTO knowledge_entities(id,scope,kind) VALUES('kp-broken','public','knowledge')")
        conn.commit()
        assert conn.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def test_export_rejects_broken_fact_closure_even_when_feature_disabled(knowledge_db, tmp_path, monkeypatch):
    monkeypatch.setenv('KNOWLEDGE_ENABLED', '0')
    add_broken_entity(knowledge_db)
    source = service(knowledge_db, tmp_path)
    try:
        with pytest.raises(ValueError):
            export_full(source, tmp_path / 'broken.zip')
        assert not (tmp_path / 'broken.zip').exists()
    finally:
        source.engine.dispose()


def test_restore_rejects_broken_fact_closure_before_rename(knowledge_db, tmp_path, monkeypatch):
    source = service(knowledge_db, tmp_path)
    try:
        archive = export_full(source, tmp_path / 'new.zip')
    finally:
        source.engine.dispose()
    damaged = tampered_archive(archive, tmp_path / 'broken.zip', tmp_path / 'broken.db', add_broken_entity)
    monkeypatch.setenv('KNOWLEDGE_ENABLED', '0')
    with pytest.raises(ValueError):
        restore_full(damaged, tmp_path / 'rejected')
    assert not (tmp_path / 'rejected').exists()


def test_confirm_rechecks_knowledge_closure_even_when_disabled(knowledge_db, tmp_path, monkeypatch):
    from backend.review.restore import confirm, status, is_pending
    source = service(knowledge_db, tmp_path)
    try:
        archive = export_full(source, tmp_path / 'new.zip')
    finally:
        source.engine.dispose()
    restored, _ = restore_full(archive, tmp_path / 'restored')
    target = make_engine('sqlite:///' + restored.as_posix())
    try:
        with Session(target) as session:
            marker = status(session)
        add_broken_entity(restored)
        monkeypatch.setenv('KNOWLEDGE_ENABLED', '0')
        with pytest.raises(ValueError):
            with writing(target) as session:
                confirm(session, dict(request_key='public-confirm', restore_id=marker['restore_id'],
                                      archive_sha256=marker['archive_sha256']))
        assert is_pending(target)
    finally:
        target.dispose()


def test_confirm_rejects_existing_knowledge_receipt_key(knowledge_db, tmp_path):
    from test_knowledge import entity
    from backend.review.restore import confirm, status, is_pending
    source = service(knowledge_db, tmp_path)
    try:
        entity(source.engine)
        with source.engine.connect() as connection:
            used_key = connection.exec_driver_sql('SELECT request_key FROM knowledge_operation_receipts').scalar()
        archive = export_full(source, tmp_path / 'with-receipt.zip')
    finally:
        source.engine.dispose()
    restored, _ = restore_full(archive, tmp_path / 'restored')
    target = make_engine('sqlite:///' + restored.as_posix())
    try:
        with Session(target) as session:
            marker = status(session)
        with pytest.raises(ValueError, match='知识操作收据冲突'):
            with writing(target) as session:
                confirm(session, dict(request_key=used_key, restore_id=marker['restore_id'],
                                      archive_sha256=marker['archive_sha256']))
        assert is_pending(target)
    finally:
        target.dispose()


def test_export_snapshot_does_not_follow_later_source_schema_mutation(old_db, tmp_path, monkeypatch):
    from backend.images.models import ImageResource
    from backend.knowledge.structure import validate_structure
    data = b'public immutable image bytes'
    sha = hashlib.sha256(data).hexdigest()
    image_key = sha[:2] + '/' + sha + '.png'
    source = service(old_db, tmp_path)
    try:
        with writing(source.engine) as session:
            session.add(ImageResource(id='public-image', storage_key=image_key, sha256=sha,
                mime='image/png', size=len(data), width=1, height=1, created_at='2026-11-30T00:00:00Z'))
        source.storage.put(image_key, data)
        original = source.storage.read
        def concurrent_read(key):
            mutate(old_db, 'column')
            return original(key)
        monkeypatch.setattr(source.storage, 'read', concurrent_read)
        archive = export_full(source, tmp_path / 'consistent.zip')
        restored, _ = restore_full(archive, tmp_path / 'restored')
        with closing(sqlite3.connect(restored)) as conn:
            assert validate_structure(conn) == '0009'
        with closing(sqlite3.connect(old_db)) as conn:
            with pytest.raises(ValueError, match='结构'):
                validate_structure(conn)
    finally:
        source.engine.dispose()


def knowledge_facts(path):
    with closing(sqlite3.connect(path)) as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'knowledge_%' ORDER BY name")]
        return {table: sorted(conn.execute('SELECT * FROM "' + table + '"').fetchall(), key=repr) for table in tables}


def roundtrip_knowledge(source, tmp_path):
    from backend.review.restore import confirm, status
    before = knowledge_facts(source.engine.url.database)
    archive = export_full(source, tmp_path / 'history.zip')
    restored, _ = restore_full(archive, tmp_path / 'restored')
    assert knowledge_facts(restored) == before
    target = make_engine('sqlite:///' + restored.as_posix())
    try:
        with Session(target) as session:
            marker = status(session)
        with writing(target) as session:
            confirm(session, dict(request_key='restore-historical-public-fixture',
                restore_id=marker['restore_id'], archive_sha256=marker['archive_sha256']))
        assert knowledge_facts(restored) == before
        with Session(target) as session:
            from backend.knowledge.service import validate_snapshot
            validate_snapshot(session)
    finally:
        target.dispose()


def test_inactive_endpoint_history_roundtrips_without_deleting_reviews(knowledge_db, tmp_path):
    from test_knowledge import entity, accept, relation, publish, k, manual, key
    source = service(knowledge_db, tmp_path)
    try:
        a = entity(source.engine, '公开合成先修')
        b = entity(source.engine, '公开合成后续')
        accept(source.engine, a)
        accept(source.engine, b)
        edge = relation(source.engine, a, b)
        accept(source.engine, edge, 'relation')
        publish(source.engine)
        payload = deepcopy(b['revision']['payload'])
        payload.update(active=False, sources=[manual()])
        with writing(source.engine) as session:
            inactive = k().revise_entity(session, b['id'], dict(scope='public',
                expected_revision_id=b['revision']['id'], payload=payload, request_key=key()))
        accept(source.engine, inactive)
        publish(source.engine)
        with Session(source.engine) as session:
            assert not k().graph(session, 'public')['relations']
        roundtrip_knowledge(source, tmp_path)
    finally:
        source.engine.dispose()


def test_deleted_private_question_evidence_is_legal_history_for_zip(knowledge_db, tmp_path):
    from backend.resume.models import ResumeDocument, ResumeQuestion
    from test_knowledge import entity, accept, relation, publish, k
    source = service(knowledge_db, tmp_path)
    owner = 'public-fictional-owner'
    question_id = 'public-fictional-private-question'
    scope = 'resume:' + owner
    try:
        with writing(source.engine) as session:
            session.add(ResumeDocument(id=owner, display_name='公开虚构简历', filename='public-fixture.md',
                content='公开虚构内容', sha256='a' * 64, status='ready', progress=100,
                created_at='2026-11-30T00:00:00Z', updated_at='2026-11-30T00:00:00Z',
                prompt_version='public-fixture-v1', provider='none', model='none'))
            session.flush()
            session.add(ResumeQuestion(id=question_id, resume_id=owner, origin='manual',
                source_title_snapshot='公开测试题', source_answer_snapshot='公开测试答案',
                source_metadata_snapshot={}, title='公开测试题', answer='公开测试答案',
                match_reason='', resume_evidence={}, confidence=1.0, match_method='manual', position=0,
                created_at='2026-11-30T00:00:00Z', updated_at='2026-11-30T00:00:00Z'))
        concept = entity(source.engine, '公开合成知识')
        accept(source.engine, concept)
        publish(source.engine)
        question = entity(source.engine, '公开测试题', kind='resume_question', scope=scope,
                          external_id=question_id, sources=[])
        accept(source.engine, question, scope=scope)
        edge = relation(source.engine, question, concept, kind='covers', scope=scope)
        accept(source.engine, edge, 'relation', scope=scope)
        publish(source.engine, scope=scope)
        with writing(source.engine) as session:
            session.delete(session.get(ResumeQuestion, question_id))
        with Session(source.engine) as session:
            graph = k().graph(session, scope)
            assert not graph['relations'] and graph['unavailable']
        roundtrip_knowledge(source, tmp_path)
    finally:
        source.engine.dispose()


def damage_fact_with_intact_schema(path, kind):
    from backend.knowledge.structure import validate_structure
    table, statement = {
        'unknown-rule': ('knowledge_releases', "UPDATE knowledge_releases SET rule_version='unknown-rule-v99'"),
        'review-hash': ('knowledge_reviews', "UPDATE knowledge_reviews SET hash='" + '0' * 64 + "'"),
        'missing-member': ('knowledge_release_members', 'DELETE FROM knowledge_release_members'),
    }[kind]
    with closing(sqlite3.connect(path)) as conn:
        triggers = conn.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (table,)).fetchall()
        for name, _ in triggers:
            conn.execute('DROP TRIGGER "' + name + '"')
        conn.execute(statement)
        for _, ddl in triggers:
            conn.execute(ddl)
        conn.commit()
        assert validate_structure(conn) == '0010'
        assert conn.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


@pytest.mark.parametrize('kind', ['unknown-rule', 'review-hash', 'missing-member'])
@pytest.mark.parametrize('entrypoint', ['export', 'restore', 'confirm'])
def test_semantic_versions_hashes_and_release_closure_checked_at_every_entrypoint(knowledge_db, tmp_path, kind, entrypoint):
    from test_knowledge import entity, accept, publish
    from backend.review.restore import confirm, status, is_pending
    source = service(knowledge_db, tmp_path)
    try:
        item = entity(source.engine)
        accept(source.engine, item)
        publish(source.engine)
        if entrypoint == 'export':
            damage_fact_with_intact_schema(knowledge_db, kind)
            with pytest.raises(ValueError):
                export_full(source, tmp_path / 'rejected.zip')
            assert not (tmp_path / 'rejected.zip').exists()
            return
        archive = export_full(source, tmp_path / 'valid.zip')
        if entrypoint == 'restore':
            damaged = tampered_archive(archive, tmp_path / 'broken.zip', tmp_path / 'broken.db',
                                       lambda path: damage_fact_with_intact_schema(path, kind))
            with pytest.raises(ValueError):
                restore_full(damaged, tmp_path / 'rejected')
            assert not (tmp_path / 'rejected').exists()
            return
        restored, _ = restore_full(archive, tmp_path / 'restored')
        damage_fact_with_intact_schema(restored, kind)
        target = make_engine('sqlite:///' + restored.as_posix())
        try:
            with Session(target) as session:
                marker = status(session)
            before = knowledge_facts(restored)
            with pytest.raises(ValueError):
                with writing(target) as session:
                    confirm(session, dict(request_key='confirm-damaged-facts', restore_id=marker['restore_id'],
                        archive_sha256=marker['archive_sha256']))
            assert is_pending(target) and knowledge_facts(restored) == before
        finally:
            target.dispose()
    finally:
        source.engine.dispose()
