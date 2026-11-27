"""AI drafts and compatible structured question fields; no learning data changes."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "questions",
        sa.Column("kind", sa.String(), nullable=False, server_default="knowledge"),
    )
    op.add_column(
        "questions",
        sa.Column("details", sa.JSON(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "ai_import_documents",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("registered_key", sa.String()),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_table(
        "ai_import_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "document_id",
            sa.String(),
            sa.ForeignKey("ai_import_documents.id"),
            nullable=False,
        ),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("base_version", sa.String(), nullable=False),
        sa.Column("target_version", sa.String()),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("registered_key", sa.String()),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("original_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("allow_generation", sa.Boolean(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("prompt_version", sa.String(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("parsed_at", sa.String()),
        sa.Column("error", sa.String()),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("owner_pid", sa.Integer()),
        sa.Column("summary", sa.JSON(), nullable=False),
    )
    op.create_index("ix_ai_import_runs_document_id", "ai_import_runs", ["document_id"])
    op.create_table(
        "ai_import_items",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "run_id", sa.String(), sa.ForeignKey("ai_import_runs.id"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("data", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("resolution", sa.JSON(), nullable=False),
        sa.Column("generated_confirmed", sa.Boolean(), nullable=False),
        sa.Column("warnings_confirmed", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_ai_import_items_run_id", "ai_import_items", ["run_id"])
    op.create_table(
        "ai_import_decisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "run_id", sa.String(), sa.ForeignKey("ai_import_runs.id"), nullable=False
        ),
        sa.Column("item_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    op.create_index("ix_ai_import_decisions_run_id", "ai_import_decisions", ["run_id"])


def downgrade():
    for table in (
        "ai_import_decisions",
        "ai_import_items",
        "ai_import_runs",
        "ai_import_documents",
    ):
        op.drop_table(table)
    op.drop_column("questions", "details")
    op.drop_column("questions", "kind")
