from sqlalchemy import String, ForeignKey, JSON, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from backend.db import Base


class LearningProgress(Base):
    __tablename__ = "learning_progress"
    # Historical IDs intentionally have no FK to the current bank. Never discard orphans.
    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    viewed: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(default="")


class AnswerView(Base):
    __tablename__ = "answer_views"
    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    day: Mapped[str] = mapped_column(String, primary_key=True)


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class RandomRound(Base):
    __tablename__ = "random_rounds"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    view: Mapped[str]
    pool_hash: Mapped[str]
    cursor: Mapped[int]
    number: Mapped[int]


class RandomRoundItem(Base):
    __tablename__ = "random_round_items"
    __table_args__ = (UniqueConstraint("round_id", "question_id"),)
    round_id: Mapped[str] = mapped_column(
        ForeignKey("random_rounds.id"), primary_key=True
    )
    position: Mapped[int] = mapped_column(primary_key=True)
    question_id: Mapped[str]
