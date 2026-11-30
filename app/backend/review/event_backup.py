"""Strict, lossless v2 event transport. Database sequence stays local."""
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from backend.review.models import LearningEvent, SchedulerProfile, ReviewRequest
from backend.review.scheduler_profiles import LEGACY_PROFILE_ID, LEGACY_CONFIG, config_hash
from backend.review.calendar import valid_day
import re

EVENT_FIELDS = tuple(c.name for c in LearningEvent.__table__.columns if c.name != "sequence")


def event_data(row):
    return {name: getattr(row, name) for name in EVENT_FIELDS}


class EventData(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    event_id: str = Field(min_length=1, max_length=160)
    question_id: str = Field(pattern=r"^q-[a-zA-Z0-9-]{1,80}$")
    event_type: Literal["legacy_checkin", "legacy_forget", "retract"]
    occurred_at: str | None
    recorded_at: str
    local_day: str
    timezone: str | None
    time_precision: Literal["day", "instant"]
    source: str = Field(min_length=1, max_length=80)
    profile_id: Literal["legacy-fixed-v1"]
    bank_version_id: str | None
    question_version_id: str | None
    request_key: str | None = Field(max_length=160)
    retracts_event_id: str | None
    rating: None
    prior_status: Literal["", "weak", "mastered"]


def utc_time(value):
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError("事件时间必须包含 UTC 时区")


def validate(learning):
    if not isinstance(learning, dict) or set(learning) != {"profiles", "events", "requests"}:
        raise ValueError("v2 缺少完整学习事件、配置或请求记录")
    expected = dict(id=LEGACY_PROFILE_ID, config=LEGACY_CONFIG, config_hash=config_hash(LEGACY_CONFIG))
    if learning["profiles"] != [expected]:
        raise ValueError("固定算法配置未知、重复或已被修改")
    if config_hash(learning["profiles"][0]["config"]) != expected["config_hash"]:
        raise ValueError("固定算法配置哈希不匹配")
    if not isinstance(learning["events"], list) or not isinstance(learning["requests"], list):
        raise ValueError("学习事件和请求记录必须为数组")
    seen, keys, retracted = {}, set(), set()
    for data in learning["events"]:
        try:
            EventData.model_validate(data)
            utc_time(data["recorded_at"])
            if not valid_day(data["local_day"]):
                raise ValueError("事件日期无效")
            if data["time_precision"] == "day":
                if data["occurred_at"] is not None or data["timezone"] is not None:
                    raise ValueError("日精度历史不能伪造精确时间或时区")
            else:
                utc_time(data["occurred_at"])
                ZoneInfo(data["timezone"])
        except (ValidationError, ValueError, TypeError, ZoneInfoNotFoundError) as error:
            raise ValueError("学习事件结构或时间无效") from error
        if data["event_id"] in seen or data["request_key"] is not None and data["request_key"] in keys:
            raise ValueError("事件 ID 或幂等键重复")
        target_id = data["retracts_event_id"]
        if data["event_type"] == "retract":
            target = seen.get(target_id)
            if not target or target["event_type"] == "retract" or target_id in retracted or (target["question_id"], target["local_day"]) != (data["question_id"], data["local_day"]):
                raise ValueError("撤销目标缺失、重复或不属于同题同日")
            retracted.add(target_id)
        elif target_id is not None:
            raise ValueError("普通事实不能携带撤销目标")
        if data["event_type"] != "legacy_forget" and data["prior_status"]:
            raise ValueError("只有忘记事实保存旧掌握标记")
        seen[data["event_id"]] = data
        if data["request_key"] is not None:
            keys.add(data["request_key"])
    request_keys = set()
    events_by_key = {e["request_key"]: e for e in learning["events"] if e["request_key"] is not None}
    for request in learning["requests"]:
        if not isinstance(request, dict) or set(request) != {"request_key", "question_id", "action", "result"}:
            raise ValueError("幂等请求记录无效")
        key = request["request_key"]
        if not isinstance(key, str) or not 1 <= len(key) <= 160 or key in request_keys:
            raise ValueError("幂等请求键无效或重复")
        if request["action"] not in ("checkin", "forget", "undo-checkin", "undo-forget") or not isinstance(request["result"], dict) or type(request["result"].get("changed")) is not bool or not isinstance(request["result"].get("review"), dict):
            raise ValueError("幂等请求结果无效")
        if not isinstance(request["question_id"], str) or not re.fullmatch(r"q-[a-zA-Z0-9-]{1,80}", request["question_id"]):
            raise ValueError("幂等请求题目无效")
        fact = events_by_key.get(key)
        if bool(fact) != request["result"]["changed"]:
            raise ValueError("请求结果与事实不一致")
        if fact:
            kind = fact["event_type"]
            if kind == "retract":
                action = "undo-checkin" if seen[fact["retracts_event_id"]]["event_type"] == "legacy_checkin" else "undo-forget"
            else:
                action = "checkin" if kind == "legacy_checkin" else "forget"
            if (request["question_id"], request["action"]) != (fact["question_id"], action):
                raise ValueError("请求载荷与事实不一致")
        request_keys.add(key)
    if not keys <= request_keys:
        raise ValueError("事件事实缺少幂等请求记录")
    return learning


def transport_records(learning):
    removed = {r["retracts_event_id"] for r in learning["events"] if r["event_type"] == "retract"}
    records = {}
    for r in learning["events"]:
        if r["event_type"] == "retract" or r["event_id"] in removed:
            continue
        day = records.setdefault(r["question_id"], {}).setdefault(r["local_day"], dict(checked=False, forgotten=False, prior_status=""))
        if r["event_type"] == "legacy_checkin":
            day["checked"] = True
        elif not day["forgotten"]:
            day.update(forgotten=True, prior_status=r["prior_status"])
    return records


def export(session):
    return dict(profiles=[dict(id=p.id, config=p.config, config_hash=p.config_hash) for p in session.scalars(select(SchedulerProfile).order_by(SchedulerProfile.id))],
        events=[event_data(e) for e in session.scalars(select(LearningEvent).order_by(LearningEvent.sequence))],
        requests=[dict(request_key=r.request_key, question_id=r.question_id, action=r.action, result=r.result) for r in session.scalars(select(ReviewRequest).order_by(ReviewRequest.request_key))])


def same_fact(left, right):
    """Legacy recorded_at observes local initialization, not historical identity."""
    if left == right:
        return True
    historical = all(
        data["source"] in ("legacy-import", "legacy-backfill")
        and data["event_type"] in ("legacy_checkin", "legacy_forget")
        and data["time_precision"] == "day"
        and all(data[field] is None for field in (
            "occurred_at", "timezone", "rating", "request_key", "retracts_event_id"
        ))
        for data in (left, right)
    )
    return historical and all(
        left[field] == right[field]
        for field in EVENT_FIELDS if field != "recorded_at"
    )


def check_conflicts(session, learning):
    for data in learning["events"]:
        prior = session.scalar(select(LearningEvent).where(LearningEvent.event_id == data["event_id"]))
        if prior and not same_fact(event_data(prior), data):
            raise ValueError("相同事件 ID 的事实载荷冲突")
        if not prior:
            if data["request_key"] and session.scalar(select(LearningEvent).where(LearningEvent.request_key == data["request_key"])):
                raise ValueError("事件幂等键冲突")
            if data["retracts_event_id"] and session.scalar(select(LearningEvent).where(LearningEvent.retracts_event_id == data["retracts_event_id"])):
                raise ValueError("撤销关系冲突")
    for data in learning["requests"]:
        prior = session.get(ReviewRequest, data["request_key"])
        if prior and any(getattr(prior, k) != v for k, v in data.items()):
            raise ValueError("幂等请求记录冲突")


def preview_records(session, learning):
    identities = {e["question_id"] for e in learning["events"]}
    existing = [event_data(e) for e in session.scalars(select(LearningEvent).where(LearningEvent.question_id.in_(identities)).order_by(LearningEvent.sequence))]
    known_ids = {e["event_id"] for e in existing}
    return transport_records(dict(events=existing + [e for e in learning["events"] if e["event_id"] not in known_ids]))


def merge(session, learning):
    check_conflicts(session, learning)
    for data in learning["events"]:
        if not session.scalar(select(LearningEvent).where(LearningEvent.event_id == data["event_id"])):
            session.add(LearningEvent(**data))
            session.flush()  # Parents precede retractions, even after import into a populated DB.
    for data in learning["requests"]:
        if not session.get(ReviewRequest, data["request_key"]):
            session.add(ReviewRequest(**data))
