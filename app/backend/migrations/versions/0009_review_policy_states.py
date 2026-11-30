"""Frozen additive 1C command, derived-state and mastery ownership schema."""
import json

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE review_commands (
        request_key TEXT PRIMARY KEY NOT NULL,
        payload JSON NOT NULL,
        payload_hash TEXT NOT NULL CHECK (length(payload_hash)=64),
        event_ids JSON NOT NULL,
        result JSON NOT NULL,
        receipt JSON)""")
    op.execute("""CREATE TABLE scheduler_states (
        question_uid TEXT NOT NULL,
        profile_hash TEXT NOT NULL CHECK (length(profile_hash)=64),
        facts_hash TEXT NOT NULL CHECK (length(facts_hash)=64),
        profile_id TEXT NOT NULL REFERENCES scheduler_profiles(id),
        state_schema_version INTEGER NOT NULL CHECK (state_schema_version=1),
        adapter_version TEXT NOT NULL,
        projection_version TEXT NOT NULL,
        snapshot_metadata JSON NOT NULL,
        effective_prefix JSON NOT NULL,
        state JSON,
        PRIMARY KEY (question_uid, profile_hash, facts_hash))""")
    op.execute("CREATE INDEX ix_scheduler_states_profile ON scheduler_states(profile_id, question_uid)")
    op.execute("""CREATE TABLE review_policy_previews (
        preview_id TEXT PRIMARY KEY NOT NULL,
        schema_version INTEGER NOT NULL CHECK (schema_version=1),
        input_metadata JSON NOT NULL,
        input_hash TEXT NOT NULL CHECK (length(input_hash)=64),
        target_profile_id TEXT NOT NULL REFERENCES scheduler_profiles(id),
        target_profile_hash TEXT NOT NULL CHECK (length(target_profile_hash)=64),
        candidate_hash TEXT NOT NULL CHECK (length(candidate_hash)=64),
        result JSON NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        preview_digest TEXT NOT NULL CHECK (length(preview_digest)=64))""")
    op.execute("CREATE INDEX ix_review_policy_previews_expiry ON review_policy_previews(expires_at)")
    op.execute("""CREATE TABLE review_mastery_owners (
        question_id TEXT PRIMARY KEY NOT NULL,
        status_revision INTEGER NOT NULL CHECK (status_revision>=0),
        status_owner TEXT NOT NULL)""")
    op.execute("""CREATE TABLE review_mastery_guards (
        event_id TEXT PRIMARY KEY NOT NULL REFERENCES learning_events(event_id),
        status_revision INTEGER NOT NULL CHECK (status_revision>0))""")
    for table in ("review_commands", "review_mastery_guards"):
        for operation in ("UPDATE", "DELETE"):
            op.execute(f"CREATE TRIGGER {table}_immutable_{operation.lower()} BEFORE {operation} ON {table} BEGIN SELECT RAISE(ABORT, 'immutable {table}'); END")


def downgrade():
    bind = op.get_bind()
    if bind.exec_driver_sql("SELECT 1 FROM scheduler_profiles WHERE id!='legacy-fixed-v1' LIMIT 1").scalar():
        raise RuntimeError("已有非 legacy 配置 (profile)，旧读取器不兼容，请保留 schema 并功能回退 fixed")
    # Never remove original event/profile facts. Derived rows must first be
    # explicitly archived/cleared, rather than being discarded by downgrade.
    for table in ("review_commands", "review_mastery_guards", "review_mastery_owners",
                  "scheduler_states", "review_policy_previews"):
        if bind.exec_driver_sql(f"SELECT COUNT(*) FROM {table}").scalar():
            raise RuntimeError("已有新事实 (new facts) 或辅助状态，请保留 schema 并功能回退")
    if bind.exec_driver_sql("SELECT COUNT(*) FROM learning_events WHERE event_type='rating' OR profile_id!='legacy-fixed-v1'").scalar():
        raise RuntimeError("已有新事实 (new facts)，请保留 schema 并功能回退")
    raw_policy = bind.exec_driver_sql("SELECT value FROM app_settings WHERE key='review:policy-v1'").scalar()
    if raw_policy is not None:
        try:
            policy = json.loads(raw_policy)
            fixed = type(policy) is dict and policy.get("profile_id") == "legacy-fixed-v1"
        except (TypeError, ValueError):
            fixed = False
        if not fixed:
            raise RuntimeError("活动策略不是 fixed，请先完成可验证的功能回退")
    for table in ("review_mastery_guards", "review_mastery_owners", "review_policy_previews",
                  "scheduler_states", "review_commands"):
        op.drop_table(table)
