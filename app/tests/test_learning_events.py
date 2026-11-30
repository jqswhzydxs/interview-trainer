"""Public event contracts: facts survive undo, retries, rebuild and backup."""
from concurrent.futures import ThreadPoolExecutor
import copy

import pytest
from sqlalchemy import select, func, delete, text
from sqlalchemy.orm import Session

from backend.db import writing
from backend.review import service
from backend.review.models import Checkin, ReviewSchedule
from backend.learning.models import LearningProgress


@pytest.fixture
def engine(public_engine):
    return public_engine


def facts(engine):
    with engine.connect() as connection:
        return [dict(r) for r in connection.execute(text("SELECT * FROM learning_events ORDER BY sequence")).mappings()]


def test_actions_append_retractions_and_rebuild_all_derived_rows(engine, monkeypatch):
    from backend.review.replay import rebuild
    monkeypatch.setattr(service, "today", lambda: "2028-02-28")
    with writing(engine) as session:
        service.act(session, "q-test", "checkin")
        session.get(LearningProgress, "q-test").status = "mastered"
        service.act(session, "q-test", "forget")
        service.act(session, "q-test", "undo-checkin")
        assert service.act(session, "q-test", "checkin")["review"]["nextDate"] == "2028-02-29"
        service.act(session, "q-test", "undo-forget")
        before = service.records_for(session, "q-test"), service.summary(session, "q-test")
    rows = facts(engine)
    assert [r["event_type"] for r in rows] == ["legacy_checkin", "legacy_forget", "retract", "legacy_checkin", "retract"]
    assert rows[2]["retracts_event_id"] == rows[0]["event_id"]
    assert rows[4]["retracts_event_id"] == rows[1]["event_id"]
    assert all(r["rating"] is None and r["occurred_at"] and r["timezone"] == "Asia/Singapore" for r in rows)
    with writing(engine) as session:
        session.execute(delete(Checkin))
        session.execute(delete(ReviewSchedule))
        rebuild(session)
        assert (service.records_for(session, "q-test"), service.summary(session, "q-test")) == before
        assert session.get(ReviewSchedule, "q-test").count == 1
        assert session.get(LearningProgress, "q-test").status == "mastered"
    assert facts(engine) == rows


def test_request_idempotency_conflicts_noops_and_concurrent_actions(engine, client, monkeypatch):
    monkeypatch.setattr(service, "today", lambda: "2026-11-28")
    identity = client.get("/api/catalog/bootstrap").json()["questions"][0]["id"]
    url = "/api/review/" + identity
    body = dict(action="checkin", request_key="same-request")
    def call(_):
        return client.post(url, json=body)
    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(call, range(30)))
    assert all(r.status_code == 200 for r in results)
    assert len(facts(engine)) == 1
    assert client.post(url, json=dict(action="forget", request_key="same-request")).status_code == 409
    assert client.post(url, json=dict(action="checkin", request_key="noop")).json()["changed"] is False
    client.post(url, json=dict(action="undo-checkin", request_key="undo")).raise_for_status()
    assert client.post(url, json=dict(action="checkin", request_key="noop")).json()["changed"] is False
    # A prior success makes forget legal whichever concurrent request wins the lock.
    monkeypatch.setattr(service, "today", lambda: "2026-11-27")
    with writing(engine) as session:
        service.act(session, identity, "checkin")
    monkeypatch.setattr(service, "today", lambda: "2026-11-28")
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lambda action: client.post(url, json=dict(action=action, request_key=action)), ["checkin", "forget"]))
    with Session(engine) as session:
        row = session.get(Checkin, (identity, "2026-11-28"))
        assert row.checked and row.forgotten


def test_failure_rolls_back_facts_projection_schedule_and_receipt(engine, monkeypatch):
    monkeypatch.setattr(service, "today", lambda: "2026-11-28")
    with pytest.raises(RuntimeError):
        with writing(engine) as session:
            service.act(session, "q-test", "checkin", request_key="retry")
            session.flush()
            raise RuntimeError("failure before commit")
    assert facts(engine) == []
    with Session(engine) as session:
        assert session.get(Checkin, ("q-test", "2026-11-28")) is None
        assert session.get(ReviewSchedule, "q-test") is None
    with writing(engine) as session:
        assert service.act(session, "q-test", "checkin", request_key="retry")["changed"]
    assert len(facts(engine)) == 1


def test_events_profiles_and_receipts_are_immutable(engine):
    with writing(engine) as session:
        service.act(session, "q-test", "checkin", request_key="immutable")
    for statement in ["DELETE FROM learning_events", "UPDATE learning_events SET rating=3", "DELETE FROM scheduler_profiles", "UPDATE review_requests SET action='forget'"]:
        with pytest.raises(Exception, match="immutable"):
            with writing(engine) as session:
                session.execute(text(statement))


def test_v2_roundtrip_preserves_events_retractions_and_v1_incremental_union(engine, tmp_path, monkeypatch):
    from backend.backup import service as backup
    from backend.db import make_engine
    from alembic import command
    from alembic.config import Config
    from backend.config import ROOT
    monkeypatch.setattr(service, "today", lambda: "2026-11-28")
    with writing(engine) as session:
        service.act(session, "q-removed", "checkin", request_key="a")
        service.act(session, "q-removed", "forget", request_key="b")
        service.act(session, "q-removed", "undo-checkin", request_key="c")
        payload = backup.export(session)
        assert payload["version"] == 3
    target_path = tmp_path / "restored.db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + target_path.as_posix())
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    target = make_engine("sqlite:///" + target_path.as_posix())
    try:
        with writing(target) as session:
            backup.merge(session, payload, backup.fingerprint(payload))
            restored = backup.export(session)
            assert restored["learning"] == payload["learning"]
            # JSON merges preserve the source guard as history, never its local ownership.
            expected_state = copy.deepcopy(payload["state"])
            for p in expected_state['progress'].values():
                p['status_owner'] = ''
            assert restored["state"] == expected_state
            assert backup.merge(session, restored, backup.fingerprint(restored))["newCheckins"] == 0
        damaged = copy.deepcopy(payload)
        damaged["learning"]["events"][0]["rating"] = 4
        with pytest.raises(ValueError):
            with writing(target) as session:
                backup.merge(session, damaged, backup.fingerprint(damaged))
        v1 = dict(format="interview-notebook-backup", version=1, state=dict(checkins=dict(version=1, records={"q-removed": {"2026-11-28": dict(checked=True)}})))
        with writing(target) as session:
            backup.merge(session, v1, backup.fingerprint(v1))
            assert service.summary(session, "q-removed")["count"] == 1
        assert len(facts(target)) == 4
    finally:
        target.dispose()


def test_v2_rejects_request_receipt_that_does_not_match_its_fact(engine):
    from backend.backup import service as backup
    with writing(engine) as session:
        service.act(session, "q-test", "checkin", request_key="actual")
        payload = backup.export(session)
    payload["learning"]["requests"][0]["action"] = "forget"
    with Session(engine) as session:
        # Validate independently of conflicts with an existing local receipt.
        from backend.review.event_backup_v3 import validate
        with pytest.raises(ValueError, match="请求.*事实|事实.*请求"):
            validate(payload["learning"])


def test_rebuild_retains_zero_count_schedule_after_all_facts_retracted(engine):
    from backend.review.replay import rebuild
    with writing(engine) as session:
        service.act(session, "q-test", "checkin")
        service.act(session, "q-test", "undo-checkin")
        row = session.get(ReviewSchedule, "q-test")
        expected = (row.next_date, row.stage, row.count, row.last_date)
        session.execute(delete(Checkin))
        session.execute(delete(ReviewSchedule))
        rebuild(session)
        row = session.get(ReviewSchedule, "q-test")
        assert row is not None
        assert (row.next_date, row.stage, row.count, row.last_date) == expected


@pytest.mark.parametrize("action,flag", [("checkin", "checked"), ("forget", "forgotten")])
def test_undo_after_merging_independent_same_day_facts_replays_consistently(engine, action, flag):
    from uuid import uuid4
    from backend.backup import service as backup
    from backend.review.replay import rebuild
    with writing(engine) as session:
        service.act(session, "q-test", "checkin")
        if action == "forget":
            service.act(session, "q-test", "forget")
        payload = backup.export(session)
        old_id = payload["learning"]["events"][-1]["event_id"]
        new_id = str(uuid4())
        payload["learning"]["events"][-1]["event_id"] = new_id
        for guard in payload['learning']['mastery_guards']:
            if guard['event_id'] == old_id: guard['event_id'] = new_id
        for p in payload['state']['progress'].values():
            if p['status_owner'] == old_id: p['status_owner'] = new_id
        backup.merge(session, payload, backup.fingerprint(payload))
        assert service.act(session, "q-test", "undo-" + action, request_key="undo-merged")["changed"]
        day = service.today()
        assert not service.records_for(session, "q-test").get(day, {}).get(flag, False)
        rebuild(session)
        assert not service.records_for(session, "q-test").get(day, {}).get(flag, False)
        # The merged facts and all individual retractions remain valid lossless data.
        from backend.review.event_backup_v3 import validate
        validate(backup.export(session)["learning"])


def test_v2_verifies_config_hash_instead_of_python_boolean_integer_equality(engine):
    from backend.backup import service as backup
    from backend.review.event_backup import validate
    with Session(engine) as session:
        learning = copy.deepcopy(backup.export(session)["learning"])
        learning = {k: learning[k] for k in ('profiles', 'events', 'requests')}
    learning["profiles"][0]["config"]["intervals"][0] = True
    with pytest.raises(ValueError, match="配置"):
        validate(learning)


def test_preview_of_old_v2_backup_respects_later_local_retractions(engine):
    from backend.backup import service as backup
    with writing(engine) as session:
        service.act(session, "q-test", "checkin")
        old = backup.export(session)
        service.act(session, "q-test", "undo-checkin")
        report = backup.preview(session, old)
        assert report["newCheckins"] == 0
        backup.merge(session, old, backup.fingerprint(old))
        assert service.summary(session, "q-test")["count"] == 0


def test_idempotent_api_retry_survives_question_retirement(engine, client):
    from backend.catalog.models import Question
    identity = client.get("/api/catalog/bootstrap").json()["questions"][0]["id"]
    body = dict(action="checkin", request_key="before-retirement")
    original = client.post("/api/review/" + identity, json=body)
    assert original.status_code == 200
    with writing(engine) as session:
        session.get(Question, identity).active = False
    retry = client.post("/api/review/" + identity, json=body)
    assert retry.status_code == 200 and retry.json() == original.json()
    assert client.post("/api/review/q-unknown", json=body).status_code == 409
    assert client.post("/api/review/" + identity, json=dict(action="checkin", request_key="new-after-retirement")).status_code == 422


def test_v1_checked_only_stale_prior_status_can_export_and_reimport_v2(engine):
    from backend.backup import service as backup
    payload = dict(format="interview-notebook-backup", version=1, state=dict(checkins=dict(version=1, records={"q-test": {"2026-11-20": dict(checked=True, priorStatus="mastered")}})))
    with writing(engine) as session:
        backup.merge(session, payload, backup.fingerprint(payload))
        exported = backup.export(session)
        assert backup.normalize(exported)["records"]["q-test"]["2026-11-20"]["prior_status"] == ""
        assert not backup.merge(session, exported, backup.fingerprint(exported))["newCheckins"]
