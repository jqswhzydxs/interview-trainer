"""Business scheduling port. No SDK, persistence or wall clock dependencies."""
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Feedback:
    question_uid: str
    rating: int
    occurred_at: str
    local_day: str
    timezone: str


@dataclass(frozen=True)
class ScheduleState:
    question_uid: str
    profile_hash: str
    phase: str
    step: int | None
    stability: float
    difficulty: float
    due_at_utc: str
    due_day: str
    last_effective_review_at: str


class Scheduler(Protocol):
    def review(self, feedback: Feedback, state: ScheduleState | None = None) -> ScheduleState: ...


class FixedScheduler:
    def summarize(self, records: dict, local_day: str) -> dict:
        from backend.review.domain import summarize
        return summarize(records, local_day)
