"""Append facts; old daily flags have no inferred times, ratings or versions."""
import os
from datetime import datetime, timezone
from uuid import uuid4, uuid5, NAMESPACE_URL
from sqlalchemy import select, tuple_, func
from backend.db import writing
from backend.review.models import Checkin, LearningEvent, EventBackfill
from backend.review.scheduler_profiles import LEGACY_PROFILE_ID

BACKFILL_ID = "legacy-checkins-v1"


def now():
    return datetime.now(timezone.utc).isoformat()


def require_ready(session):
    state = session.get(EventBackfill, BACKFILL_ID)
    if not state or not state.complete:
        raise ValueError("学习事件回填未完成，请停写并重新运行迁移/回填")


def append(session, identity, kind, day, *, source="api", prior_status="", request_key=None, target=None, historical_key=None, profile_id=LEGACY_PROFILE_ID):
    from backend.knowledge.path_security import reject_reserved
    reject_reserved(session, request_key)
    historic = historical_key is not None
    event_id = str(uuid5(NAMESPACE_URL, historical_key)) if historic else str(uuid4())
    existing = session.scalar(select(LearningEvent).where(LearningEvent.event_id == event_id))
    if existing:
        return existing
    bank_version = None
    if not historic:
        from backend.catalog.models import Question
        question = session.get(Question, identity)
        bank_version = question.version_id if question else None
    timestamp = now()
    row = LearningEvent(event_id=event_id, question_id=identity, event_type=kind,
        occurred_at=None if historic else timestamp, recorded_at=timestamp, local_day=day,
        timezone=None if historic else os.getenv("LEARNING_TIMEZONE", "Asia/Singapore"),
        time_precision="day" if historic else "instant", source=source, profile_id=profile_id,
        bank_version_id=bank_version, question_version_id=None, request_key=request_key,
        retracts_event_id=target, rating=None, prior_status=prior_status)
    session.add(row)
    session.flush()
    return row


def active_events(session, identity, day, kind):
    retracted = select(LearningEvent.retracts_event_id).where(LearningEvent.event_type == "retract")
    return list(session.scalars(select(LearningEvent).where(LearningEvent.question_id == identity,
        LearningEvent.local_day == day, LearningEvent.event_type == kind,
        LearningEvent.event_id.not_in(retracted)).order_by(LearningEvent.sequence)))


def append_legacy_delta(session, identity, day, record, source):
    """Append only flags absent from the projection; v1 remains a union import."""
    from backend.review.facts import active, read_events
    independent = [e for e in active(read_events(session, identity)) if e['local_day'] == day]
    for flag, kind in (("checked", "legacy_checkin"), ("forgotten", "legacy_forget")):
        if record.get(flag) and not any(e['event_type'] == kind for e in independent):
            # A distinct import after a real undo is a new fact, not a resurrection.
            cursor = session.scalar(select(LearningEvent.sequence).where(LearningEvent.question_id == identity, LearningEvent.local_day == day).order_by(LearningEvent.sequence.desc()).limit(1)) or 0
            append(session, identity, kind, day, source=source, prior_status=record.get("prior_status", "") if flag == "forgotten" else "",
                historical_key=f"{source}:{identity}:{day}:{flag}:{cursor}")


def backfill(engine, batch_size=500):
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    count = 0
    while True:
        with writing(engine) as session:
            state = session.get(EventBackfill, BACKFILL_ID)
            if state and state.complete:
                return count
            if not state:
                state = EventBackfill(id=BACKFILL_ID, last_question_id="", last_day="", complete=False)
                session.add(state)
            rows = list(session.scalars(select(Checkin).where(tuple_(Checkin.question_id, Checkin.day) > (state.last_question_id, state.last_day)).order_by(Checkin.question_id, Checkin.day).limit(batch_size)))
            for row in rows:
                for flag, kind in (("checked", "legacy_checkin"), ("forgotten", "legacy_forget")):
                    if getattr(row, flag):
                        append(session, row.question_id, kind, row.day, source="legacy-backfill", prior_status=row.prior_status if flag == "forgotten" else "", historical_key=f"legacy-checkins-v1:{row.question_id}:{row.day}:{flag}")
                        count += 1
                state.last_question_id, state.last_day = row.question_id, row.day
            if len(rows) < batch_size:
                from backend.review.replay import records_from_events
                expected = { (r.question_id, r.day): (r.checked, r.forgotten, r.prior_status if r.forgotten else "") for r in session.scalars(select(Checkin)) if r.checked or r.forgotten }
                actual = { (q, d): (r["checked"], r["forgotten"], r["priorStatus"]) for q, days in records_from_events(session).items() for d, r in days.items() }
                if actual != expected:
                    raise ValueError("学习事件回填核对失败，保持停写")
                state.completed_sequence = session.scalar(select(func.max(LearningEvent.sequence))) or 0
                state.complete = True
