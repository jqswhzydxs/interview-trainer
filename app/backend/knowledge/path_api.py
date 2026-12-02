"""Local scoped goal commands and pure path reads; no implicit publication."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session
from backend.dependencies import engine
from backend.db import writing
from . import goals, path_service
from .path_schemas import GoalPreviewRequest, GoalConfirmRequest, GoalDeletePreviewRequest, OpenPathQuestionRequest
from .path_errors import require_path

router = APIRouter(prefix='/api/learning-path', tags=['learning paths'])


def read(db, function, *args, **kwargs):
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        return function(session, *args, **kwargs)


@router.get('/capabilities')
def capabilities(db=Depends(engine)):
    return read(db, goals.capabilities)


@router.get('/goals')
def list_goals(scope: str = 'public', db=Depends(engine)):
    return read(db, goals.list_goals, scope)


@router.get('/goals/{identity}')
def get_goal(identity: str, scope: str = 'public', db=Depends(engine)):
    return read(db, goals.get, identity, scope, history=True)


@router.post('/goals/preview')
def preview(body: GoalPreviewRequest, db=Depends(engine)):
    require_path(body.expected_revision_id is None, 'GOAL_COMMAND_INVALID')
    return read(db, goals.preview, body.scope, body.draft.model_dump())


@router.post('/goals/confirm')
def confirm(body: GoalConfirmRequest, db=Depends(engine)):
    with writing(db) as session:
        return goals.confirm(session, 'create', body.model_dump())


@router.post('/goals/{identity}/revisions/preview')
def revision_preview(identity: str, body: GoalPreviewRequest, db=Depends(engine)):
    require_path(body.expected_revision_id is not None, 'EXPECTED_REVISION_REQUIRED')
    return read(db, goals.preview, body.scope, body.draft.model_dump(), identity=identity,
                expected_revision_id=body.expected_revision_id, action='revise')


@router.post('/goals/{identity}/revisions/confirm')
def revision_confirm(identity: str, body: GoalConfirmRequest, db=Depends(engine)):
    with writing(db) as session:
        return goals.confirm(session, 'revise', body.model_dump(), identity=identity)


@router.post('/goals/{identity}/delete/preview')
def delete_preview(identity: str, body: GoalDeletePreviewRequest, db=Depends(engine)):
    return read(db, goals.preview, body.scope, identity=identity,
                expected_revision_id=body.expected_revision_id, action='delete')


@router.delete('/goals/{identity}')
def delete(identity: str, body: GoalConfirmRequest, scope: str | None = None, db=Depends(engine)):
    require_path(scope is None or scope == body.scope, 'SCOPE_MISMATCH', 404)
    with writing(db) as session:
        return goals.confirm(session, 'delete', body.model_dump(), identity=identity)


@router.post('/compute')
def compute(body: dict, response: Response, db=Depends(engine)):
    response.headers['Cache-Control'] = 'no-store'
    return path_service.compute(db, body)


@router.post('/open/validate')
def validate_open(body: OpenPathQuestionRequest, response: Response, db=Depends(engine)):
    response.headers['Cache-Control'] = 'no-store'
    opening_fields = {'knowledge_id', 'question_id', 'question_kind', 'question_scope'}
    values = body.model_dump()
    return path_service.compute(db, {k: v for k, v in values.items() if k not in opening_fields},
                                opening={k: values[k] for k in opening_fields})
