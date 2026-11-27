"""Async preview revisions and separated immutable/computed sync staging.

Adds the decision/preview revision counters used to reject stale background
results, and a dedicated table for the computed preview payload so that saving
a human decision no longer rewrites the immutable scan staging (manifest, raw
Markdown and parsed candidates).

Nothing in the learning, review or catalog-publish path is changed.
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("sync_runs", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "decision_revision",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
        batch_op.add_column(
            sa.Column(
                "preview_revision",
                sa.Integer(),
                nullable=False,
                server_default="0",
            )
        )
    op.create_table(
        "sync_previews",
        sa.Column(
            "run_id",
            sa.String(),
            sa.ForeignKey("sync_runs.id"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
        sa.Column("report", sa.JSON(), nullable=False),
        sa.Column("computed_at", sa.String(), nullable=False),
    )
    # A change record is upserted by its stable key instead of being deleted and
    # re-inserted for every decision.
    op.create_index(
        "ix_sync_changes_run_key",
        "sync_changes",
        ["run_id", "key"],
        unique=True,
    )


def downgrade():
    op.drop_index("ix_sync_changes_run_key", table_name="sync_changes")
    op.drop_table("sync_previews")
    with op.batch_alter_table("sync_runs", schema=None) as batch_op:
        batch_op.drop_column("preview_revision")
        batch_op.drop_column("decision_revision")
