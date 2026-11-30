import json
import random
import subprocess
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from backend.review import service
from backend.review.domain import summarize
from backend.review.calendar import add_days, valid_day
from backend.review.models import Checkin, ReviewSchedule
from backend.db import writing
from backend.learning.models import LearningProgress
from importer.legacy import DEMO


@pytest.fixture
def engine(public_engine):
    return public_engine


def test_python_replay_matches_existing_javascript_for_300_histories(tmp_path):
    rng = random.Random(72)
    cases = []
    for _ in range(300):
        records = {}
        for offset in sorted(rng.sample(range(160), rng.randint(1, 45))):
            day = add_days("2026-01-01", offset)
            records[day] = dict(
                checked=rng.random() < 0.85, forgotten=rng.random() < 0.2
            )
        cases.append(
            dict(records=records, today=add_days("2026-01-01", rng.randrange(170)))
        )
    input_file = tmp_path / "cases.json"
    input_file.write_text(json.dumps(cases), encoding="utf-8")
    script = "const R=require(process.argv[1]),fs=require('fs');const a=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));process.stdout.write(JSON.stringify(a.map(c=>R.summary({version:1,records:{'q-test':c.records}},'q-test',c.today))))"
    expected = json.loads(
        subprocess.check_output(
            ["node", "-e", script, str(DEMO / "review_model.js"), str(input_file)],
            text=True,
        )
    )
    assert [summarize(c["records"], c["today"]) for c in cases] == expected


def test_all_intervals_early_overdue_forget_and_undo(engine, monkeypatch):
    identity = "q-test"

    def act(day, action):
        monkeypatch.setattr(service, "today", lambda: day)
        with writing(engine) as session:
            return service.act(session, identity, action)

    days = [
        "2026-11-23",
        "2026-11-24",
        "2026-11-26",
        "2026-11-30",
        "2026-12-07",
        "2026-12-22",
        "2027-01-21",
    ]
    expected = [
        "2026-11-24",
        "2026-11-26",
        "2026-11-30",
        "2026-12-07",
        "2026-12-22",
        "2027-01-21",
        "2027-02-20",
    ]
    for day, next_day in zip(days, expected):
        assert act(day, "checkin")["review"]["nextDate"] == next_day
        assert not act(day, "checkin")["changed"]
    assert act("2027-01-22", "checkin")["review"]["nextDate"] == "2027-02-20"
    overdue = act("2027-02-25", "checkin")["review"]
    assert overdue["nextDate"] == "2027-03-27" and overdue["count"] == 9
    assert act("2027-02-25", "undo-checkin")["review"]["nextDate"] == "2027-02-20"
    with writing(engine) as session:
        session.get(LearningProgress, identity).status = "mastered"
    assert act("2027-02-25", "forget")["review"]["nextDate"] == "2027-02-26"
    assert act("2027-02-25", "checkin")["review"]["stage"] == 0
    assert act("2027-02-25", "undo-forget")["review"]["nextDate"] == "2027-03-27"
    with Session(engine) as session:
        assert session.get(LearningProgress, identity).status == "mastered"
    assert act("2027-02-25", "undo-checkin")["review"]["nextDate"] == "2027-02-20"


def test_concurrent_checkins_unique_and_transactional(engine, client, monkeypatch):
    monkeypatch.setattr(service, "today", lambda: "2026-11-23")
    identity = client.get("/api/catalog/bootstrap").json()["questions"][0]["id"]

    def call(_):
        with writing(engine) as session:
            return service.act(session, identity, "checkin")["changed"]

    with ThreadPoolExecutor(max_workers=12) as pool:
        result = list(pool.map(call, range(30)))
    assert sum(result) == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Checkin)) == 1
        assert session.get(ReviewSchedule, identity).count == 1
        with pytest.raises(IntegrityError):
            session.add(
                Checkin(
                    question_id=identity,
                    day="2026-11-23",
                    checked=True,
                    forgotten=False,
                    prior_status="",
                )
            )
            session.commit()
    with pytest.raises(RuntimeError):
        with writing(engine) as session:
            service.act(session, identity, "undo-checkin")
            raise RuntimeError("simulate failure before commit")
    with Session(engine) as session:
        assert session.get(Checkin, (identity, "2026-11-23")).checked
        assert session.get(ReviewSchedule, identity).count == 1


def test_first_undo_removes_plan_and_mastered_still_due(engine, monkeypatch):
    day = "2026-11-23"
    monkeypatch.setattr(service, "today", lambda: day)
    with writing(engine) as session:
        service.act(session, "q-test", "checkin")
    day = "2026-11-24"
    with writing(engine) as session:
        session.get(LearningProgress, "q-test").status = "mastered"
        assert service.summary(session, "q-test")["due"]
    day = "2026-11-23"
    with writing(engine) as session:
        assert (
            service.act(session, "q-test", "undo-checkin")["review"]["nextDate"] is None
        )


def test_calendar_and_default_timezone(monkeypatch):
    from backend.review import calendar
    from datetime import datetime as real_datetime, timezone

    class Clock:
        @staticmethod
        def now(tz):
            return real_datetime(2026, 12, 31, 17, 0, tzinfo=timezone.utc).astimezone(
                tz
            )

    monkeypatch.setattr(calendar, "datetime", Clock)
    monkeypatch.delenv("LEARNING_TIMEZONE", raising=False)
    assert calendar.today() == "2027-01-01"
    assert add_days("2028-02-28", 1) == "2028-02-29"
    assert not valid_day("2026-02-30") and not valid_day("2026-2-3")


def test_independent_same_day_actions_and_later_manual_mastery(engine, monkeypatch):
    monkeypatch.setattr(service, "today", lambda: "2028-02-28")
    with writing(engine) as session:
        assert not service.act(session, "q-test", "forget")["changed"]
        service.act(session, "q-test", "checkin")
        session.get(LearningProgress, "q-test").status = "mastered"
        service.act(session, "q-test", "forget")
        result = service.act(session, "q-test", "undo-checkin")["review"]
        assert result["count"] == 0 and result["forgottenToday"]
        assert session.get(LearningProgress, "q-test").status == "weak"
        service.act(session, "q-test", "checkin")
        session.get(LearningProgress, "q-test").status = "mastered"
        result = service.act(session, "q-test", "undo-forget")["review"]
        assert result["count"] == 1 and result["nextDate"] == "2028-02-29"
        assert session.get(LearningProgress, "q-test").status == "mastered"
