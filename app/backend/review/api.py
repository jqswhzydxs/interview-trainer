from typing import Literal
from pydantic import BaseModel
from sqlalchemy.orm import Session
from fastapi import APIRouter, Depends
from backend.dependencies import engine
from backend.db import writing
from backend.catalog.service import detail
from backend.review import service

router = APIRouter(prefix="/api/review", tags=["review"])


class ReviewAction(BaseModel):
    action: Literal["checkin", "undo-checkin", "forget", "undo-forget"]


@router.get("")
def snapshot(db=Depends(engine)):
    with Session(db) as session:
        return service.snapshot(session)


@router.post("/{identity}")
def action(identity: str, body: ReviewAction, db=Depends(engine)):
    with writing(db) as session:
        detail(session, identity)
        return service.act(session, identity, body.action)
