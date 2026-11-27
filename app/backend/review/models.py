from sqlalchemy import String, JSON
from sqlalchemy.orm import Mapped, mapped_column
from backend.db import Base


class Checkin(Base):
    __tablename__ = "checkins"
    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    day: Mapped[str] = mapped_column(String, primary_key=True)
    checked: Mapped[bool] = mapped_column(default=False)
    forgotten: Mapped[bool] = mapped_column(default=False)
    prior_status: Mapped[str] = mapped_column(default="")


class ReviewSchedule(Base):
    __tablename__ = "review_schedules"
    question_id: Mapped[str] = mapped_column(String, primary_key=True)
    next_date: Mapped[str | None]
    stage: Mapped[int]
    count: Mapped[int]
    last_date: Mapped[str | None]
