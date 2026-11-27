"""Private Markdown question imports, separate from the shared catalog."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "resume_documents",
        sa.Column("source_kind", sa.String(), server_default="resume", nullable=False),
    )
    op.create_table(
        "resume_question_imports",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "resume_id",
            sa.String(),
            sa.ForeignKey("resume_documents.id", ondelete="CASCADE"),
        ),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("sha256", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("items", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_resume_question_imports_resume_id", "resume_question_imports", ["resume_id"]
    )


def downgrade():
    op.drop_table("resume_question_imports")
    op.drop_column("resume_documents", "source_kind")
