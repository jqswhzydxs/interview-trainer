"""1C foundation drills use disposable databases, including the frozen 0008 reader."""
from copy import deepcopy
import importlib
import importlib.util
import json

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.config import ROOT
from backend.db import make_engine, writing
from backend.learning.models import AppSetting, LearningProgress
from backend.learning.service import progress_action
from backend.review import events
from backend.review.models import SchedulerProfile
from backend.review.offline_profiles import Profile, digest
from backend.review.scheduler_profiles import LEGACY_PROFILE_ID


def module(name):
    qualified = "backend.review." + name
    assert importlib.util.find_spec(qualified), "1C foundation module is missing: " + name
    return importlib.import_module(qualified)


def migrate(path, monkeypatch, revision="0009", *, downgrade=False):
    assert path.is_absolute() and path != ROOT / "data/study.db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + path.as_posix())
    action = command.downgrade if downgrade else command.upgrade
    action(Config(str(ROOT / "alembic.ini")), revision)


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "foundation.db"
    migrate(path, monkeypatch, "0008")
    # This foundation suite proves the frozen 1C gate at 0009. The 0010
    # preservation/refusal contract has separate knowledge migration drills.
    migrate(path, monkeypatch, "0009")
    engine = make_engine("sqlite:///" + path.as_posix())
    yield engine, path
    engine.dispose()


def test_foundation_models_match_migrated_schema(db):
    from backend.review import models
    names = {"ReviewCommand": "review_commands", "SchedulerState": "scheduler_states",
             "ReviewPolicyPreview": "review_policy_previews", "MasteryOwner": "review_mastery_owners",
             "MasteryGuard": "review_mastery_guards"}
    schema = inspect(db[0])
    for name, table in names.items():
        assert hasattr(models, name), "Missing 1C model: " + name
        model = getattr(models, name)
        assert schema.has_table(table)
        assert set(model.__table__.columns.keys()) == {c["name"] for c in schema.get_columns(table)}
    assert schema.get_pk_constraint("scheduler_states")["constrained_columns"] == ["question_uid", "profile_hash", "facts_hash"]
    assert {f["referred_table"] for f in schema.get_foreign_keys("review_mastery_guards")} == {"learning_events"}
    with db[0].connect() as connection:
        assert connection.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
        assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []


def test_registry_registers_only_frozen_profiles_idempotently(db):
    registry = module("registry")
    approved = Profile.approved()
    expected = registry.profiles()
    assert set(expected) == {"fixed", "fsrs"}
    assert registry.FSRS_PROFILE_ID == approved.id
    assert expected["fsrs"] == dict(id=approved.id, config=approved.config, config_hash=approved.config_hash)
    with writing(db[0]) as session:
        registry.initialize(session)
        registry.initialize(session)
    with Session(db[0]) as session:
        rows = list(session.scalars(select(SchedulerProfile)))
        assert {r.id for r in rows} == {LEGACY_PROFILE_ID, approved.id}
        assert registry.validate_profiles([dict(id=r.id, config=r.config, config_hash=r.config_hash) for r in rows])
        assert session.get(AppSetting, "review:policy-v1") is None
        assert session.scalar(text("SELECT count(*) FROM learning_events")) == 0
    expected["fsrs"]["config"]["parameters"][0] = 999
    assert registry.profiles()["fsrs"]["config"] == approved.config


@pytest.mark.parametrize("change", ["extra", "short-hash", "wrong-hash", "self-consistent-unknown", "unknown-id", "duplicate", "tuple", "bool-config"])
def test_registry_rejects_non_whitelisted_or_malformed_profiles(change):
    registry = module("registry")
    row = deepcopy(registry.profiles()["fsrs"])
    rows = [row]
    if change == "extra": row["extra"] = 1
    elif change == "short-hash": row["config_hash"] = row["config_hash"][:12]
    elif change == "wrong-hash": row["config_hash"] = "0" * 64
    elif change == "self-consistent-unknown":
        row["config"]["desired_retention"] = 0.8
        row["config_hash"] = digest(row["config"])
        row["id"] = Profile.create(row["config"]).id
    elif change == "unknown-id": row["id"] = "some-other-profile"
    elif change == "duplicate": rows.append(deepcopy(row))
    elif change == "tuple": rows = tuple(rows)
    elif change == "bool-config": row["config"]["state_schema_version"] = True
    with pytest.raises(ValueError): registry.validate_profiles(rows)


def test_registry_detects_corrupted_existing_row(db):
    registry = module("registry")
    row = registry.profiles()["fsrs"]
    with writing(db[0]) as session:
        session.add(SchedulerProfile(id=row["id"], config=row["config"], config_hash="0" * 64))
    with pytest.raises(ValueError, match="[Pp]rofile|配置"):
        with writing(db[0]) as session: registry.initialize(session)


def test_old_0008_schema_does_not_register_fsrs_or_touch_guard_tables(tmp_path, monkeypatch):
    registry, mastery = module("registry"), module("mastery")
    path = tmp_path / "frozen-0008.db"
    migrate(path, monkeypatch, "0008")
    engine = make_engine("sqlite:///" + path.as_posix())
    try:
        with writing(engine) as session:
            registry.initialize(session)
            progress_action(session, "q-old", "weak")
            mastery.manual_change(session, "q-old")
            mastery.claim_forget(session, "q-old", "missing-old-fact")
            assert mastery.can_restore(session, "q-old", ["missing-old-fact"]) is False
            mastery.release(session, "q-old")
            assert mastery.metadata(session) == {"owners": [], "guards": []}
        with Session(engine) as session:
            assert list(session.scalars(select(SchedulerProfile.id))) == [LEGACY_PROFILE_ID]
        assert not inspect(engine).has_table("review_mastery_owners")
    finally: engine.dispose()


def test_manual_actions_always_advance_revision_but_view_does_not(db):
    module("mastery")
    from backend.review.models import MasteryOwner
    with writing(db[0]) as session:
        for revision, action in enumerate(["clear", "weak", "weak", "mastered", "clear"], 1):
            progress_action(session, "q-status", action)
            owner = session.get(MasteryOwner, "q-status")
            assert (owner.status_revision, owner.status_owner) == (revision, "")
        progress_action(session, "q-status", "view")
        assert session.get(MasteryOwner, "q-status").status_revision == 5


def test_forget_ownership_protects_manual_clear_then_weak(db):
    mastery = module("mastery")
    from backend.review.models import MasteryOwner, MasteryGuard
    with writing(db[0]) as session:
        progress_action(session, "q-status", "mastered")
        event = events.append(session, "q-status", "legacy_forget", "2026-11-29", prior_status="mastered")
        session.get(LearningProgress, "q-status").status = "weak"
        mastery.claim_forget(session, "q-status", event.event_id)
        owner = session.get(MasteryOwner, "q-status")
        assert owner.status_revision == 2 and owner.status_owner == event.event_id
        assert session.get(MasteryGuard, event.event_id).status_revision == 2
        assert mastery.can_restore(session, "q-status", [event.event_id]) is True
        assert mastery.can_restore(session, "q-status", ["another-forget"]) is False
        progress_action(session, "q-status", "clear")
        progress_action(session, "q-status", "weak")
        assert mastery.can_restore(session, "q-status", [event.event_id]) is False
        assert session.get(LearningProgress, "q-status").status == "weak"
        assert session.get(MasteryGuard, event.event_id).status_revision == 2


def test_restore_release_and_unowned_historical_forget(db):
    mastery = module("mastery")
    from backend.review.models import MasteryOwner
    with writing(db[0]) as session:
        assert mastery.can_restore(session, "q-status", []) is False
        old = events.append(session, "q-status", "legacy_forget", "2026-11-28", source="legacy-backfill", historical_key="old")
        assert mastery.can_restore(session, "q-status", [old.event_id]) is False
        new = events.append(session, "q-status", "legacy_forget", "2026-11-29")
        mastery.claim_forget(session, "q-status", new.event_id)
        assert mastery.can_restore(session, "q-status", [old.event_id, new.event_id]) is True
        mastery.release(session, "q-status")
        owner = session.get(MasteryOwner, "q-status")
        assert (owner.status_revision, owner.status_owner) == (2, "")
        assert mastery.can_restore(session, "q-status", [new.event_id]) is False


def test_mastery_metadata_is_sorted_detached_and_includes_historical_guards(db):
    mastery = module("mastery")
    with writing(db[0]) as session:
        for identity in ("q-z", "q-a"):
            event = events.append(session, identity, "legacy_forget", "2026-11-29")
            mastery.claim_forget(session, identity, event.event_id)
        mastery.manual_change(session, "q-z")
        snapshot = mastery.metadata(session)
        assert [o["question_id"] for o in snapshot["owners"]] == ["q-a", "q-z"]
        assert snapshot["owners"][1] == dict(question_id="q-z", status_revision=2, status_owner="")
        assert [g["event_id"] for g in snapshot["guards"]] == sorted(g["event_id"] for g in snapshot["guards"])
        assert len(snapshot["guards"]) == 2
        snapshot["owners"][0]["status_revision"] = 999
        assert mastery.metadata(session)["owners"][0]["status_revision"] == 1


def test_guard_revision_mismatch_never_authorizes_restore(db):
    mastery = module("mastery")
    from backend.review.models import MasteryOwner
    with writing(db[0]) as session:
        event = events.append(session, "q-status", "legacy_forget", "2026-11-29")
        mastery.claim_forget(session, "q-status", event.event_id)
        session.get(MasteryOwner, "q-status").status_revision += 1
        assert mastery.can_restore(session, "q-status", [event.event_id]) is False


def test_0009_ddl_failure_rolls_back_and_is_retryable(tmp_path, monkeypatch):
    from sqlalchemy import event
    from sqlalchemy.engine import Engine
    path = tmp_path / "failure.db"
    migrate(path, monkeypatch, "0008")
    engine = make_engine("sqlite:///" + path.as_posix())
    with writing(engine) as session:
        events.append(session, "q-old", "legacy_checkin", "2026-11-28")
    def inject(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("CREATE TABLE review_mastery_guards"):
            raise RuntimeError("injected 0009 DDL failure")
    event.listen(Engine, "before_cursor_execute", inject)
    try:
        with pytest.raises(RuntimeError, match="injected 0009"):
            migrate(path, monkeypatch)
    finally:
        event.remove(Engine, "before_cursor_execute", inject)
    with engine.connect() as connection:
        assert connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0008"
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM learning_events").scalar() == 1
    assert not inspect(engine).has_table("review_commands")
    migrate(path, monkeypatch)
    assert inspect(engine).has_table("review_mastery_guards")
    engine.dispose()


@pytest.mark.parametrize("kind,identity", [("legacy_checkin", "q-status"), ("legacy_forget", "q-other")])
def test_forget_claim_requires_correct_local_legacy_fact(db, kind, identity):
    mastery = module("mastery")
    with pytest.raises(ValueError):
        with writing(db[0]) as session:
            event = events.append(session, identity, kind, "2026-11-29")
            mastery.claim_forget(session, "q-status", event.event_id)
    with db[0].connect() as connection:
        assert connection.exec_driver_sql("SELECT COUNT(*) FROM learning_events").scalar() == 0


@pytest.mark.parametrize("table,operation", [("review_commands", "UPDATE"), ("review_commands", "DELETE"), ("review_mastery_guards", "UPDATE"), ("review_mastery_guards", "DELETE")])
def test_new_command_and_guard_facts_are_immutable(db, table, operation):
    registry, mastery = module("registry"), module("mastery")
    from backend.review.models import ReviewCommand
    with writing(db[0]) as session:
        registry.initialize(session)
        event = events.append(session, "q-status", "legacy_forget", "2026-11-29")
        mastery.claim_forget(session, "q-status", event.event_id)
        session.add(ReviewCommand(request_key="command", payload={}, payload_hash="0" * 64, event_ids=[], result={}, receipt=None))
    sql = f"DELETE FROM {table}" if operation == "DELETE" else f"UPDATE {table} SET " + ("payload_hash='" + "1" * 64 + "'" if table == "review_commands" else "status_revision=99")
    with pytest.raises(IntegrityError, match="immutable"):
        with writing(db[0]) as session: session.execute(text(sql))


def test_pure_legacy_empty_auxiliary_downgrade_keeps_legacy_facts(db, monkeypatch):
    with writing(db[0]) as session:
        events.append(session, "q-old", "legacy_checkin", "2026-11-28")
    with db[0].connect() as connection:
        before = connection.exec_driver_sql("SELECT * FROM learning_events").all()
    migrate(db[1], monkeypatch, "0008", downgrade=True)
    assert not inspect(db[0]).has_table("review_commands")
    with db[0].connect() as connection:
        assert connection.exec_driver_sql("SELECT * FROM learning_events").all() == before
        assert connection.exec_driver_sql("SELECT count(*) FROM scheduler_profiles").scalar() == 1
    migrate(db[1], monkeypatch)


@pytest.mark.parametrize("fact", ["command", "guard", "rating", "active-policy"])
def test_downgrade_refuses_new_facts_or_active_nonfixed_policy(db, monkeypatch, fact):
    registry, mastery = module("registry"), module("mastery")
    from backend.review.models import LearningEvent, ReviewCommand
    with writing(db[0]) as session:
        registry.initialize(session)
        if fact == "command":
            session.add(ReviewCommand(request_key="command", payload={}, payload_hash="0" * 64, event_ids=[], result={}, receipt=None))
        elif fact == "guard":
            event = events.append(session, "q-status", "legacy_forget", "2026-11-29")
            mastery.claim_forget(session, "q-status", event.event_id)
        elif fact == "rating":
            session.add(LearningEvent(event_id="rating", question_id="q-status", event_type="rating", occurred_at="2026-11-29T00:00:00+00:00", recorded_at="2026-11-29T00:00:00+00:00", local_day="2026-11-29", timezone="Asia/Singapore", time_precision="instant", source="api", profile_id=registry.FSRS_PROFILE_ID, rating=3, prior_status=""))
        else:
            row = registry.profiles()["fsrs"]
            session.add(AppSetting(key="review:policy-v1", value=dict(profile_id=row["id"], profile_hash=row["config_hash"], policy_revision=1)))
    with pytest.raises(RuntimeError, match="新事实|new facts|fixed|策略"):
        migrate(db[1], monkeypatch, "0008", downgrade=True)
    assert inspect(db[0]).has_table("review_commands")
    with db[0].connect() as connection:
        assert connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar() == "0009"
