import hashlib
import json
import re
from datetime import datetime, timezone
from sqlalchemy import select
from backend.catalog.models import Question
from backend.learning.models import LearningProgress, AnswerView, AppSetting
from backend.review.models import Checkin
from backend.review.calendar import valid_day
from backend.review.service import refresh_schedule
from backend.importer.models import ImportRun, ImportAnomaly

ID = re.compile(r"^q-[a-zA-Z0-9-]{1,80}$")


def normalize(payload):
    if payload.get("version") == 3:
        from backend.backup.v3 import normalize as normalize_v3
        return normalize_v3(payload)
    if (
        payload.get("format")
        not in ("interview-notebook-backup", "interview-study-backup")
        or payload.get("version") not in (1, 2)
    ):
        raise ValueError("请选择旧页面版本 1 或本应用版本 1/2 JSON 备份")
    state = payload.get("state", {})
    if (
        not isinstance(state, dict)
        or not isinstance(state.get("checkins"), dict)
        or state["checkins"].get("version") != 1
        or not isinstance(state["checkins"].get("records"), dict)
    ):
        raise ValueError("备份缺少有效的打卡记录结构")
    progress, records, daily, anomalies = {}, {}, {}, []
    if not isinstance(state.get("progress", {}), dict) or not isinstance(
        state.get("daily", {}), dict
    ):
        raise ValueError("备份的学习进度和每日查看记录必须是对象")
    for identity, p in state.get("progress", {}).items():
        if not ID.fullmatch(identity) or not isinstance(p, dict):
            anomalies.append(dict(kind="invalid_progress", id=identity))
            continue
        progress[identity] = dict(
            viewed=p.get("viewed") is True,
            status=p.get("status") if p.get("status") in ("weak", "mastered") else "",
        )
    for identity, days in state["checkins"]["records"].items():
        if not ID.fullmatch(identity) or not isinstance(days, dict):
            anomalies.append(dict(kind="invalid_history", id=identity))
            continue
        for day, r in days.items():
            if not valid_day(day) or not isinstance(r, dict):
                anomalies.append(dict(kind="invalid_day", id=identity, day=day))
                continue
            if r.get("checked") is True or r.get("forgotten") is True:
                records.setdefault(identity, {})[day] = dict(
                    checked=r.get("checked") is True,
                    forgotten=r.get("forgotten") is True,
                    prior_status=r.get("priorStatus")
                    if r.get("priorStatus") in ("weak", "mastered")
                    else "",
                )
    for day, ids in state.get("daily", {}).items():
        if valid_day(day) and isinstance(ids, list):
            daily[day] = sorted(
                {i for i in ids if isinstance(i, str) and ID.fullmatch(i)}
            )
        else:
            anomalies.append(dict(kind="invalid_daily", day=day))
    if payload["version"] == 2:
        from backend.review.event_backup import validate, transport_records
        learning = validate(payload.get("learning"))
        if transport_records(learning) != records:
            raise ValueError("v2 每日投影与事件事实不一致")
    return dict(
        progress=progress,
        records=records,
        daily=daily,
        preferences=state.get("preferences", state.get("views", {})),
        anomalies=anomalies,
    )


def fingerprint(payload):
    return hashlib.sha256(
        json.dumps(
            payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def preview(session, payload):
    from backend.backup import v3
    if v3.supported(session):
        return v3.preview(session, payload)
    from backend.images.backup import validate_images
    validate_images(payload.get("images"))
    clean = normalize(payload)
    if payload["version"] == 2:
        from backend.review.event_backup import check_conflicts, preview_records
        check_conflicts(session, payload["learning"])
        clean["records"] = preview_records(session, payload["learning"])
    known = set(session.scalars(select(Question.id).where(Question.active)))
    ids = (
        set(clean["progress"])
        | set(clean["records"])
        | {i for ids in clean["daily"].values() for i in ids}
    )
    if payload["version"] == 2:
        ids |= {e["question_id"] for e in payload["learning"]["events"]}
    new_checkins, duplicate, new_progress, duplicate_events = 0, 0, 0, 0
    for identity, p in clean["progress"].items():
        prior = session.get(LearningProgress, identity)
        if (
            not prior
            or (p["viewed"] and not prior.viewed)
            or (p["status"] and not prior.status)
        ):
            new_progress += 1
    for identity, days in clean["records"].items():
        for day, r in days.items():
            prior = session.get(Checkin, (identity, day))
            if r["checked"]:
                if prior and prior.checked:
                    duplicate += 1
                else:
                    new_checkins += 1
            if prior and (not r["forgotten"] or prior.forgotten):
                duplicate_events += 1
    return dict(
        digest=fingerprint(payload),
        matched=sorted(ids & known),
        unmatched=sorted(ids - known),
        newLearning=new_progress,
        newCheckins=new_checkins,
        duplicates=duplicate,
        duplicateEvents=duplicate_events,
        anomalies=clean["anomalies"],
        dailyViews=sum(len(ids) for ids in clean["daily"].values()),
    )


def merge(session, payload, digest, expected_target=None):
    from backend.backup import v3
    if v3.supported(session):
        return v3.merge(session, payload, digest, expected_target)
    from backend.review.events import require_ready, append_legacy_delta
    require_ready(session)
    if fingerprint(payload) != digest:
        raise ValueError("备份已变化，请重新预览后确认")
    report = preview(session, payload)
    run_id = "backup:" + digest
    prior_run = session.get(ImportRun, run_id)
    if prior_run:
        return dict(report, repeated=True, message="同一份备份已导入，没有新增记录")
    clean = normalize(payload)
    for identity, p in clean["progress"].items():
        prior = session.get(LearningProgress, identity)
        if prior:
            prior.viewed = prior.viewed or p["viewed"]
            if not prior.status:
                prior.status = p["status"]
        else:
            session.add(LearningProgress(question_id=identity, **p))
    for day, ids in clean["daily"].items():
        for identity in ids:
            if not session.get(AnswerView, (identity, day)):
                session.add(AnswerView(question_id=identity, day=day))
    if payload["version"] == 2:
        from backend.review.event_backup import merge as merge_events
        from backend.review.replay import rebuild
        merge_events(session, payload["learning"])
        for identity in {e["question_id"] for e in payload["learning"]["events"]}:
            rebuild(session, identity)
    else:
        for identity, days in clean["records"].items():
            for day, r in days.items():
                append_legacy_delta(session, identity, day, r, "legacy-import")
                prior = session.get(Checkin, (identity, day))
                if prior:
                    prior.checked = prior.checked or r["checked"]
                    if not prior.forgotten and r["forgotten"]:
                        prior.forgotten = True
                        prior.prior_status = r["prior_status"]
                else:
                    session.add(Checkin(question_id=identity, day=day, **r))
            refresh_schedule(session, identity)
    # Preserve legacy positions verbatim, allowing the Vue store to adapt recognized fields.
    preferences = clean["preferences"]
    if not isinstance(preferences, dict):
        preferences = {}
    if payload["format"] == "interview-study-backup":
        for key, value in preferences.items():
            if (
                key in ("ui:all", "ui:resume", "ui:review", "ui:app")
                and isinstance(value, dict)
                and not session.get(AppSetting, key)
            ):
                session.add(AppSetting(key=key, value=value))
    if preferences and not session.get(AppSetting, "migration-positions"):
        session.add(AppSetting(key="migration-positions", value=clean["preferences"]))
    session.add(
        ImportRun(
            id=run_id,
            kind="backup",
            content_hash=digest,
            created_at=datetime.now(timezone.utc).isoformat(),
            report=report,
        )
    )
    session.flush()
    session.add_all(
        ImportAnomaly(run_id=run_id, details=dict(kind="unmatched_history", id=i))
        for i in report["unmatched"]
    )
    session.add_all(
        ImportAnomaly(run_id=run_id, details=a) for a in report["anomalies"]
    )
    return dict(
        report, repeated=False, message="学习记录已合并，未匹配的历史记录已保留"
    )


def export(session):
    from backend.backup import v3
    if v3.supported(session):
        return v3.export(session)
    from backend.review.events import require_ready
    from backend.review.event_backup import export as export_events
    require_ready(session)
    records = {}
    for r in session.scalars(
        select(Checkin).order_by(Checkin.question_id, Checkin.day)
    ):
        records.setdefault(r.question_id, {})[r.day] = dict(
            checked=r.checked, forgotten=r.forgotten,
            priorStatus=r.prior_status if r.forgotten else "",
        )
    daily = {}
    for v in session.scalars(
        select(AnswerView).order_by(AnswerView.day, AnswerView.question_id)
    ):
        daily.setdefault(v.day, []).append(v.question_id)
    return dict(
        format="interview-study-backup",
        version=2,
        learning=export_events(session),
        exportedAt=datetime.now(timezone.utc).isoformat(),
        state=dict(
            progress={
                p.question_id: dict(viewed=p.viewed, status=p.status)
                for p in session.scalars(select(LearningProgress))
            },
            checkins=dict(version=1, records=records),
            daily=daily,
            preferences={
                s.key: s.value
                for s in session.scalars(select(AppSetting))
                if s.key.startswith("ui:")
            },
        ),
    )
