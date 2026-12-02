from typing import Literal
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends
from backend.dependencies import engine
from backend.db import writing
from backend.catalog.service import detail
from backend.review import service
from backend.review.models import ReviewRequest

router = APIRouter(prefix="/api/review", tags=["review"])


class StrictBody(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class RatingBase(StrictBody):
    request_key: str = Field(min_length=1, max_length=160)
    observed_local_day: str
    expected_question_facts_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    expected_policy_revision: int = Field(ge=0)


class Rating(RatingBase):
    rating: int = Field(ge=1, le=4)


class Preview(StrictBody):
    target_profile_id: str
    target_profile_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    expected_policy_revision: int = Field(ge=0)


class Confirm(StrictBody):
    request_key: str = Field(min_length=1, max_length=160)
    preview_token: str
    preview_digest: str = Field(pattern=r'^[0-9a-f]{64}$')
    ack_loss_digest: str = Field(pattern=r'^[0-9a-f]{64}$')


class RestoreConfirm(StrictBody):
    request_key: str = Field(min_length=1, max_length=160)
    restore_id: str
    archive_sha256: str = Field(pattern=r'^[0-9a-f]{64}$')


@router.get('/capabilities')
def capabilities(db=Depends(engine)):
    from backend.review import online
    from backend.review.registry import profiles
    from backend.review.restore import status
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        return dict(typed_rating=True, queue_schema=1, business_backup_versions=[1,2,3], profiles=profiles(),
            policy=online.policy(session), restore=status(session))


@router.get('/policy')
def get_policy(db=Depends(engine)):
    from backend.review.online import policy
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        return policy(session)


@router.get('/restore')
def restore_status(db=Depends(engine)):
    from backend.review.restore import status
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        return status(session)


@router.post('/restore/confirm')
def restore_confirm(body: RestoreConfirm, db=Depends(engine)):
    from backend.review.restore import confirm
    with writing(db) as session:
        return confirm(session, body.model_dump())


@router.get('/queue')
def get_queue(scope: Literal['due','planned']='due', db=Depends(engine)):
    from backend.review.online import queue
    return queue(db, scope)


@router.get('/ratings/history')
def rating_history(db=Depends(engine)):
    from backend.review.online import read_snapshot
    from backend.review.facts import active
    snapshot = read_snapshot(db)
    available = {q['uid']:q for q in snapshot['catalog']}
    effective = {e['event_id'] for e in active(snapshot['events'])}
    removed = {e['retracts_event_id']:e['event_id'] for e in snapshot['events'] if e['event_type'] == 'retract'}
    items = []
    for e in snapshot['events']:
        if e['event_type'] != 'rating': continue
        q = available.get(e['question_id'])
        items.append(dict(event_id=e['event_id'], question_uid=e['question_id'], title=q['title'] if q else '历史题目',
            orphan=not q or not q['active'], rating=e['rating'], local_day=e['local_day'], occurred_at=e['occurred_at'],
            profile_id=e['profile_id'], effective=e['event_id'] in effective, retracted_by=removed.get(e['event_id'])))
    return dict(items=sorted(items, key=lambda e:(e['local_day'],e['question_uid'],e['event_id'])), local_day=snapshot['local_day'])


@router.post('/policy/preview')
def preview_policy(body: Preview, db=Depends(engine)):
    from backend.review.policy import preview
    return preview(db, body.model_dump())


@router.post('/policy/confirm')
def confirm_policy(body: Confirm, db=Depends(engine)):
    from backend.review.policy import confirm
    with writing(db) as session:
        return confirm(session, body.model_dump())


@router.get('/{identity}/state')
def get_state(identity: str, db=Depends(engine)):
    from backend.review.online import read_state
    return read_state(db, identity)


@router.post('/{identity}/ratings')
def rating(identity: str, body: Rating, db=Depends(engine)):
    from backend.review.online import rate
    with writing(db) as session:
        return rate(session, identity, 'rating', body.model_dump())


@router.post('/{identity}/ratings/{event_id}/replace')
def replace(identity: str, event_id: str, body: Rating, db=Depends(engine)):
    from backend.review.online import rate
    with writing(db) as session:
        return rate(session, identity, 'replace', body.model_dump(), event_id)


@router.post('/{identity}/ratings/{event_id}/retract')
def retract(identity: str, event_id: str, body: RatingBase, db=Depends(engine)):
    from backend.review.online import rate
    with writing(db) as session:
        return rate(session, identity, 'retract', body.model_dump(), event_id)


class ReviewAction(BaseModel):
    action: Literal["checkin", "undo-checkin", "forget", "undo-forget"]
    request_key: str | None = Field(default=None, min_length=1, max_length=160)


@router.get("")
def snapshot(db=Depends(engine)):
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        return service.snapshot(session)


@router.post("/{identity}")
def action(identity: str, body: ReviewAction, db=Depends(engine)):
    with writing(db) as session:
        from backend.knowledge.path_security import reject_reserved
        reject_reserved(session, body.request_key)
        if body.request_key and session.get(ReviewRequest, body.request_key):
            return service.act(session, identity, body.action, request_key=body.request_key)
        detail(session, identity)
        return service.act(session, identity, body.action, request_key=body.request_key)
