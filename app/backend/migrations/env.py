from alembic import context
from backend.db import Base, make_engine
import backend.models

if context.is_offline_mode():
    from backend.config import database_url

    context.configure(
        url=database_url(), target_metadata=Base.metadata, literal_binds=True
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    from backend.migration_backup import backup_before_migration
    engine = make_engine()
    try:
        backup_before_migration(engine)
        with engine.connect() as connection:
            # Python sqlite3 does not begin a transaction for DDL by default.
            # An explicit reservation makes a failed schema upgrade fully retryable.
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            if connection.exec_driver_sql('PRAGMA foreign_key_check').fetchone() is not None:
                raise ValueError('迁移前数据库外键校验失败；未修改 schema，请从完整备份恢复')
            context.configure(
                connection=connection, target_metadata=Base.metadata, render_as_batch=True
            )
            with context.begin_transaction():
                context.run_migrations()
            connection.commit()
        # Deliberately outside the frozen DDL migration: resumable application work.
        from sqlalchemy import inspect
        if inspect(engine).has_table("learning_event_backfill"):
            from backend.review.events import backfill
            backfill(engine)
    finally:
        engine.dispose()
