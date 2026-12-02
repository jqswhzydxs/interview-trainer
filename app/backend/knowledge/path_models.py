"""2B facts use isolated metadata; frozen DDL never calls create_all()."""
from sqlalchemy import JSON, Boolean, ForeignKey, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from backend.resume.models import ResumeDocument


class PathBase(DeclarativeBase):
    pass


ResumeDocument.__table__.to_metadata(PathBase.metadata)


class CommandKey(PathBase):
    __tablename__ = 'learning_path_command_keys'
    key_digest: Mapped[str] = mapped_column(Text, primary_key=True)
    guard_schema: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text)


class Goal(PathBase):
    __tablename__ = 'learning_path_goals'
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(Text)
    owner_resume_id: Mapped[str | None] = mapped_column(ForeignKey('resume_documents.id', ondelete='CASCADE'))
    current_revision_id: Mapped[str | None] = mapped_column(ForeignKey(
        'learning_path_goal_revisions.id', deferrable=True, initially='DEFERRED'))
    revision_counter: Mapped[int] = mapped_column(Integer)


class GoalRevision(PathBase):
    __tablename__ = 'learning_path_goal_revisions'
    id: Mapped[str] = mapped_column(Text, primary_key=True)
    goal_id: Mapped[str] = mapped_column(ForeignKey('learning_path_goals.id', ondelete='CASCADE'))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey('learning_path_goal_revisions.id', ondelete='CASCADE'))
    ordinal: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)
    reviewer_label: Mapped[str] = mapped_column(Text)
    actor_kind: Mapped[str] = mapped_column(Text)
    confirmed: Mapped[bool] = mapped_column(Boolean)


class GoalReceipt(PathBase):
    __tablename__ = 'learning_path_goal_receipts'
    request_key: Mapped[str] = mapped_column(Text, primary_key=True)
    key_digest: Mapped[str] = mapped_column(ForeignKey('learning_path_command_keys.key_digest'), unique=True)
    goal_id: Mapped[str] = mapped_column(ForeignKey('learning_path_goals.id', ondelete='CASCADE'))
    scope: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSON)
    payload_hash: Mapped[str] = mapped_column(Text)
    result: Mapped[dict] = mapped_column(JSON)
