"""Pinned offline date interpretation, independent of FSRS and system TZ data."""
from datetime import datetime, timedelta, timezone
from importlib import metadata, resources
from zoneinfo import ZoneInfo


def utc(value):
    try:
        result=datetime.fromisoformat(value)
        if result.tzinfo is None or result.utcoffset()!=timedelta(0):
            raise ValueError('UTC timestamp required')
        return result.astimezone(timezone.utc)
    except (ValueError,TypeError) as error:
        raise ValueError('Invalid UTC timestamp') from error


def singapore_zone():
    if metadata.version('tzdata')!='2026.6':
        raise ValueError('Runtime package version mismatch: tzdata')
    with resources.files('tzdata.zoneinfo').joinpath('Asia/Singapore').open('rb') as stream:
        return ZoneInfo.from_file(stream,key='Asia/Singapore')
