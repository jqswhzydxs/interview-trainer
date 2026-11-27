"""Independent resume notebooks; existing catalog and history are unchanged."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "resume_documents",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.Column("analysis_version", sa.Integer(), nullable=False),
        sa.Column("prompt_version", sa.String(), nullable=False),
        sa.Column("provider", sa.String(), nullable=False),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("run_token", sa.String(), nullable=False),
        sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("excluded_source_ids", sa.JSON(), nullable=False),
    )
    op.create_table(
        "resume_analysis_topics",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "resume_id",
            sa.String(),
            sa.ForeignKey("resume_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("topic_name", sa.String(), nullable=False),
        sa.Column("topic_type", sa.String(), nullable=False),
        sa.Column("project_name", sa.String(), nullable=False),
        sa.Column("relation", sa.String(), nullable=False),
        sa.Column("evidence", sa.Text(), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("search_terms", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
    )
    op.create_table(
        "resume_directories",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "resume_id",
            sa.String(),
            sa.ForeignKey("resume_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("parent_id", sa.String()),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("generation_key", sa.String()),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.UniqueConstraint("id", "resume_id"),
        sa.UniqueConstraint("resume_id", "generation_key"),
        sa.ForeignKeyConstraint(
            ["parent_id", "resume_id"],
            ["resume_directories.id", "resume_directories.resume_id"],
        ),
    )
    op.create_table(
        "resume_questions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "resume_id",
            sa.String(),
            sa.ForeignKey("resume_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("directory_id", sa.String()),
        sa.Column("source_question_id", sa.String()),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("source_title_snapshot", sa.Text(), nullable=False),
        sa.Column("source_answer_snapshot", sa.Text(), nullable=False),
        sa.Column("source_metadata_snapshot", sa.JSON(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("match_reason", sa.Text(), nullable=False),
        sa.Column("resume_evidence", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("match_method", sa.String(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("user_modified", sa.Boolean(), nullable=False),
        sa.Column("user_organized", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.UniqueConstraint("resume_id", "source_question_id"),
        sa.ForeignKeyConstraint(
            ["directory_id", "resume_id"],
            ["resume_directories.id", "resume_directories.resume_id"],
        ),
    )
    for table in ("resume_analysis_topics", "resume_directories", "resume_questions"):
        op.create_index("ix_" + table + "_resume_id", table, ["resume_id"])


def downgrade():
    for table in (
        "resume_questions",
        "resume_directories",
        "resume_analysis_topics",
        "resume_documents",
    ):
        op.drop_table(table)
