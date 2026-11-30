"""Unique verified SQLite snapshots, before Alembic acquires a schema write lock."""
from datetime import datetime, timezone
from uuid import uuid4
from backend.sync.repository import sqlite_backup


def backup_before_migration(engine):
    name = "migration-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ-") + uuid4().hex
    return sqlite_backup(engine, name)
