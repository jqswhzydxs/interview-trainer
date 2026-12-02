"""K5 0009/0010 migration drills in explicitly temporary public databases."""
from contextlib import closing
import hashlib
import json
import sqlite3

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import event

from backend.config import ROOT
from backend.db import make_engine


def migrate(path, monkeypatch, revision, downgrade=False):
    monkeypatch.setenv('DATABASE_URL', 'sqlite:///' + path.as_posix())
    (command.downgrade if downgrade else command.upgrade)(Config(str(ROOT / 'alembic.ini')), revision)


def facts(path):
    with closing(sqlite3.connect(path)) as connection:
        tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name!='alembic_version'")]
        result = {}
        for table in tables:
            rows = sorted(connection.execute('SELECT * FROM "' + table + '"').fetchall(), key=repr)
            encoded = json.dumps(rows, ensure_ascii=False, default=lambda value: value.hex()).encode()
            result[table] = dict(rows=len(rows), sha256=hashlib.sha256(encoded).hexdigest())
        return result


def test_0009_upgrade_preserves_all_old_table_facts_and_empty_downgrade(tmp_path, monkeypatch):
    from backend.knowledge.structure import validate_structure
    path = tmp_path / 'public-0009.db'
    migrate(path, monkeypatch, '0009')
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("INSERT INTO learning_progress(question_id,viewed,status) VALUES('q-historical-orphan',1,'mastered')")
        connection.commit()
    before = facts(path)
    migrate(path, monkeypatch, '0010')
    after = facts(path)
    assert {table: after[table] for table in before} == before
    with closing(sqlite3.connect(path)) as connection:
        assert validate_structure(connection) == '0010'
    migrate(path, monkeypatch, '0009', downgrade=True)
    assert facts(path) == before
    migrate(path, monkeypatch, '0010')
    with closing(sqlite3.connect(path)) as connection:
        assert validate_structure(connection) == '0010'
        assert connection.execute('PRAGMA foreign_key_check').fetchall() == []


def test_backup_failure_prevents_0010_schema_change(tmp_path, monkeypatch):
    from backend import migration_backup
    path = tmp_path / 'backup-failure.db'
    migrate(path, monkeypatch, '0009')
    before = facts(path)
    original = migration_backup.backup_before_migration
    def fail(_):
        raise OSError('public injected backup failure')
    monkeypatch.setattr(migration_backup, 'backup_before_migration', fail)
    with pytest.raises(OSError, match='injected backup failure'):
        migrate(path, monkeypatch, '0010')
    assert facts(path) == before
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute('SELECT version_num FROM alembic_version').fetchone() == ('0009',)
    monkeypatch.setattr(migration_backup, 'backup_before_migration', original)
    migrate(path, monkeypatch, '0010')


def test_interrupted_0010_ddl_rolls_back_then_retries(tmp_path, monkeypatch):
    from sqlalchemy.engine import Engine
    path = tmp_path / 'ddl-failure.db'
    migrate(path, monkeypatch, '0009')
    before = facts(path)
    def fail(connection, cursor, statement, parameters, context, executemany):
        if statement.strip().startswith('CREATE TABLE knowledge_relations'):
            raise RuntimeError('public injected 0010 DDL failure')
    event.listen(Engine, 'before_cursor_execute', fail)
    try:
        with pytest.raises(RuntimeError, match='injected 0010 DDL'):
            migrate(path, monkeypatch, '0010')
    finally:
        event.remove(Engine, 'before_cursor_execute', fail)
    assert facts(path) == before
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute('SELECT version_num FROM alembic_version').fetchone() == ('0009',)
        assert connection.execute("SELECT name FROM sqlite_master WHERE name LIKE 'knowledge_%'").fetchall() == []
    migrate(path, monkeypatch, '0010')
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute('PRAGMA integrity_check').fetchall() == [('ok',)]


def test_any_knowledge_fact_blocks_destructive_schema_downgrade(tmp_path, monkeypatch):
    from test_knowledge import entity
    from backend.knowledge.structure import validate_structure
    path = tmp_path / 'with-knowledge.db'
    migrate(path, monkeypatch, '0010')
    monkeypatch.setenv('KNOWLEDGE_TEST_MODE', '1')
    monkeypatch.setenv('KNOWLEDGE_ENABLED', '1')
    engine = make_engine('sqlite:///' + path.as_posix())
    try:
        entity(engine)
    finally:
        engine.dispose()
    before = facts(path)
    with pytest.raises(RuntimeError, match='知识事实'):
        migrate(path, monkeypatch, '0009', downgrade=True)
    assert facts(path) == before
    with closing(sqlite3.connect(path)) as connection:
        assert validate_structure(connection) == '0010'
