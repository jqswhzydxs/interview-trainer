from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session
from backend.config import database_url


class Base(DeclarativeBase):
    pass


def make_engine(url=None):
    engine = create_engine(
        url or database_url(), connect_args={"check_same_thread": False, "timeout": 30}
    )

    @event.listens_for(engine, "connect")
    def configure(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=30000")

    return engine


@contextmanager
def writing(engine):
    # Acquire SQLite's write reservation before reading. Competing requests serialize,
    # so history, mastery and the materialized review plan commit together.
    with Session(engine) as session:
        try:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            yield session
            session.commit()
        except BaseException:
            session.rollback()
            raise
