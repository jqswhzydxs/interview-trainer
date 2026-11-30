"""ACC-1A-001: independently recorded legacy facts must converge safely."""
import copy
from contextlib import contextmanager

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session

from backend.backup import service as backup
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.review import events, service
from backend.review.event_backup import check_conflicts, event_data
from backend.review.models import Checkin, LearningEvent
from backend.review.replay import rebuild

EARLIER = "2026-11-26T01:00:00+00:00"
LATER = "2026-11-27T02:00:00+00:00"


def legacy_payload():
    return dict(
        format="interview-notebook-backup", version=1,
        state=dict(checkins=dict(version=1, records={
            "q-history": {
                "2026-11-20": dict(checked=True),
                "2026-11-21": dict(checked=True, forgotten=True, priorStatus="mastered"),
            }
        })),
    )


@contextmanager
def temporary_database(path, monkeypatch, revision="head"):
    """All migrations explicitly target the pytest directory, never the default DB."""
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + path.resolve().as_posix())
    command.upgrade(Config(str(ROOT / "alembic.ini")), revision)
    engine = make_engine("sqlite:///" + path.resolve().as_posix())
    try:
        yield engine
    finally:
        engine.dispose()


def export(engine):
    with Session(engine) as session:
        return backup.export(session)


def import_v1(engine, monkeypatch, timestamp):
    monkeypatch.setattr(events, "now", lambda: timestamp)
    payload = legacy_payload()
    with writing(engine) as session:
        backup.merge(session, payload, backup.fingerprint(payload))
    return export(engine)


def test_same_v1_in_two_empty_databases_converges_without_rewriting_local_time(tmp_path, monkeypatch):
    with temporary_database(tmp_path / "a.db", monkeypatch) as a, temporary_database(tmp_path / "b.db", monkeypatch) as b:
        first = import_v1(a, monkeypatch, EARLIER)
        second = import_v1(b, monkeypatch, LATER)
        assert [e["event_id"] for e in first["learning"]["events"]] == [e["event_id"] for e in second["learning"]["events"]]
        assert {e["recorded_at"] for e in first["learning"]["events"]} == {EARLIER}
        assert {e["recorded_at"] for e in second["learning"]["events"]} == {LATER}
        with writing(b) as session:
            before = service.summary(session, "q-history", "2026-11-28")
            assert backup.preview(session, first)["newCheckins"] == 0
            backup.merge(session, first, backup.fingerprint(first))
            rebuild(session)
            assert service.summary(session, "q-history", "2026-11-28") == before
            assert before["count"] == 2 and before["nextDate"] == "2026-11-22"
        assert export(b)["learning"] == second["learning"]
        with writing(b) as session:
            assert backup.merge(session, first, backup.fingerprint(first))["repeated"]


def test_historical_downgrade_reupgrade_accepts_its_original_v2(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    with temporary_database(path, monkeypatch, "0007") as engine:
        with writing(engine) as session:
            session.add(Checkin(question_id="q-history", day="2026-11-20", checked=True, forgotten=True, prior_status="mastered"))
        monkeypatch.setattr(events, "now", lambda: EARLIER)
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        first = export(engine)
        command.downgrade(Config(str(ROOT / "alembic.ini")), "0007")
        monkeypatch.setattr(events, "now", lambda: LATER)
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        second = export(engine)
        assert [e["event_id"] for e in first["learning"]["events"]] == [e["event_id"] for e in second["learning"]["events"]]
        assert first["learning"]["events"][0]["recorded_at"] != second["learning"]["events"][0]["recorded_at"]
        with writing(engine) as session:
            before = service.summary(session, "q-history", "2026-11-28")
            backup.merge(session, first, backup.fingerprint(first))
            rebuild(session)
            assert service.summary(session, "q-history", "2026-11-28") == before
        assert export(engine)["learning"] == second["learning"]


def test_archive_with_duplicate_history_additions_and_retraction_merges_atomically(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "today", lambda: "2026-11-21")
    with temporary_database(tmp_path / "a.db", monkeypatch) as a, temporary_database(tmp_path / "b.db", monkeypatch) as b:
        original_a = import_v1(a, monkeypatch, EARLIER)
        original_b = import_v1(b, monkeypatch, LATER)
        with writing(a) as session:
            service.act(session, "q-history", "undo-forget", request_key="undo-history")
            service.act(session, "q-added", "checkin", request_key="new-question")
            expected = service.summary(session, "q-history", "2026-11-28")
        archive = export(a)
        with writing(b) as session:
            report = backup.preview(session, archive)
            assert report["newCheckins"] == 1
            backup.merge(session, archive, backup.fingerprint(archive))
            rebuild(session)
            actual = service.summary(session, "q-history", "2026-11-28")
            assert actual == expected
            assert actual["count"] == 2 and actual["nextDate"] == "2026-11-23"
            assert service.summary(session, "q-added", "2026-11-28")["count"] == 1
        merged = export(b)
        assert len(merged["learning"]["events"]) == 5
        assert merged["learning"]["events"][:3] == original_b["learning"]["events"]
        assert merged["learning"]["events"][3:] == archive["learning"]["events"][3:]
        assert merged["learning"]["requests"] == archive["learning"]["requests"]
        assert merged["learning"]["events"][3]["retracts_event_id"] == original_a["learning"]["events"][2]["event_id"]
        with writing(b) as session:
            assert backup.merge(session, archive, backup.fingerprint(archive))["repeated"]
        assert export(b)["learning"] == merged["learning"]


def test_semantic_conflict_still_rejects_whole_archive_without_partial_additions(tmp_path, monkeypatch):
    with temporary_database(tmp_path / "a.db", monkeypatch) as a, temporary_database(tmp_path / "b.db", monkeypatch) as b:
        import_v1(a, monkeypatch, EARLIER)
        original_b = import_v1(b, monkeypatch, LATER)
        with writing(a) as session:
            service.act(session, "q-added", "checkin")
        archive = export(a)
        archive["learning"]["events"][2]["prior_status"] = "weak"
        archive["state"]["checkins"]["records"]["q-history"]["2026-11-21"]["priorStatus"] = "weak"
        with pytest.raises(ValueError, match="事实载荷冲突"):
            with writing(b) as session:
                backup.merge(session, archive, backup.fingerprint(archive))
        assert export(b)["learning"] == original_b["learning"]
        with Session(b) as session:
            assert service.summary(session, "q-added", "2026-11-28")["count"] == 0


@pytest.mark.parametrize("field,value", [
    ("question_id", "q-other"), ("local_day", "2026-11-22"),
    ("event_type", "legacy_forget"), ("prior_status", "weak"),
    ("source", "other-import"), ("profile_id", "other-profile"),
    ("bank_version_id", "other-bank"), ("question_version_id", "other-version"),
    ("request_key", "other-request"), ("retracts_event_id", "other-target"),
    ("rating", 3), ("time_precision", "instant"),
    ("occurred_at", EARLIER), ("timezone", "Asia/Singapore"),
])
def test_historical_same_id_checks_every_semantic_field(public_engine, monkeypatch, field, value):
    payload = import_v1(public_engine, monkeypatch, EARLIER)
    data = copy.deepcopy(payload["learning"]["events"][0])
    data["recorded_at"] = LATER
    data[field] = value
    with Session(public_engine) as session:
        with pytest.raises(ValueError, match="事实载荷冲突"):
            check_conflicts(session, dict(events=[data], requests=[]))


@pytest.mark.parametrize("kind", ["api", "retraction", "unknown-day-source"])
def test_recorded_time_relaxation_does_not_apply_to_other_events(public_engine, monkeypatch, kind):
    monkeypatch.setattr(events, "now", lambda: EARLIER)
    with writing(public_engine) as session:
        if kind == "unknown-day-source":
            events.append(session, "q-history", "legacy_checkin", "2026-11-20", source="other-import", historical_key="other-import-test")
        else:
            service.act(session, "q-history", "checkin")
            if kind == "retraction":
                service.act(session, "q-history", "undo-checkin")
    data = export(public_engine)["learning"]["events"][-1]
    data["recorded_at"] = LATER
    with Session(public_engine) as session:
        with pytest.raises(ValueError, match="事实载荷冲突"):
            check_conflicts(session, dict(events=[data], requests=[]))
