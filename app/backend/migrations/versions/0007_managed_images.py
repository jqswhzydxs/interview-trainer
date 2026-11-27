"""Managed image resources, provenance and recoverable ZIP uploads."""

from alembic import op

from backend.images.models import (
    ImageContext,
    ImagePackage,
    ImageReference,
    ImageResource,
)

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    # Reuse the application's verified SQLite backup before changing any schema.
    from backend.db import make_engine
    from backend.sync.repository import sqlite_backup

    engine = make_engine()
    try:
        sqlite_backup(engine, "migration-0007")
    finally:
        engine.dispose()
    for model in (ImageResource, ImageContext, ImageReference, ImagePackage):
        model.__table__.create(op.get_bind())


def downgrade():
    for model in (ImagePackage, ImageReference, ImageContext, ImageResource):
        model.__table__.drop(op.get_bind())
