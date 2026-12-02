"""Frozen additive 2B goals, immutable revisions and durable replay guards."""
import json
from uuid import uuid4
from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None
TABLES = ('learning_path_command_keys', 'learning_path_goals',
          'learning_path_goal_revisions', 'learning_path_goal_receipts')
INCARNATION_KEY = 'learning-path:incarnation-v1'


def upgrade():
    op.execute("""CREATE TABLE learning_path_command_keys (
        key_digest TEXT PRIMARY KEY NOT NULL CHECK(length(key_digest)=64 AND key_digest NOT GLOB '*[^0-9a-f]*'),
        guard_schema INTEGER NOT NULL CHECK(guard_schema=1),
        state TEXT NOT NULL CHECK(state IN ('live','retired')))""")
    op.execute("""CREATE TABLE learning_path_goals (
        id TEXT PRIMARY KEY NOT NULL, scope TEXT NOT NULL,
        owner_resume_id TEXT REFERENCES resume_documents(id) ON DELETE CASCADE,
        current_revision_id TEXT REFERENCES learning_path_goal_revisions(id) DEFERRABLE INITIALLY DEFERRED,
        revision_counter INTEGER NOT NULL CHECK(revision_counter>0),
        CHECK((scope='public' AND owner_resume_id IS NULL) OR
              (owner_resume_id IS NOT NULL AND scope='resume:'||owner_resume_id)))""")
    op.execute("""CREATE TABLE learning_path_goal_revisions (
        id TEXT PRIMARY KEY NOT NULL,
        goal_id TEXT NOT NULL REFERENCES learning_path_goals(id) ON DELETE CASCADE,
        parent_id TEXT REFERENCES learning_path_goal_revisions(id) ON DELETE CASCADE,
        ordinal INTEGER NOT NULL CHECK(ordinal>0), payload JSON NOT NULL,
        payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64), created_at TEXT NOT NULL,
        reviewer_label TEXT NOT NULL CHECK(length(trim(reviewer_label))>0),
        actor_kind TEXT NOT NULL CHECK(actor_kind IN ('local_human_confirmation','test_simulation')),
        confirmed INTEGER NOT NULL CHECK(confirmed=1), UNIQUE(goal_id,ordinal))""")
    op.execute("""CREATE TABLE learning_path_goal_receipts (
        request_key TEXT PRIMARY KEY NOT NULL CHECK(length(request_key)=36),
        key_digest TEXT NOT NULL UNIQUE REFERENCES learning_path_command_keys(key_digest),
        goal_id TEXT NOT NULL REFERENCES learning_path_goals(id) ON DELETE CASCADE,
        scope TEXT NOT NULL, action TEXT NOT NULL CHECK(action IN ('create','revise')),
        payload JSON NOT NULL, payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64), result JSON NOT NULL)""")
    op.execute('CREATE INDEX ix_learning_path_goals_scope ON learning_path_goals(scope)')
    op.execute('CREATE INDEX ix_learning_path_goal_receipts_goal ON learning_path_goal_receipts(goal_id)')
    op.execute("""CREATE TRIGGER learning_path_key_transition BEFORE UPDATE ON learning_path_command_keys
        WHEN NOT(OLD.state='live' AND NEW.state='retired' AND OLD.key_digest=NEW.key_digest
                 AND OLD.guard_schema=NEW.guard_schema)
        BEGIN SELECT RAISE(ABORT,'immutable learning path key'); END""")
    op.execute("""CREATE TRIGGER learning_path_key_no_delete BEFORE DELETE ON learning_path_command_keys
        BEGIN SELECT RAISE(ABORT,'durable learning path key'); END""")
    op.execute("""CREATE TRIGGER learning_path_goal_identity BEFORE UPDATE OF id,scope,owner_resume_id ON learning_path_goals
        BEGIN SELECT RAISE(ABORT,'immutable learning path goal identity'); END""")
    # This also covers owner FK cascades, not just the service's delete endpoint.
    op.execute("""CREATE TRIGGER learning_path_goal_retire BEFORE DELETE ON learning_path_goals
        BEGIN UPDATE learning_path_command_keys SET state='retired'
        WHERE state='live' AND key_digest IN
            (SELECT key_digest FROM learning_path_goal_receipts WHERE goal_id=OLD.id); END""")
    for table in ('learning_path_goal_revisions', 'learning_path_goal_receipts'):
        op.execute(f"CREATE TRIGGER {table}_immutable_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT,'immutable learning path fact'); END")
        op.execute(f"""CREATE TRIGGER {table}_immutable_delete BEFORE DELETE ON {table}
            WHEN EXISTS(SELECT 1 FROM learning_path_goals WHERE id=OLD.goal_id)
            BEGIN SELECT RAISE(ABORT,'immutable learning path fact'); END""")
    value = json.dumps(dict(schema_version=1, id=str(uuid4())))
    op.get_bind().exec_driver_sql('INSERT INTO app_settings(key,value) VALUES (?,?)', (INCARNATION_KEY, value))


def downgrade():
    bind = op.get_bind()
    for table in TABLES:
        if bind.exec_driver_sql(f'SELECT 1 FROM {table} LIMIT 1').scalar():
            raise RuntimeError('已有目标或持久退役占键，请保留schema并关闭路径入口')
    bind.exec_driver_sql('DELETE FROM app_settings WHERE key=?', (INCARNATION_KEY,))
    for table in reversed(TABLES):
        op.drop_table(table)
