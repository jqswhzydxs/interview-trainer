import os
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo


def today():
    return (
        datetime.now(ZoneInfo(os.getenv("LEARNING_TIMEZONE", "Asia/Singapore")))
        .date()
        .isoformat()
    )


def valid_day(value):
    try:
        parsed = date.fromisoformat(value)
        return parsed.year >= 2000 and parsed.isoformat() == value
    except (ValueError, TypeError):
        return False


def add_days(value, days):
    return (date.fromisoformat(value) + timedelta(days=days)).isoformat()
