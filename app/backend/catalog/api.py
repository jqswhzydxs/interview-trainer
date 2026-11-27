from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.catalog import service
from backend.catalog.schemas import Filters
from backend.dependencies import engine

router = APIRouter(prefix="/api/catalog", tags=["catalog"])


@router.get("/bootstrap")
def bootstrap(db=Depends(engine)):
    with Session(db) as session:
        session.connection().exec_driver_sql("BEGIN")
        return service.bootstrap(session)


@router.post("/questions")
def questions(filters: Filters, db=Depends(engine)):
    with Session(db) as session:
        session.connection().exec_driver_sql("BEGIN")
        return service.filtered(session, filters)


@router.get("/questions/{identity}")
def question(identity: str, db=Depends(engine)):
    with Session(db) as session:
        session.connection().exec_driver_sql("BEGIN")
        return service.detail(session, identity)
