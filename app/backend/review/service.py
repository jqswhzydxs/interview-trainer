from sqlalchemy import select
from backend.review.models import Checkin, ReviewSchedule
from backend.learning.models import LearningProgress
from backend.review.domain import summarize
from backend.review.calendar import today


def records_for(session, identity):
    return {
        r.day: dict(
            checked=r.checked, forgotten=r.forgotten, priorStatus=r.prior_status
        )
        for r in session.scalars(select(Checkin).where(Checkin.question_id == identity))
    }


def summary(session, identity, day=None):
    return summarize(records_for(session, identity), day or today())


def refresh_schedule(session, identity):
    session.flush()
    result = summary(session, identity)
    plan = session.get(ReviewSchedule, identity)
    if not plan:
        plan = ReviewSchedule(question_id=identity)
        session.add(plan)
    plan.next_date, plan.stage, plan.count, plan.last_date = (
        result["nextDate"],
        result["stage"],
        result["count"],
        result["lastDate"],
    )
    return result


def act(session, identity, action):
    day = today()
    record = session.get(Checkin, (identity, day))
    progress = session.get(LearningProgress, identity)
    if not progress:
        progress = LearningProgress(question_id=identity, viewed=False, status="")
        session.add(progress)
    changed = False
    if action == "checkin":
        if not record:
            record = Checkin(
                question_id=identity,
                day=day,
                checked=False,
                forgotten=False,
                prior_status="",
            )
            session.add(record)
        changed = not record.checked
        record.checked = True
    elif action == "undo-checkin" and record:
        changed, record.checked = record.checked, False
    elif action == "forget" and summary(session, identity)["count"]:
        if not record:
            record = Checkin(
                question_id=identity,
                day=day,
                checked=False,
                forgotten=False,
                prior_status="",
            )
            session.add(record)
        if not record.forgotten:
            changed, record.forgotten, record.prior_status = True, True, progress.status
            progress.status = "weak"
    elif action == "undo-forget" and record and record.forgotten:
        changed, record.forgotten = True, False
        if progress.status == "weak":
            progress.status = record.prior_status
        record.prior_status = ""
    if record and not record.checked and not record.forgotten:
        session.delete(record)
    return dict(changed=bool(changed), review=refresh_schedule(session, identity))


def snapshot(session):
    from backend.catalog.models import Question

    titles = {
        q.id: q.title for q in session.scalars(select(Question).where(Question.active))
    }
    records = {}
    for r in session.scalars(
        select(Checkin).order_by(Checkin.day, Checkin.question_id)
    ):
        records.setdefault(r.question_id, {})[r.day] = dict(
            checked=r.checked, forgotten=r.forgotten, priorStatus=r.prior_status
        )
    summaries = {
        identity: summarize(days, today()) for identity, days in records.items()
    }
    entries = [
        dict(
            id=i,
            title=titles.get(i, "历史题目（当前题库不存在）"),
            orphan=i not in titles,
            **s,
        )
        for i, s in summaries.items()
        if s["count"]
    ]
    entries.sort(key=lambda x: (x["nextDate"] or "9999", x["id"]))
    history = {}
    for identity, days in records.items():
        for day, r in days.items():
            if r["checked"]:
                history.setdefault(day, []).append(
                    dict(
                        id=identity,
                        title=titles.get(identity, "历史题目（当前题库不存在）"),
                        orphan=identity not in titles,
                        kind=summaries[identity]["kinds"].get(day, "future"),
                    )
                )
    return dict(
        today=today(),
        due=[e for e in entries if e["due"]],
        planned=entries,
        history=history,
    )
