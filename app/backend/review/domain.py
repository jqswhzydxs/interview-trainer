"""Pure replay of review_model.js, including same-day forgetting and early practice."""

from datetime import date
from backend.review.calendar import add_days, valid_day

INTERVALS = (1, 2, 4, 7, 15, 30)


def summarize(records: dict, today: str) -> dict:
    if not valid_day(today):
        raise ValueError("日期无效")
    count, first, last, next_date, stage = 0, None, None, None, 0
    kinds = {}
    for day, record in sorted(records.items()):
        if day > today:
            continue
        if record.get("forgotten") and first:
            stage, next_date = 0, add_days(day, INTERVALS[0])
        if not record.get("checked"):
            continue
        count += 1
        last = day
        if not first:
            first, next_date, kinds[day] = day, add_days(day, 1), "first"
        elif record.get("forgotten"):
            kinds[day] = "relearn"
        elif next_date <= day:
            stage = min(stage + 1, len(INTERVALS) - 1)
            next_date, kinds[day] = add_days(day, INTERVALS[stage]), "review"
        else:
            kinds[day] = "practice"
        if record.get("forgotten"):
            kinds[day] = "relearn"
    return dict(
        count=count,
        firstDate=first,
        lastDate=last,
        nextDate=next_date,
        stage=stage,
        kinds=kinds,
        due=bool(next_date and next_date <= today),
        overdueDays=max(
            0, (date.fromisoformat(today) - date.fromisoformat(next_date)).days
        )
        if next_date
        else 0,
        checkedToday=records.get(today, {}).get("checked", False),
        forgottenToday=records.get(today, {}).get("forgotten", False),
    )
