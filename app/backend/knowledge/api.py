"""Local single-user explicit review; no AI or scheduler execution endpoint."""
from typing import Literal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session
from backend.dependencies import engine
from backend.db import writing
from . import service
from .rules import require

router = APIRouter(prefix='/api/knowledge', tags=['knowledge'])


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Command(Strict):
    scope: str
    request_key: str = Field(min_length=1, max_length=200)


class EntityCreate(Command):
    kind: Literal['knowledge', 'question', 'resume_question', 'project', 'requirement']
    external_id: str | None = None
    payload: dict
    prepared_by_kind: Literal['human', 'ai', 'test'] = 'human'


class EntityEdit(Command):
    expected_revision_id: str
    payload: dict
    prepared_by_kind: Literal['human', 'ai', 'test'] = 'human'


class RelationCreate(Command):
    type: Literal['covers', 'prerequisite', 'related_to']
    from_id: str
    to_id: str
    sources: list[dict] = Field(default_factory=list)
    reason: str
    prepared_by_kind: Literal['human', 'ai', 'test'] = 'human'


class RelationEdit(Command):
    expected_revision_id: str
    action: Literal['assert', 'withdraw']
    sources: list[dict] = Field(default_factory=list)
    reason: str
    prepared_by_kind: Literal['human', 'ai', 'test'] = 'human'


class Review(Command):
    target_kind: Literal['entity', 'relation']
    revision_id: str
    expected_hash: str
    decision: Literal['accept', 'reject', 'request_changes']
    reviewer_label: str
    reason: str
    confirmed: bool


class Preview(Strict):
    scope: str
    entity_revision_ids: list[str] | None = None
    relation_revision_ids: list[str] | None = None
    rollback_release_id: str | None = None


class Confirm(Command):
    preview: dict
    confirmed: bool
    reviewer_label: str


def read(db, function, *args):
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        return function(session, *args)


@router.get('/capabilities')
def capabilities(db=Depends(engine)):
    return read(db, service.capabilities)


@router.get('')
def graph(scope: str = 'public', release_id: str | None = None, db=Depends(engine)):
    return read(db, service.graph, scope, release_id)


@router.get('/candidates')
def candidates(scope: str = 'public', db=Depends(engine)):
    return read(db, service.candidates, scope)


@router.get('/releases')
def releases(scope: str = 'public', db=Depends(engine)):
    return read(db, service.releases, scope)


@router.get('/source-options')
def source_options(scope: str = 'public', db=Depends(engine)):
    return read(db, service.source_options, scope)


@router.post('/entities')
def create_entity(body: EntityCreate, db=Depends(engine)):
    with writing(db) as session:
        return service.create_entity(session, body.model_dump())


@router.post('/entities/{identity}/revisions')
def revise_entity(identity: str, body: EntityEdit, db=Depends(engine)):
    with writing(db) as session:
        return service.revise_entity(session, identity, body.model_dump())


@router.post('/relations')
def create_relation(body: RelationCreate, db=Depends(engine)):
    with writing(db) as session:
        return service.create_relation(session, body.model_dump())


@router.post('/relations/{identity}/revisions')
def revise_relation(identity: str, body: RelationEdit, db=Depends(engine)):
    with writing(db) as session:
        return service.revise_relation(session, identity, body.model_dump())


@router.post('/reviews')
def review(body: Review, db=Depends(engine)):
    with writing(db) as session:
        return service.review(session, body.model_dump())


@router.post('/publish/preview')
def preview(body: Preview, db=Depends(engine)):
    return read(db, service.preview, body.model_dump())


@router.post('/publish/confirm')
def confirm(body: Confirm, db=Depends(engine)):
    with writing(db) as session:
        return service.confirm(session, body.model_dump())


@router.post('/rollback')
def rollback(body: Confirm, db=Depends(engine)):
    require(body.preview.get('mode') == 'rollback', 'ROLLBACK_PREVIEW_REQUIRED')
    with writing(db) as session:
        return service.confirm(session, body.model_dump())
