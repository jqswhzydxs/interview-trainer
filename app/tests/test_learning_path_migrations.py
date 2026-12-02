"""0011 migration, exact backups, rollback gates and legacy ZIP branches."""
from contextlib import closing
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import zipfile
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import event, select
from sqlalchemy.orm import Session
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.knowledge import goals
from backend.knowledge.path_security import INCARNATION_KEY
from backend.knowledge.structure import validate_structure
from backend.images.full_backup import export_full, restore_full
from backend.images.storage import LocalImageStorage
from backend.review import restore, service as review_service
from test_learning_path_goals import create, remove, isolated_signing
from test_learning_path_snapshot import seeded_goal, all_rows


def migrate(path, monkeypatch, head='0011', *, downgrade=False):
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///'+path.as_posix())
    method = command.downgrade if downgrade else command.upgrade
    method(Config(str(ROOT/'alembic.ini')), head)


def row_hash(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def test_all_prior_tables_and_backup_are_preserved(public_engine, monkeypatch, tmp_path):
    path = Path(public_engine.url.database)
    migrate(path, monkeypatch, '0010', downgrade=True)
    draft, _, _, question = seeded_goal(public_engine)
    with writing(public_engine) as s:
        review_service.act(s, question['id'], 'checkin', 'before-0011-fact')
    before = all_rows(public_engine)
    prior_backups = set((path.parent/'backups').glob('before-migration-*.db'))
    migrate(path, monkeypatch)
    after = all_rows(public_engine)
    checks = []
    for table, rows in before.items():
        if table == 'alembic_version':
            assert rows == [['0010']] and after[table] == [['0011']]
            continue
        compared = after[table]
        if table == 'app_settings':
            compared = [r for r in compared if r[0] != INCARNATION_KEY]
        assert compared == rows, table
        checks.append(dict(table=table, rows=len(rows), before_sha256=row_hash(rows), after_sha256=row_hash(compared)))
    assert set(after)-set(before) == set(goals.TABLES)
    created = set((path.parent/'backups').glob('before-migration-*.db')) - prior_backups
    assert len(created) == 1
    backup = created.pop()
    with closing(sqlite3.connect(backup)) as conn:
        assert validate_structure(conn) == '0010'
        assert conn.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []
        assert conn.execute('SELECT event_id,request_key FROM learning_events').fetchone()[1] == 'before-0011-fact'
    evidence = dict(all_prior_table_names=sorted(before), old_business_tables_checked=checks,
        allowed_metadata_changes=['alembic_version 0010→0011', 'one new internal incarnation setting'],
        new_tables=sorted(set(after)-set(before)), backup=str(backup), backup_sha256=sha256(backup.read_bytes()).hexdigest())
    (tmp_path/'all-prior-table-preservation.json').write_text(json.dumps(evidence, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')


def test_backup_failure_prevents_any_ddl(tmp_path, monkeypatch):
    path = tmp_path/'backup-failure.db'
    migrate(path, monkeypatch, '0010')
    db = make_engine('sqlite:///'+path.as_posix())
    try:
        before = all_rows(db)
        from backend import migration_backup
        def fail(_):
            raise RuntimeError('synthetic backup failure')
        monkeypatch.setattr(migration_backup, 'backup_before_migration', fail)
        with pytest.raises(RuntimeError, match='synthetic backup failure'):
            migrate(path, monkeypatch)
        assert all_rows(db) == before
        with db.connect() as c:
            assert validate_structure(c) == '0010'
    finally:
        db.dispose()


def test_interrupted_ddl_rolls_back_and_retry_has_unique_backups(tmp_path, monkeypatch):
    path = tmp_path/'ddl-interruption.db'
    migrate(path, monkeypatch, '0010')
    prior_snapshots = set((path.parent/'backups').glob('before-migration-*.db'))
    db = make_engine('sqlite:///'+path.as_posix())
    try:
        before = all_rows(db)
        from backend import db as database_module
        original = database_module.make_engine
        reached = []
        def factory(url=None):
            engine = original(url)
            def interrupt(conn, cursor, statement, parameters, context, many):
                if 'CREATE TABLE learning_path_goal_revisions' in statement:
                    reached.append(statement)
                    raise RuntimeError('synthetic middle DDL failure')
            event.listen(engine, 'before_cursor_execute', interrupt)
            return engine
        with monkeypatch.context() as patch:
            patch.setattr(database_module, 'make_engine', factory)
            with pytest.raises(RuntimeError, match='synthetic middle DDL failure'):
                migrate(path, patch)
        assert reached
        assert all_rows(db) == before
        with db.connect() as c:
            assert validate_structure(c) == '0010'
        migrate(path, monkeypatch)
        with db.connect() as c:
            assert validate_structure(c) == '0011'
        snapshots = list((path.parent/'backups').glob('before-migration-*.db'))
        # Frozen 0007 also keeps its historical before-migration-0007.db.
        # Each new failed/retried 0011 entry adds one unique verified backup.
        added = set(snapshots) - prior_snapshots
        assert len(added) == 2 and len({p.name for p in added}) == 2
        assert prior_snapshots <= set(snapshots)
        (tmp_path/'ddl-attempts.json').write_text(json.dumps(dict(failure='middle DDL', rollback='0010 exact',
            retry='0011', snapshots=[dict(path=str(p), sha256=sha256(p.read_bytes()).hexdigest()) for p in snapshots]), indent=2)+'\n', encoding='utf-8')
    finally:
        db.dispose()


@pytest.mark.parametrize('retired', [False, True])
def test_live_or_only_retired_guard_blocks_destructive_downgrade(public_engine, monkeypatch, retired):
    draft, *_ = seeded_goal(public_engine)
    goal, _ = create(public_engine, draft)
    if retired:
        remove(public_engine, goal)
    before = all_rows(public_engine)
    with pytest.raises(RuntimeError, match='持久退役占键'):
        migrate(Path(public_engine.url.database), monkeypatch, '0010', downgrade=True)
    assert all_rows(public_engine) == before


def test_empty_path_schema_downgrade_keeps_0010_reader_and_old_facts(public_engine, monkeypatch):
    draft, *_ = seeded_goal(public_engine)
    before = all_rows(public_engine)
    path = Path(public_engine.url.database)
    migrate(path, monkeypatch, '0010', downgrade=True)
    after = all_rows(public_engine)
    assert set(before)-set(after) == set(goals.TABLES)
    for table, rows in after.items():
        if table == 'alembic_version':
            assert rows == [['0010']]
        elif table == 'app_settings':
            assert rows == [r for r in before[table] if r[0] != INCARNATION_KEY]
        else:
            assert rows == before[table]
    with public_engine.connect() as c:
        assert validate_structure(c) == '0010'


@pytest.mark.parametrize('head,reader,container_version', [('0008', None, 1),
    ('0009', 'interview-study-reader-v3', 2), ('0010', 'interview-study-reader-v4', 2),
    ('0011', 'interview-study-reader-v5', 2)])
def test_exact_old_new_zip_readers_and_confirm_gate(tmp_path, monkeypatch, head, reader, container_version):
    path = tmp_path/(head+'.db')
    migrate(path, monkeypatch, head)
    db = make_engine('sqlite:///'+path.as_posix())
    try:
        service = SimpleNamespace(engine=db, storage=LocalImageStorage(tmp_path/(head+'-images')))
        archive = export_full(service, tmp_path/(head+'.zip'))
        with zipfile.ZipFile(archive) as z:
            manifest = json.loads(z.read('manifest.json'))
        assert manifest['version'] == container_version
        if reader is None:
            assert 'minimum_reader' not in manifest
        else:
            assert manifest['minimum_reader'] == reader and manifest['schema_head'] == head
        restored_path, _ = restore_full(archive, tmp_path/(head+'-restored'))
        restored = make_engine('sqlite:///'+restored_path.as_posix())
        try:
            with Session(restored) as s:
                marker = restore.status(s)
                assert marker['status'] == 'pending'
            with writing(restored) as s:
                result = restore.confirm(s, dict(request_key='explicit-'+head+'-confirm', restore_id=marker['restore_id'],
                    archive_sha256=marker['archive_sha256']))
                assert result['status'] == 'confirmed'
        finally:
            restored.dispose()
    finally:
        db.dispose()


def test_json_keeps_learning_scope_and_feature_off_preserves_full_backup(public_engine, monkeypatch, tmp_path):
    from backend.backup import service as backup
    draft, *_ = seeded_goal(public_engine)
    goal, _ = create(public_engine, draft)
    with Session(public_engine) as s:
        payload = backup.export(s)
        preview = backup.preview(s, payload)
    assert payload['version'] == 3
    assert set(payload) == {'format', 'version', 'learning', 'scheduling_context', 'exportedAt', 'state'}
    assert INCARNATION_KEY not in payload['state']['preferences']
    assert 'learning_path_goals' not in json.dumps(payload)
    remove(public_engine, goal)
    with pytest.raises(ValueError, match='目标学习记录已变化'):
        with writing(public_engine) as s:
            backup.merge(s, payload, preview['digest'], expected_target=preview['target_digest'])
    monkeypatch.setenv('LEARNING_PATH_ENABLED', '0')
    monkeypatch.delenv('LEARNING_PATH_CURSOR_SECRET')
    before = all_rows(public_engine)
    archive = export_full(SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path/'disabled-images')),
                          tmp_path/'feature-off.zip')
    assert archive.is_file()
    assert all_rows(public_engine) == before
