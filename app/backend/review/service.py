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


def refresh_schedule(session, identity, day=None):
    session.flush()
    result = summary(session, identity, day=day)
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


def act(session, identity, action, request_key=None):
    from backend.knowledge.path_security import reject_reserved
    reject_reserved(session, request_key)
    from backend.review.events import require_ready, active_events, append
    from backend.review.models import ReviewRequest
    from backend.sync.service import SyncConflict
    require_ready(session)
    if action not in ("checkin", "forget", "undo-checkin", "undo-forget"):
        raise ValueError("未知学习动作")
    if request_key:
        prior = session.get(ReviewRequest, request_key)
        if prior:
            if (prior.question_id, prior.action) != (identity, action):
                raise SyncConflict("幂等请求键已用于不同的学习动作")
            return prior.result
    from sqlalchemy import inspect
    modern = inspect(session.connection()).has_table('review_commands')
    if modern:
        from backend.review.models import ReviewCommand
        from backend.review.online import policy, ReviewError
        from backend.review.registry import profiles
        if request_key and session.get(ReviewCommand, request_key):
            raise SyncConflict('幂等请求键已用于不同的学习动作')
        if policy(session)['profile_id'] != profiles()['fixed']['id']:
            raise ReviewError('POLICY_FSRS', 'FSRS 模式请使用四级反馈，或预览后切回固定策略')
    day = today()
    targets = active_events(session, identity, day, {"undo-checkin": "legacy_checkin", "undo-forget": "legacy_forget"}.get(action, "")) if action.startswith("undo-") else []
    if modern and action.startswith('undo-'):
        from backend.review.facts import active, read_events, project
        from backend.review.models import LearningEvent
        effective = active(read_events(session, identity))
        projected = project(read_events(session, identity)).get(identity, {})
        has_success = any(d <= day and r['checked'] for d,r in projected.items())
        extra = [e['event_id'] for e in effective if e['event_type'] == 'rating' and e['local_day'] == day and (
            action == 'undo-checkin' and e['rating'] != 1 or action == 'undo-forget' and e['rating'] == 1 and has_success)]
        targets += list(session.scalars(select(LearningEvent).where(LearningEvent.event_id.in_(extra)).order_by(LearningEvent.sequence)))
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
        from backend.review.mastery import can_restore, release
        if progress.status == "weak" and (not modern or can_restore(session, identity, [t.event_id for t in targets])):
            progress.status = record.prior_status
            if modern:
                release(session, identity)
        record.prior_status = ""
    if record and not record.checked and not record.forgotten:
        session.delete(record)
    if changed:
        if action.startswith("undo-"):
            if not targets:
                raise ValueError("每日投影与事件日志不一致，请重建后重试")
            # v2 may merge independent facts behind the same daily flag.
            # The legacy command undoes that flag, so retract every active cause.
            for index, target in enumerate(targets):
                append(session, identity, "retract", day, target=target.event_id,
                       request_key=request_key if index == 0 else None, profile_id=target.profile_id)
        else:
            appended = append(session, identity, "legacy_checkin" if action == "checkin" else "legacy_forget", day,
                   prior_status=record.prior_status if action == "forget" else "", request_key=request_key)
            if modern and action == 'forget':
                from backend.review.mastery import claim_forget
                claim_forget(session, identity, appended.event_id)
        if modern:
            from backend.review.facts import rebuild
            from backend.review.online import rebuild_states
            rebuild(session, identity)
            rebuild_states(session, identity)
    result = dict(changed=bool(changed), review=refresh_schedule(session, identity))
    if request_key:
        session.add(ReviewRequest(request_key=request_key, question_id=identity, action=action, result=result))
    return result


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
