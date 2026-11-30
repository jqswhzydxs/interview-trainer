"""Prove ownership before undoing a legacy forget's independent mastery change."""
from sqlalchemy import inspect, select

from backend.review.models import LearningEvent, MasteryGuard, MasteryOwner
from backend.review.scheduler_profiles import LEGACY_PROFILE_ID


def _available(session):
    schema = inspect(session.connection())
    return schema.has_table("review_mastery_owners") and schema.has_table("review_mastery_guards")


def _advance(session, identity, owner=""):
    current = session.get(MasteryOwner, identity)
    if current is None:
        current = MasteryOwner(question_id=identity, status_revision=0, status_owner="")
        session.add(current)
    current.status_revision += 1
    current.status_owner = owner
    return current


def manual_change(session, identity):
    """Every explicit manual mark invalidates ownership, even if its value is unchanged."""
    if _available(session):
        _advance(session, identity)


def claim_forget(session, identity, event_id):
    """Register the new local legacy forget in the same transaction as its weak mark."""
    if not _available(session):
        return
    event = session.query(LearningEvent).filter_by(event_id=event_id).one_or_none()
    if (event is None or event.question_id != identity or event.event_type != "legacy_forget"
            or event.profile_id != LEGACY_PROFILE_ID or event.time_precision != "instant"
            or event.source != "api"):
        raise ValueError("Mastery ownership requires the matching local legacy forget fact")
    if session.get(MasteryGuard, event_id) is not None:
        raise ValueError("Mastery guard already exists for this forget fact")
    owner = _advance(session, identity, event_id)
    session.add(MasteryGuard(event_id=event_id, status_revision=owner.status_revision))


def can_restore(session, identity, event_ids):
    """Unknown historical/imported ownership never authorizes restoring mastery."""
    if not _available(session):
        return False
    owner = session.get(MasteryOwner, identity)
    if owner is None or not owner.status_owner or owner.status_owner not in event_ids:
        return False
    guard = session.get(MasteryGuard, owner.status_owner)
    event = session.query(LearningEvent).filter_by(event_id=owner.status_owner).one_or_none()
    return bool(guard is not None and guard.status_revision == owner.status_revision
                and event is not None and event.question_id == identity
                and event.event_type == "legacy_forget" and event.profile_id == LEGACY_PROFILE_ID)


def release(session, identity):
    """Call after an authorized restoration; stale ownership cannot be reused."""
    if _available(session):
        _advance(session, identity)


def metadata(session):
    """Detached, deterministic ownership facts for a consistent preview snapshot."""
    if not _available(session):
        return dict(owners=[], guards=[])
    return dict(
        owners=[dict(question_id=row.question_id, status_revision=row.status_revision,
                     status_owner=row.status_owner)
                for row in session.scalars(select(MasteryOwner).order_by(MasteryOwner.question_id))],
        guards=[dict(event_id=row.event_id, status_revision=row.status_revision)
                for row in session.scalars(select(MasteryGuard).order_by(MasteryGuard.event_id))],
    )
