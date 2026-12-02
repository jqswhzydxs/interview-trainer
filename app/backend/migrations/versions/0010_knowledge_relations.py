"""Frozen additive 2A identities, reviewed revisions and releases."""
from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None

TABLES = (
    'knowledge_entities', 'knowledge_entity_revisions', 'knowledge_relations',
    'knowledge_relation_revisions', 'knowledge_reviews', 'knowledge_releases',
    'knowledge_release_members', 'knowledge_operation_receipts',
)


def upgrade():
    op.execute("""CREATE TABLE knowledge_scopes (
        key TEXT PRIMARY KEY NOT NULL,
        owner_resume_id TEXT REFERENCES resume_documents(id) ON DELETE CASCADE,
        active_release_id TEXT REFERENCES knowledge_releases(id) DEFERRABLE INITIALLY DEFERRED,
        head_revision INTEGER NOT NULL DEFAULT 0 CHECK(head_revision>=0),
        CHECK((key='public' AND owner_resume_id IS NULL) OR
              (owner_resume_id IS NOT NULL AND key='resume:'||owner_resume_id)))""")
    op.execute("""CREATE TABLE knowledge_entities (
        id TEXT PRIMARY KEY NOT NULL,
        scope TEXT NOT NULL REFERENCES knowledge_scopes(key) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK(kind IN ('knowledge','question','resume_question','project','requirement')),
        external_id TEXT,
        UNIQUE(scope,kind,external_id))""")
    for name, parent in (('entity','entities'), ('relation','relations')):
        if name == 'relation':
            op.execute("""CREATE TABLE knowledge_relations (
                id TEXT PRIMARY KEY NOT NULL,
                scope TEXT NOT NULL REFERENCES knowledge_scopes(key) ON DELETE CASCADE,
                type TEXT NOT NULL CHECK(type IN ('covers','prerequisite','related_to')),
                from_id TEXT NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
                to_id TEXT NOT NULL REFERENCES knowledge_entities(id) ON DELETE CASCADE,
                CHECK(from_id!=to_id))""")
        table = f'knowledge_{name}_revisions'
        op.execute(f"""CREATE TABLE {table} (
            id TEXT PRIMARY KEY NOT NULL,
            scope TEXT NOT NULL REFERENCES knowledge_scopes(key) ON DELETE CASCADE,
            {name}_id TEXT NOT NULL REFERENCES knowledge_{parent}(id) ON DELETE CASCADE,
            parent_id TEXT REFERENCES {table}(id) ON DELETE CASCADE,
            ordinal INTEGER NOT NULL CHECK(ordinal>0),
            payload JSON NOT NULL, hash TEXT NOT NULL CHECK(length(hash)=64), created_at TEXT NOT NULL,
            UNIQUE({name}_id,ordinal))""")
    op.execute("""CREATE TABLE knowledge_reviews (
        id TEXT PRIMARY KEY NOT NULL,
        scope TEXT NOT NULL REFERENCES knowledge_scopes(key) ON DELETE CASCADE,
        entity_revision_id TEXT REFERENCES knowledge_entity_revisions(id) ON DELETE CASCADE,
        relation_revision_id TEXT REFERENCES knowledge_relation_revisions(id) ON DELETE CASCADE,
        decision TEXT NOT NULL CHECK(decision IN ('accept','reject','request_changes')),
        reviewer_label TEXT NOT NULL, actor_kind TEXT NOT NULL CHECK(actor_kind IN ('local_human_confirmation','test_simulation')),
        reason TEXT NOT NULL, expected_hash TEXT NOT NULL CHECK(length(expected_hash)=64),
        created_at TEXT NOT NULL, hash TEXT NOT NULL CHECK(length(hash)=64),
        CHECK((entity_revision_id IS NULL)!=(relation_revision_id IS NULL)))""")
    op.execute("""CREATE TABLE knowledge_releases (
        id TEXT PRIMARY KEY NOT NULL,
        scope TEXT NOT NULL REFERENCES knowledge_scopes(key) ON DELETE CASCADE,
        parent_id TEXT REFERENCES knowledge_releases(id) ON DELETE CASCADE,
        public_base_release_id TEXT REFERENCES knowledge_releases(id),
        rule_version TEXT NOT NULL, normalization_version TEXT NOT NULL,
        hash TEXT NOT NULL CHECK(length(hash)=64), created_at TEXT NOT NULL)""")
    op.execute("""CREATE TABLE knowledge_release_members (
        id TEXT PRIMARY KEY NOT NULL,
        scope TEXT NOT NULL REFERENCES knowledge_scopes(key) ON DELETE CASCADE,
        release_id TEXT NOT NULL REFERENCES knowledge_releases(id) ON DELETE CASCADE,
        entity_revision_id TEXT REFERENCES knowledge_entity_revisions(id) ON DELETE CASCADE,
        relation_revision_id TEXT REFERENCES knowledge_relation_revisions(id) ON DELETE CASCADE,
        review_id TEXT NOT NULL REFERENCES knowledge_reviews(id) ON DELETE CASCADE,
        CHECK((entity_revision_id IS NULL)!=(relation_revision_id IS NULL)),
        UNIQUE(release_id,entity_revision_id), UNIQUE(release_id,relation_revision_id))""")
    op.execute("""CREATE TABLE knowledge_operation_receipts (
        scope TEXT NOT NULL REFERENCES knowledge_scopes(key) ON DELETE CASCADE,
        request_key TEXT NOT NULL, action TEXT NOT NULL, payload JSON NOT NULL,
        payload_hash TEXT NOT NULL CHECK(length(payload_hash)=64), result JSON NOT NULL,
        PRIMARY KEY(scope,request_key))""")
    op.execute("INSERT INTO knowledge_scopes(key,head_revision) VALUES('public',0)")
    for table in TABLES:
        op.execute(f'CREATE INDEX ix_{table}_scope ON {table}(scope)')
        op.execute(f"CREATE TRIGGER {table}_immutable_update BEFORE UPDATE ON {table} BEGIN SELECT RAISE(ABORT,'immutable knowledge fact'); END")
        # A private scope may be explicitly purged with its owner. Direct child
        # deletion while the scope still exists is forbidden, including private facts.
        op.execute(f"CREATE TRIGGER {table}_immutable_delete BEFORE DELETE ON {table} WHEN EXISTS(SELECT 1 FROM knowledge_scopes WHERE key=OLD.scope) BEGIN SELECT RAISE(ABORT,'immutable knowledge fact'); END")
    op.execute("CREATE TRIGGER knowledge_public_scope_no_delete BEFORE DELETE ON knowledge_scopes WHEN OLD.key='public' BEGIN SELECT RAISE(ABORT,'public knowledge scope'); END")
    op.execute("CREATE TRIGGER knowledge_scope_identity BEFORE UPDATE OF key,owner_resume_id ON knowledge_scopes BEGIN SELECT RAISE(ABORT,'immutable scope identity'); END")


def downgrade():
    bind = op.get_bind()
    for table in TABLES:
        if bind.exec_driver_sql(f'SELECT 1 FROM {table} LIMIT 1').scalar():
            raise RuntimeError('已有知识事实，请保留schema并关闭知识入口或回退关系版本')
    if bind.exec_driver_sql("SELECT 1 FROM knowledge_scopes WHERE key!='public' OR active_release_id IS NOT NULL OR head_revision!=0 LIMIT 1").scalar():
        raise RuntimeError('已有知识范围/版本，请保留schema并功能回退')
    for table in reversed(TABLES):
        op.drop_table(table)
    op.drop_table('knowledge_scopes')
