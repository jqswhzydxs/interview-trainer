from sqlalchemy import String, JSON, ForeignKey, CheckConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column
from backend.db import Base


class Checkin(Base):
    __tablename__ = "checkins"
    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    day: Mapped[str] = mapped_column(String, primary_key=True)
    checked: Mapped[bool] = mapped_column(default=False)
    forgotten: Mapped[bool] = mapped_column(default=False)
    prior_status: Mapped[str] = mapped_column(default="")


class ReviewSchedule(Base):
    __tablename__ = "review_schedules"
    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    next_date: Mapped[str | None]
    stage: Mapped[int]
    count: Mapped[int]
    last_date: Mapped[str | None]


class SchedulerProfile(Base):
    __tablename__ = "scheduler_profiles"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    config: Mapped[dict] = mapped_column(JSON)
    config_hash: Mapped[str]


class LearningEvent(Base):
    __tablename__ = "learning_events"
    __table_args__ = (
        CheckConstraint("event_type IN ('legacy_checkin','legacy_forget','rating','retract')"),
        CheckConstraint("(event_type='rating' AND rating BETWEEN 1 AND 4) OR (event_type!='rating' AND rating IS NULL)"),
        CheckConstraint("(event_type='retract' AND retracts_event_id IS NOT NULL) OR (event_type!='retract' AND retracts_event_id IS NULL)"),
        {"sqlite_autoincrement": True},
    )
    sequence: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String, unique=True)
    question_id: Mapped[str] = mapped_column(String, index=True)
    event_type: Mapped[str]
    occurred_at: Mapped[str | None]
    recorded_at: Mapped[str]
    local_day: Mapped[str]
    timezone: Mapped[str | None]
    time_precision: Mapped[str]
    source: Mapped[str]
    profile_id: Mapped[str] = mapped_column(ForeignKey("scheduler_profiles.id"))
    bank_version_id: Mapped[str | None]
    question_version_id: Mapped[str | None]
    request_key: Mapped[str | None] = mapped_column(String, unique=True)
    retracts_event_id: Mapped[str | None] = mapped_column(ForeignKey("learning_events.event_id"), unique=True)
    rating: Mapped[int | None]
    prior_status: Mapped[str] = mapped_column(default="")


class ReviewRequest(Base):
    __tablename__ = "review_requests"
    request_key: Mapped[str] = mapped_column(String, primary_key=True)
    question_id: Mapped[str]
    action: Mapped[str]
    result: Mapped[dict] = mapped_column(JSON)


class EventBackfill(Base):
    __tablename__ = "learning_event_backfill"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    last_question_id: Mapped[str]
    last_day: Mapped[str]
    complete: Mapped[bool]
    completed_sequence: Mapped[int] = mapped_column(default=0)


class ReviewCommand(Base):
    __tablename__ = "review_commands"
    __table_args__ = (CheckConstraint("length(payload_hash)=64"),)
    request_key: Mapped[str] = mapped_column(String, primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    payload_hash: Mapped[str]
    event_ids: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    receipt: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class SchedulerState(Base):
    __tablename__ = "scheduler_states"
    __table_args__ = (
        CheckConstraint("length(profile_hash)=64"),
        CheckConstraint("length(facts_hash)=64"),
        CheckConstraint("state_schema_version=1"),
        Index("ix_scheduler_states_profile", "profile_id", "question_uid"),
    )
    question_uid: Mapped[str] = mapped_column(String, primary_key=True)
    profile_hash: Mapped[str] = mapped_column(String, primary_key=True)
    facts_hash: Mapped[str] = mapped_column(String, primary_key=True)
    profile_id: Mapped[str] = mapped_column(ForeignKey("scheduler_profiles.id"))
    state_schema_version: Mapped[int]
    adapter_version: Mapped[str]
    projection_version: Mapped[str]
    snapshot_metadata: Mapped[dict] = mapped_column(JSON)
    effective_prefix: Mapped[list] = mapped_column(JSON)
    state: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class ReviewPolicyPreview(Base):
    __tablename__ = "review_policy_previews"
    __table_args__ = (
        CheckConstraint("schema_version=1"),
        CheckConstraint("length(input_hash)=64"),
        CheckConstraint("length(target_profile_hash)=64"),
        CheckConstraint("length(candidate_hash)=64"),
        CheckConstraint("length(preview_digest)=64"),
        Index("ix_review_policy_previews_expiry", "expires_at"),
    )
    preview_id: Mapped[str] = mapped_column(String, primary_key=True)
    schema_version: Mapped[int]
    input_metadata: Mapped[dict] = mapped_column(JSON)
    input_hash: Mapped[str]
    target_profile_id: Mapped[str] = mapped_column(ForeignKey("scheduler_profiles.id"))
    target_profile_hash: Mapped[str]
    candidate_hash: Mapped[str]
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str]
    expires_at: Mapped[str]
    preview_digest: Mapped[str]


class MasteryOwner(Base):
    __tablename__ = "review_mastery_owners"
    __table_args__ = (CheckConstraint("status_revision>=0"),)
    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    status_revision: Mapped[int] = mapped_column(default=0)
    status_owner: Mapped[str] = mapped_column(default="")


class MasteryGuard(Base):
    __tablename__ = "review_mastery_guards"
    __table_args__ = (CheckConstraint("status_revision>0"),)
    event_id: Mapped[str] = mapped_column(ForeignKey("learning_events.event_id"), primary_key=True)
    status_revision: Mapped[int]
