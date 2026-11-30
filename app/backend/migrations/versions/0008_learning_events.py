"""Frozen additive event schema; application backfill runs after schema commit."""
import hashlib
import json
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE scheduler_profiles (
        id VARCHAR PRIMARY KEY NOT NULL, config JSON NOT NULL, config_hash VARCHAR NOT NULL)""")
    config = dict(algorithm="legacy-fixed", interpreter_version=1, intervals=[1,2,4,7,15,30], historical_order="daily-flags-forget-before-checkin", historical_rating=None)
    encoded = json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    op.get_bind().exec_driver_sql("INSERT INTO scheduler_profiles VALUES (?, ?, ?)", ("legacy-fixed-v1", encoded, hashlib.sha256(encoded.encode()).hexdigest()))
    op.execute("""CREATE TABLE learning_events (
        sequence INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id VARCHAR NOT NULL UNIQUE, question_id VARCHAR NOT NULL,
        event_type VARCHAR NOT NULL CHECK(event_type IN ('legacy_checkin','legacy_forget','rating','retract')),
        occurred_at VARCHAR, recorded_at VARCHAR NOT NULL, local_day VARCHAR NOT NULL,
        timezone VARCHAR, time_precision VARCHAR NOT NULL CHECK(time_precision IN ('day','instant')),
        source VARCHAR NOT NULL, profile_id VARCHAR NOT NULL REFERENCES scheduler_profiles(id),
        bank_version_id VARCHAR, question_version_id VARCHAR, request_key VARCHAR UNIQUE,
        retracts_event_id VARCHAR UNIQUE REFERENCES learning_events(event_id), rating INTEGER,
        prior_status VARCHAR NOT NULL,
        CHECK ((event_type='rating' AND rating IS NOT NULL AND rating BETWEEN 1 AND 4) OR (event_type!='rating' AND rating IS NULL)),
        CHECK ((event_type='retract' AND retracts_event_id IS NOT NULL) OR (event_type!='retract' AND retracts_event_id IS NULL)),
        CHECK ((time_precision='day' AND occurred_at IS NULL AND timezone IS NULL) OR (time_precision='instant' AND occurred_at IS NOT NULL AND timezone IS NOT NULL)))""")
    op.execute("CREATE INDEX ix_learning_events_question_id ON learning_events(question_id)")
    op.execute("""CREATE TABLE review_requests (request_key VARCHAR PRIMARY KEY NOT NULL,
        question_id VARCHAR NOT NULL, action VARCHAR NOT NULL, result JSON NOT NULL)""")
    op.execute("""CREATE TABLE learning_event_backfill (id VARCHAR PRIMARY KEY NOT NULL,
        last_question_id VARCHAR NOT NULL, last_day VARCHAR NOT NULL, complete BOOLEAN NOT NULL,
        completed_sequence INTEGER NOT NULL DEFAULT 0)""")
    for table in ("learning_events", "scheduler_profiles", "review_requests"):
        for operation in ("UPDATE", "DELETE"):
            op.execute(f"CREATE TRIGGER {table}_immutable_{operation.lower()} BEFORE {operation} ON {table} BEGIN SELECT RAISE(ABORT, 'immutable {table}'); END")
    op.execute("""CREATE TRIGGER learning_events_retract_valid BEFORE INSERT ON learning_events
        WHEN NEW.event_type='retract' AND NOT EXISTS (
          SELECT 1 FROM learning_events e WHERE e.event_id=NEW.retracts_event_id
          AND e.question_id=NEW.question_id AND e.local_day=NEW.local_day AND e.event_type!='retract')
        BEGIN SELECT RAISE(ABORT, 'invalid retraction target'); END""")


def downgrade():
    bind = op.get_bind()
    boundary = bind.exec_driver_sql("SELECT completed_sequence FROM learning_event_backfill WHERE id='legacy-checkins-v1' AND complete=1").scalar()
    has_new = bind.exec_driver_sql("SELECT COUNT(*) FROM learning_events WHERE sequence > ? OR source!='legacy-backfill'", (boundary if boundary is not None else 0,)).scalar()
    if has_new or bind.exec_driver_sql("SELECT COUNT(*) FROM review_requests").scalar():
        raise RuntimeError("已有新事实 (new facts)，请保留事件表并功能回退；完整归档后恢复到新目录")
    for table in ("review_requests", "learning_event_backfill", "learning_events", "scheduler_profiles"):
        op.drop_table(table)
