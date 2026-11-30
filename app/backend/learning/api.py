from typing import Literal
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends
from backend.dependencies import engine
from backend.db import writing
from backend.catalog.schemas import Filters
from backend.catalog.service import detail
from backend.learning import service

router = APIRouter(prefix="/api/learning", tags=["learning"])


class Action(BaseModel):
    action: Literal["view", "weak", "mastered", "clear"]


class Navigation(BaseModel):
    filters: Filters
    mode: Literal["sequential", "random"]
    current: str | None = None
    delta: int = Field(default=0, ge=-1, le=1)


class Preference(BaseModel):
    value: dict


@router.post("/{identity}/progress")
def progress(identity: str, body: Action, db=Depends(engine)):
    with writing(db) as session:
        detail(session, identity)
        return service.progress_action(session, identity, body.action)


@router.post("/navigate")
def navigate(body: Navigation, db=Depends(engine)):
    from backend.review import online
    from backend.review.registry import profiles
    rows, snapshot = online.catalog_pool(db, body.filters)
    with writing(db) as session:
        current = online.capture(session)
        modern = current['policy']['profile_id'] != profiles()['fixed']['id']
        if modern and (online.snapshot_hash(current) != online.snapshot_hash(snapshot) or current['local_day'] != snapshot['local_day']):
            raise online.ReviewError('FACTS_CHANGED', '题库或计划已变化，请刷新')
        return service.navigate(
            session, body.filters, body.mode, body.current, body.delta,
            pool_override=[q['id'] for q in rows] if modern else None,
        )


@router.put("/preferences/{view}")
def preferences(
    view: Literal["all", "resume", "review", "app"],
    body: Preference,
    db=Depends(engine),
):
    import json

    if len(json.dumps(body.value)) > 100000:
        raise ValueError("偏好设置过大")
    with writing(db) as session:
        service.save_setting(session, "ui:" + view, body.value)
    return {"saved": True}
