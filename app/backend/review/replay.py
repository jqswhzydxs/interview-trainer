"""Fixed daily projection from immutable events. Mastery is an independent fact."""
from sqlalchemy import select, delete
from backend.review.models import LearningEvent, Checkin, ReviewSchedule


def records_from_events(session, identity=None):
    from backend.review.facts import project, read_events
    return {q: {d: dict(checked=r['checked'], forgotten=r['forgotten'], priorStatus=r['prior_status'])
                for d, r in days.items()} for q, days in project(read_events(session, identity)).items()}


def rebuild(session, identity=None, *, day=None):
    from backend.review.service import refresh_schedule, today
    from backend.review.events import require_ready
    require_ready(session)
    observation_day = day or today()
    records = records_from_events(session, identity)
    identities = {identity} if identity is not None else set(session.scalars(select(LearningEvent.question_id).distinct()))
    for model in (Checkin, ReviewSchedule):
        query = delete(model)
        if identity is not None:
            query = query.where(model.question_id == identity)
        session.execute(query)
    for q, days in records.items():
        for record_day, r in days.items():
            session.add(Checkin(question_id=q, day=record_day, checked=r["checked"], forgotten=r["forgotten"], prior_status=r["priorStatus"]))
    for q in sorted(identities):
        refresh_schedule(session, q, day=observation_day)
