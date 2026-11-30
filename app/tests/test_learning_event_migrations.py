"""Disposable migration/rollback drills; no default application database."""
import hashlib
import json
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.config import ROOT
from backend.db import make_engine, writing
from backend.review import service
from backend.review.models import Checkin
from backend.learning.models import LearningProgress


def migrate(path, monkeypatch, revision="head", downgrade=False):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + path.as_posix())
    (command.downgrade if downgrade else command.upgrade)(Config(str(ROOT / "alembic.ini")), revision)


def logical_hash(path, tables):
    with closing(sqlite3.connect(path)) as connection:
        return {t: hashlib.sha256(json.dumps(sorted(connection.execute('SELECT * FROM "' + t + '"').fetchall(), key=repr), ensure_ascii=False).encode()).hexdigest() for t in tables}


def test_historical_upgrade_backfill_retries_integrity_and_safe_rollback(tmp_path, monkeypatch):
    from backend.review.events import backfill
    from backend.review.replay import rebuild
    path = tmp_path / "history.db"
    migrate(path, monkeypatch, "0007")
    engine = make_engine("sqlite:///" + path.as_posix())
    with writing(engine) as session:
        session.add(LearningProgress(question_id="q-orphan", viewed=True, status="mastered"))
        session.add_all([Checkin(question_id="q-orphan", day="2026-11-20", checked=True, forgotten=False, prior_status="mastered"), Checkin(question_id="q-orphan", day="2026-11-21", checked=True, forgotten=True, prior_status="mastered")])
    tables = ["learning_progress", "checkins", "questions", "source_documents", "answer_views", "bank_versions"]
    before = logical_hash(path, tables)
    with Session(engine) as session:
        expected = service.summary(session, "q-orphan", "2026-11-28")
    migrate(path, monkeypatch)
    assert logical_hash(path, tables) == before
    from backend.backup import service as backup
    with Session(engine) as session:
        backup.normalize(backup.export(session))
    with engine.connect() as connection:
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        rows = connection.execute(text("SELECT * FROM learning_events ORDER BY sequence")).mappings().all()
        assert len(rows) == 3
        assert all(r["occurred_at"] is None and r["timezone"] is None and r["time_precision"] == "day" and r["rating"] is None and r["bank_version_id"] is None for r in rows)
    assert backfill(engine, batch_size=1) == 0
    with writing(engine) as session:
        rebuild(session)
        assert service.summary(session, "q-orphan", "2026-11-28") == expected
        service.act(session, "q-orphan", "checkin")
    # New facts cannot be silently discarded by schema downgrade.
    with pytest.raises(Exception, match="新事实|new facts"):
        migrate(path, monkeypatch, "0007", downgrade=True)
    assert logical_hash(path, ["learning_progress"]) == {"learning_progress": before["learning_progress"]}
    archives = list((tmp_path / "backups").glob("before-migration-*.db"))
    pre_0008 = []
    for archive in archives:
        with closing(sqlite3.connect(archive)) as connection:
            if connection.execute("SELECT name FROM sqlite_master WHERE name='alembic_version'").fetchone() and connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0007",):
                pre_0008.append(archive)
    assert pre_0008
    restored = tmp_path / "restored-before.db"
    with closing(sqlite3.connect(pre_0008[0])) as source, closing(sqlite3.connect(restored)) as target:
        source.backup(target)
    assert logical_hash(restored, tables) == before
    # Downgrade is permitted on a separate historical-only clone.
    migrate(restored, monkeypatch)
    migrate(restored, monkeypatch, "0007", downgrade=True)
    assert logical_hash(restored, tables) == before
    migrate(restored, monkeypatch)
    engine.dispose()


def test_backup_failure_blocks_migration_and_retry_is_safe(tmp_path, monkeypatch):
    from backend import migration_backup
    path = tmp_path / "failure.db"
    migrate(path, monkeypatch, "0007")
    original = migration_backup.backup_before_migration
    def fail(*args, **kwargs):
        raise OSError("injected backup failure")
    monkeypatch.setattr(migration_backup, "backup_before_migration", fail)
    with pytest.raises(OSError, match="injected"):
        migrate(path, monkeypatch)
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0007",)
        assert not connection.execute("SELECT name FROM sqlite_master WHERE name='learning_events'").fetchall()
    monkeypatch.setattr(migration_backup, "backup_before_migration", original)
    migrate(path, monkeypatch)


def test_full_zip_roundtrip_preserves_event_facts(tmp_path, public_engine):
    from backend.images.full_backup import export_full, restore_full
    from backend.images.storage import LocalImageStorage
    from backend.backup.service import export
    with writing(public_engine) as session:
        service.act(session, "q-orphan", "checkin")
        service.act(session, "q-orphan", "undo-checkin")
        expected = export(session)["learning"]
    archive = tmp_path / "complete.zip"
    export_full(SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path / "images")), archive)
    path, _ = restore_full(archive, tmp_path / "restored-full")
    engine = make_engine("sqlite:///" + path.as_posix())
    with Session(engine) as session:
        assert export(session)["learning"] == expected
    engine.dispose()


def test_schema_failure_rolls_back_ddl_and_can_retry(tmp_path, monkeypatch):
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    path = tmp_path / "ddl-failure.db"
    migrate(path, monkeypatch, "0007")
    def inject(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("CREATE TABLE review_requests"):
            raise RuntimeError("injected DDL failure")
    event.listen(Engine, "before_cursor_execute", inject)
    try:
        with pytest.raises(RuntimeError, match="injected DDL"):
            migrate(path, monkeypatch)
    finally:
        event.remove(Engine, "before_cursor_execute", inject)
    with closing(sqlite3.connect(path)) as connection:
        assert not connection.execute("SELECT name FROM sqlite_master WHERE name='learning_events'").fetchall()
        assert connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0007",)
    migrate(path, monkeypatch)


def test_backfill_partial_commit_resume_and_write_gate(tmp_path, monkeypatch):
    from backend.review import events
    path = tmp_path / "interrupted.db"
    migrate(path, monkeypatch, "0007")
    engine = make_engine("sqlite:///" + path.as_posix())
    with writing(engine) as session:
        session.add_all(Checkin(question_id="q-old", day=day, checked=True, forgotten=False, prior_status="") for day in ("2026-11-20", "2026-11-21", "2026-11-22"))
    original_backfill, original_append = events.backfill, events.append
    monkeypatch.setattr(events, "backfill", lambda engine: None)
    migrate(path, monkeypatch)
    monkeypatch.setattr(events, "backfill", original_backfill)
    def fail(session, *args, **kwargs):
        if args[2] == "2026-11-21":
            raise RuntimeError("injected backfill interruption")
        return original_append(session, *args, **kwargs)
    monkeypatch.setattr(events, "append", fail)
    with pytest.raises(RuntimeError, match="interruption"):
        events.backfill(engine, batch_size=1)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM learning_events").scalar() == 1
    with pytest.raises(ValueError, match="回填未完成"):
        with writing(engine) as session:
            service.act(session, "q-old", "forget")
    monkeypatch.setattr(events, "append", original_append)
    assert events.backfill(engine, batch_size=1) == 2
    assert events.backfill(engine, batch_size=1) == 0
    engine.dispose()


def test_imported_backfill_facts_also_block_destructive_downgrade(tmp_path, monkeypatch):
    from backend.backup import service as backup
    source_path, target_path = tmp_path / "source.db", tmp_path / "target.db"
    migrate(source_path, monkeypatch, "0007")
    source = make_engine("sqlite:///" + source_path.as_posix())
    with writing(source) as session:
        session.add(Checkin(question_id="q-old", day="2026-11-20", checked=True, forgotten=False, prior_status=""))
    migrate(source_path, monkeypatch)
    with Session(source) as session:
        payload = backup.export(session)
    migrate(target_path, monkeypatch)
    target = make_engine("sqlite:///" + target_path.as_posix())
    with writing(target) as session:
        backup.merge(session, payload, backup.fingerprint(payload))
    with pytest.raises(RuntimeError, match="新事实|new facts"):
        migrate(target_path, monkeypatch, "0007", downgrade=True)
    source.dispose()
    target.dispose()
