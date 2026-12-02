"""Reproducible 1A drill in a fresh temporary directory; emits public evidence."""
import argparse
from contextlib import closing, nullcontext
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from xml.etree import ElementTree

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alembic import command
from alembic.config import Config
from sqlalchemy import delete
from sqlalchemy.orm import Session
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.review import service
from backend.review import events
from backend.review.events import backfill
from backend.review.models import Checkin, ReviewSchedule
from backend.review.replay import rebuild
from backend.learning.models import LearningProgress, AnswerView
from backend.backup import service as backup
from backend.images.full_backup import export_full, restore_full
from backend.images.storage import LocalImageStorage


def audit(path, tables=None, *, exclude_restore_context=False):
    with closing(sqlite3.connect(path)) as connection:
        if tables is None:
            tables = [r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'") if r[0] not in ("sqlite_sequence", "alembic_version")]
        return {t: dict(rows=len(rows), sha256=hashlib.sha256(json.dumps(sorted(rows, key=repr), ensure_ascii=False, default=lambda v: v.hex()).encode()).hexdigest()) for t in sorted(tables) for rows in [connection.execute('SELECT * FROM "' + t + '"' + (" WHERE key!='review:restore-v1'" if t == 'app_settings' and exclude_restore_context else '')).fetchall()]}


def audit_schema_head(path):
    with closing(sqlite3.connect(path)) as connection:
        return connection.execute('SELECT version_num FROM alembic_version').fetchone()[0]


def migrate(path, revision="head", downgrade=False):
    os.environ["DATABASE_URL"] = "sqlite:///" + path.as_posix()
    (command.downgrade if downgrade else command.upgrade)(Config(str(ROOT / "alembic.ini")), revision)


def run(folder):
    path = folder / "history.db"
    migrate(path, "0007")
    engine = make_engine("sqlite:///" + path.as_posix())
    clones = []
    try:
        with writing(engine) as session:
            session.add(LearningProgress(question_id="q-public", viewed=True, status="mastered"))
            session.add(AnswerView(question_id="q-public", day="2026-11-20"))
            session.add_all([Checkin(question_id="q-public", day="2026-11-20", checked=True, forgotten=False, prior_status=""), Checkin(question_id="q-public", day="2026-11-21", checked=True, forgotten=True, prior_status="mastered")])
            expected = service.summary(session, "q-public", "2026-11-28")
        before = audit(path)
        migrate(path)
        after = audit(path, before)
        assert before == after
        assert backfill(engine, batch_size=1) == 0
        with writing(engine) as session:
            session.execute(delete(Checkin))
            session.execute(delete(ReviewSchedule))
            rebuild(session)
            actual = service.summary(session, "q-public", "2026-11-28")
            assert expected == actual
            service.act(session, "q-public", "checkin", request_key="public-drill-checkin")
            service.act(session, "q-public", "undo-checkin", request_key="public-drill-undo")
            payload = backup.export(session)
        target_path = folder / "json-restored.db"
        migrate(target_path)
        target = make_engine("sqlite:///" + target_path.as_posix())
        clones.append(target)
        with writing(target) as session:
            backup.merge(session, payload, backup.fingerprint(payload))
            restored = backup.export(session)
            assert restored["learning"] == payload["learning"] and restored["state"] == payload["state"]
        archive = folder / "full.zip"
        export_full(SimpleNamespace(engine=engine, storage=LocalImageStorage(folder / "images")), archive)
        restored_path, _ = restore_full(archive, folder / "full-restored")
        # 1C adds exactly one destination-local authorization marker, not a source fact.
        restored_engine = make_engine('sqlite:///' + restored_path.as_posix())
        clones.append(restored_engine)
        from backend.review.restore import is_pending, status
        assert is_pending(restored_engine)
        with Session(restored_engine) as session:
            restore_context = status(session)
            assert restore_context['status'] == 'pending'
        assert audit(path) == audit(restored_path, exclude_restore_context=True)
        try:
            migrate(path, "0007", downgrade=True)
            raise AssertionError("new facts were dropped")
        except RuntimeError as error:
            blocked = str(error)
        with writing(engine) as session:
            rebuild(session)
            assert backup.export(session)["learning"] == payload["learning"]
        candidates = []
        for candidate in (folder / "backups").glob("before-migration-*.db"):
            with closing(sqlite3.connect(candidate)) as connection:
                if connection.execute("SELECT name FROM sqlite_master WHERE name='alembic_version'").fetchone() and connection.execute("SELECT version_num FROM alembic_version").fetchone() == ("0007",):
                    candidates.append(candidate)
        assert candidates
        recovered = folder / "pre-migration-restored.db"
        with closing(sqlite3.connect(candidates[0])) as source, closing(sqlite3.connect(recovered)) as destination:
            source.backup(destination)
        assert audit(recovered, before) == before
        migrate(recovered)
        migrate(recovered, "0007", downgrade=True)
        assert audit(recovered, before) == before
        migrate(recovered)
        with closing(sqlite3.connect(path)) as connection:
            integrity = connection.execute("PRAGMA integrity_check").fetchall()
            foreign_keys = connection.execute("PRAGMA foreign_key_check").fetchall()
            revision = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
        assert integrity == [("ok",)] and not foreign_keys
        return dict(dataset="public-1a-history-v1", schema_before="0007", schema_after=revision,
            fact_tables_before=before, fact_tables_after=after, unchanged_tables=len(before),
            replay_before=expected, replay_after=actual, repeated_backfill_appended=0,
            event_count=len(payload["learning"]["events"]), retraction_count=sum(e["event_type"] == "retract" for e in payload["learning"]["events"]),
            historical_day_precision_count=sum(e["time_precision"] == "day" for e in payload["learning"]["events"]),
            integrity_check=integrity, foreign_key_check=foreign_keys,
            business_json_version=payload['version'], json_lossless=True, full_zip_logical_roundtrip=True,
            destination_restore_context=restore_context, pre_migration_restore_hashes_equal=True,
            historical_only_downgrade_reupgrade=True, new_facts_downgrade_blocked=blocked,
            functional_rollback_preserves_events=True, source_and_restored_directories_distinct=True)
    finally:
        engine.dispose()
        for clone in clones:
            clone.dispose()


def verify_historical_identity(folder):
    """ACC-1A-001: old v2 archives converge without changing stored observations."""
    folder.mkdir()
    first_time = "2026-11-26T01:00:00+00:00"
    second_time = "2026-11-27T02:00:00+00:00"
    legacy = dict(format="interview-notebook-backup", version=1, state=dict(
        checkins=dict(version=1, records={"q-history": {
            "2026-11-20": dict(checked=True),
            "2026-11-28": dict(checked=True, forgotten=True, priorStatus="mastered"),
        }})))
    engines, snapshots = [], []
    try:
        for name, timestamp in (("a", first_time), ("b", second_time)):
            path = folder / (name + ".db")
            migrate(path)
            engine = make_engine("sqlite:///" + path.as_posix())
            engines.append(engine)
            with patch.object(events, "now", return_value=timestamp), writing(engine) as session:
                backup.merge(session, legacy, backup.fingerprint(legacy))
                snapshots.append(backup.export(session))
        a, b = engines
        original_a, original_b = snapshots
        historical_ids = [e["event_id"] for e in original_a["learning"]["events"]]
        assert historical_ids == [e["event_id"] for e in original_b["learning"]["events"]]
        assert {e["recorded_at"] for e in original_a["learning"]["events"]} == {first_time}
        assert {e["recorded_at"] for e in original_b["learning"]["events"]} == {second_time}
        with writing(b) as session:
            before = service.summary(session, "q-history", "2026-11-28")
            assert backup.preview(session, original_a)["newCheckins"] == 0
            backup.merge(session, original_a, backup.fingerprint(original_a))
            rebuild(session)
            after = service.summary(session, "q-history", "2026-11-28")
            assert after == before
            assert backup.export(session)["learning"] == original_b["learning"]
        with writing(a) as session:
            service.act(session, "q-history", "undo-forget", request_key="drill-undo-history")
            service.act(session, "q-added", "checkin", request_key="drill-added")
            archive = backup.export(session)
            expected = service.summary(session, "q-history", "2026-11-28")
        with writing(b) as session:
            assert backup.preview(session, archive)["newCheckins"] == 1
            backup.merge(session, archive, backup.fingerprint(archive))
            rebuild(session)
            assert service.summary(session, "q-history", "2026-11-28") == expected
            assert service.summary(session, "q-added", "2026-11-28")["count"] == 1
            merged = backup.export(session)
            assert len(merged["learning"]["events"]) == 5
            assert merged["learning"]["events"][:3] == original_b["learning"]["events"]
            assert merged["learning"]["events"][3:] == archive["learning"]["events"][3:]
            assert merged["learning"]["requests"] == archive["learning"]["requests"]
            assert backup.merge(session, archive, backup.fingerprint(archive))["repeated"]
        # Even a retracted historical fact must reject semantic changes.
        conflicting = json.loads(json.dumps(archive))
        conflicting["learning"]["events"][2]["prior_status"] = "weak"
        try:
            with writing(b) as session:
                backup.merge(session, conflicting, backup.fingerprint(conflicting))
            raise AssertionError("semantic conflict was accepted")
        except ValueError as error:
            assert str(error) == "相同事件 ID 的事实载荷冲突"
        with Session(b) as session:
            assert backup.export(session)["learning"] == merged["learning"]
        old_path = folder / "old.db"
        migrate(old_path, "0007")
        old_engine = make_engine("sqlite:///" + old_path.as_posix())
        engines.append(old_engine)
        with writing(old_engine) as session:
            session.add(Checkin(question_id="q-backfill", day="2026-11-20", checked=True, forgotten=True, prior_status="mastered"))
        with patch.object(events, "now", return_value=first_time):
            migrate(old_path)
        with Session(old_engine) as session:
            old_archive = backup.export(session)
        migrate(old_path, "0007", downgrade=True)
        with patch.object(events, "now", return_value=second_time):
            migrate(old_path)
        with writing(old_engine) as session:
            before_remerge = backup.export(session)
            assert [e["event_id"] for e in old_archive["learning"]["events"]] == [e["event_id"] for e in before_remerge["learning"]["events"]]
            assert {e["recorded_at"] for e in before_remerge["learning"]["events"]} == {second_time}
            backup.merge(session, old_archive, backup.fingerprint(old_archive))
            rebuild(session)
            assert backup.export(session)["learning"] == before_remerge["learning"]
        for engine in engines:
            with engine.connect() as connection:
                assert connection.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
                assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        return dict(
            issue="ACC-1A-001", submission_status="待统筹复验",
            comparison_contract="legacy-local-recorded-at-v1",
            schema_heads=sorted({audit_schema_head(engine.url.database) for engine in engines}),
            synthetic_recording_times=[first_time, second_time], historical_event_ids=historical_ids,
            duplicate_history_new_events=0, duplicate_history_summary_before=before,
            duplicate_history_summary_after=after, target_recorded_at_preserved=True,
            mixed_archive_events_after=5, mixed_archive_added_daily_successes=1,
            mixed_archive_retraction_preserved=True, mixed_archive_requests_preserved=True,
            repeated_merge_idempotent=True, semantic_conflict_rejected_atomically=True,
            historical_downgrade_reupgrade_original_v2_merge=True,
            integrity_check="ok", foreign_key_check=[], no_schema_change=True,
        )
    finally:
        for engine in engines:
            engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--work-dir", type=Path,
                        help="Retain all public drill databases/backups in this NEW explicit directory")
    parser.add_argument("--test-results", type=Path, action="append", default=[],
                        help="Attach actual pytest JUnit results (repeatable)")
    args = parser.parse_args()
    if args.work_dir:
        args.work_dir = args.work_dir.resolve()
        if args.work_dir.exists():
            parser.error('--work-dir must be a new directory; prior evidence is never overwritten')
        args.work_dir.mkdir(parents=True)
    prior_url, prior_clock = os.environ.get("DATABASE_URL"), service.today
    service.today = lambda: "2026-11-28"
    try:
        workspace = nullcontext(str(args.work_dir)) if args.work_dir else tempfile.TemporaryDirectory(prefix="interview-1a-drill-")
        with workspace as folder:
            report = run(Path(folder).resolve())
            report["acc_1a_001"] = verify_historical_identity(Path(folder).resolve() / "identity")
            report['work_dir'] = str(Path(folder).resolve())
            report['work_dir_retained'] = args.work_dir is not None
        report["environment"] = dict(python=platform.python_version(), sqlite=sqlite3.sqlite_version,
            packages={p: importlib.metadata.version(p) for p in ("SQLAlchemy", "alembic", "pytest", "fastapi", "pydantic")}, fsrs_installed=importlib.util.find_spec("fsrs") is not None)
        report["run_id"] = str(uuid4())
        report["executed_at_utc"] = datetime.now(timezone.utc).isoformat()
        report["test_runs"] = {}
        for path in args.test_results:
            root = ElementTree.parse(path).getroot()
            suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
            counts = {key: sum(int(s.get(key, "0")) for s in suites)
                      for key in ("tests", "failures", "errors", "skipped")}
            report["test_runs"][path.stem] = dict(
                passed=counts["tests"] - counts["failures"] - counts["errors"] - counts["skipped"],
                failed=counts["failures"] + counts["errors"], skipped=counts["skipped"],
                seconds=sum(float(s.get("time", "0")) for s in suites),
                junit_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            )
        files = [ROOT / "backend/migrations/env.py", ROOT / "backend/migration_backup.py", ROOT / "backend/migrations/versions/0008_learning_events.py", ROOT / "backend/backup/service.py", *sorted((ROOT / "backend/review").glob("*.py")), ROOT / "scripts/backfill_learning_events.py", ROOT / "scripts/verify_learning_events.py", ROOT / "tests/test_learning_events.py", ROOT / "tests/test_learning_event_migrations.py", ROOT / "tests/test_learning_event_identity.py"]
        report["code_sha256"] = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(dict(evidence=str(args.output.resolve()), unchanged_tables=report["unchanged_tables"], events=report["event_count"], checks="passed"), ensure_ascii=False))
    finally:
        service.today = prior_clock
        if prior_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prior_url


if __name__ == "__main__":
    main()
