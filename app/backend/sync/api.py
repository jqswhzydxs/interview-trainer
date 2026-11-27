"""HTTP surface for note synchronisation.

Anomalies are served as compact rows: the list only carries what the grouped
page needs (title, reason code, decision state). Full details are fetched one
row at a time through ``/anomalies/detail`` so a 137-item preview never ships
hundreds of kilobytes of excerpts to the browser.
"""

from math import ceil
from typing import Literal

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from backend.sync.models import SyncAnomaly, SyncChange, SyncResolution

router = APIRouter(prefix="/api/sync", tags=["sync"])
version_router = APIRouter(prefix="/api/catalog", tags=["catalog"])

ACTIONS = Literal["same", "new", "deleted", "defer", "accept", "keep_snapshot"]
STATUS = Literal["unresolved", "resolved", "all"]


class Decision(BaseModel):
    anomaly_key: str = Field(min_length=1, max_length=300)
    action: ACTIONS
    question_uid: str | None = None
    candidate_ids: list[str] = Field(default_factory=list, max_length=200)


class Selection(BaseModel):
    """Server-side selector so "all filtered" never needs every key in the browser."""

    mode: Literal["explicit", "all_matching"] = "explicit"
    reason_code: str | None = Field(default=None, max_length=80)
    status: STATUS = "unresolved"
    excluded_keys: list[str] = Field(default_factory=list, max_length=5000)
    keys: list[str] = Field(default_factory=list, max_length=5000)


class BatchDecision(BaseModel):
    decision: ACTIONS
    selection: Selection
    question_uid: str | None = None
    candidate_ids: list[str] = Field(default_factory=list, max_length=200)


class Decisions(BaseModel):
    # One batch keeps one recomputation: a whole page or "all filtered" action
    # is submitted together instead of multiplying full plan() runs.
    decisions: list[Decision] = Field(default_factory=list, max_length=2000)
    batches: list[BatchDecision] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _at_least_one(self):
        if not self.decisions and not self.batches:
            raise ValueError("请至少提交一条决定")
        return self


class DecisionKeys(BaseModel):
    """Impact estimate for batch actions; nothing is saved and no plan runs."""

    decisions: list[Decision] = Field(default_factory=list, max_length=2000)
    batches: list[BatchDecision] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _at_least_one(self):
        if not self.decisions and not self.batches:
            raise ValueError("请至少提交一条决定")
        return self


def reason_code(row) -> str:
    """Stable grouping key. ``kind`` is the planner's enum; details may refine it."""
    return (row.details or {}).get("reason_code") or row.kind


# Mirrors ``reason_code`` in SQL so grouping, filtering and "select all filtered"
# all see the same stable key.
REASON_CODE = func.coalesce(
    func.json_extract(SyncAnomaly.details, "$.reason_code"), SyncAnomaly.kind
)


def anomaly_item(row, action: str | None = None):
    details = row.details or {}
    old = details.get("old_question") or {}
    olds = details.get("old_questions") or []
    candidate = details.get("candidate") or {}
    title = (
        old.get("title")
        or details.get("title")
        or (olds[0].get("title") if olds else None)
        or candidate.get("title")
        or ""
    )
    uid = old.get("question_uid")
    if not uid and len(olds) == 1:
        uid = olds[0].get("question_uid")
    return dict(
        key=row.key,
        kind=row.kind,
        reason_code=reason_code(row),
        blocking=bool(row.blocking),
        resolved=bool(row.resolved),
        title=title,
        question_uid=uid,
        candidates=len(olds),
        action=action or (details.get("decision") or {}).get("action") or None,
    )


def anomaly_query(
    run_id,
    kind=None,
    blocking=None,
    resolved=None,
    status="unresolved",
    reason=None,
    columns=SyncAnomaly,
):
    query = select(columns).where(SyncAnomaly.run_id == run_id)
    if kind:
        query = query.where(SyncAnomaly.kind == kind)
    if reason:
        # Same definition the batch expander uses: explicit reason_code first,
        # then the anomaly kind. Listing and selecting must agree on groups.
        query = query.where(REASON_CODE == reason)
    if blocking is not None:
        query = query.where(SyncAnomaly.blocking == blocking)
    if resolved is not None:
        query = query.where(SyncAnomaly.resolved == resolved)
    if status == "unresolved":
        query = query.where(SyncAnomaly.resolved.is_(False))
    elif status == "resolved":
        query = query.where(SyncAnomaly.resolved.is_(True))
    return query


def anomaly_counts(session, run_id):
    row = session.execute(
        select(
            func.count(),
            func.sum(case((SyncAnomaly.resolved.is_(False), 1), else_=0)),
            func.sum(case((SyncAnomaly.resolved.is_(True), 1), else_=0)),
            func.sum(case((SyncAnomaly.blocking.is_(False), 1), else_=0)),
        ).where(SyncAnomaly.run_id == run_id)
    ).one()
    counts = dict(
        total=int(row[0] or 0),
        unresolved=int(row[1] or 0),
        resolved=int(row[2] or 0),
        warnings=int(row[3] or 0),
    )
    by_kind = dict(
        session.execute(
            select(SyncAnomaly.kind, func.count())
            .where(SyncAnomaly.run_id == run_id, SyncAnomaly.resolved.is_(False))
            .group_by(SyncAnomaly.kind)
        ).all()
    )
    return counts, by_kind


def page_numbers(page, page_size, offset, limit):
    size = page_size or limit or 10
    size = max(1, min(size, 200))
    if page and page > 0:
        start = (page - 1) * size
    else:
        start = offset or 0
        page = start // size + 1
    return page, size, start


@router.post("/scan")
def scan(request: Request):
    return request.app.state.sync.start_scan()


@router.get("/runs/{run_id}")
def run(run_id: str, request: Request):
    return request.app.state.sync.get_run(run_id)


@router.get("/runs/{run_id}/changes")
def changes(
    run_id: str,
    request: Request,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    risk: str | None = None,
    kind: str | None = None,
):
    request.app.state.sync.get_run(run_id)
    with Session(request.app.state.engine) as session:
        query = select(SyncChange).where(SyncChange.run_id == run_id)
        if risk:
            query = query.where(SyncChange.risk == risk)
        if kind:
            query = query.where(SyncChange.kind == kind)
        count = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.scalars(
            query.order_by(SyncChange.id).offset(offset).limit(limit)
        )
        return dict(
            items=[
                {c.name: getattr(row, c.name) for c in row.__table__.columns}
                for row in rows
            ],
            total=count,
            offset=offset,
            limit=limit,
        )


@router.get("/runs/{run_id}/anomalies/groups")
def anomaly_groups(
    run_id: str,
    request: Request,
    status: STATUS = "unresolved",
    kind: str | None = None,
    reason_code: str | None = None,
):
    """Group counters only: the page can render section headers before any rows."""
    request.app.state.sync.get_run(run_id)
    with Session(request.app.state.engine) as session:
        counts, _ = anomaly_counts(session, run_id)
        query = select(
            REASON_CODE,
            func.count(),
            func.sum(case((SyncAnomaly.blocking.is_(True), 1), else_=0)),
            func.sum(case((SyncAnomaly.resolved.is_(True), 1), else_=0)),
        ).where(SyncAnomaly.run_id == run_id)
        if kind:
            query = query.where(SyncAnomaly.kind == kind)
        if reason_code:
            query = query.where(REASON_CODE == reason_code)
        if status == "unresolved":
            query = query.where(SyncAnomaly.resolved.is_(False))
        elif status == "resolved":
            query = query.where(SyncAnomaly.resolved.is_(True))
        rows = session.execute(query.group_by(REASON_CODE)).all()
        groups = [
            dict(
                reason_code=row[0],
                total=int(row[1] or 0),
                blocking=int(row[2] or 0),
                resolved=int(row[3] or 0),
            )
            for row in rows
        ]
        groups.sort(key=lambda g: (-g["blocking"], -g["total"], g["reason_code"]))
        return dict(items=groups, **counts, status=status, kind=kind)

@router.get("/runs/{run_id}/anomalies")
def anomalies(
    run_id: str,
    request: Request,
    page: int | None = Query(None, ge=1),
    page_size: int | None = Query(None, ge=1, le=200),
    offset: int = Query(0, ge=0),
    limit: int | None = Query(None, ge=1, le=200),
    kind: str | None = None,
    reason_code: str | None = None,
    blocking: bool | None = None,
    resolved: bool | None = None,
    status: STATUS = "unresolved",
    include_details: bool = False,
):
    request.app.state.sync.get_run(run_id)
    reason = reason_code or kind
    page, size, start = page_numbers(page, page_size, offset, limit)
    with Session(request.app.state.engine) as session:
        counts, by_kind = anomaly_counts(session, run_id)
        query = anomaly_query(
            run_id,
            reason=reason,
            blocking=blocking,
            resolved=resolved,
            status=status,
        )
        total = int(
            session.scalar(select(func.count()).select_from(query.subquery())) or 0
        )
        rows = list(
            session.scalars(
                query.order_by(SyncAnomaly.blocking.desc(), SyncAnomaly.id)
                .offset(start)
                .limit(size)
            )
        )
        actions = dict(
            session.execute(
                select(SyncResolution.anomaly_key, SyncResolution.decision).where(
                    SyncResolution.run_id == run_id,
                    SyncResolution.anomaly_key.in_([r.key for r in rows] or [""]),
                )
            ).all()
        )
        items = []
        for row in rows:
            stored = (actions.get(row.key) or {}).get("action")
            item = anomaly_item(row, stored)
            if include_details:
                item["details"] = row.details
            items.append(item)
        return dict(
            items=items,
            page=page,
            page_size=size,
            total=total,
            total_pages=ceil(total / size) if size else 0,
            reason_code=reason,
            offset=start,
            limit=size,
            status=status,
            overall_total=counts["total"],
            unresolved=counts["unresolved"],
            resolved=counts["resolved"],
            warnings=counts["warnings"],
            by_kind=by_kind,
            filtered=total,
        )


@router.get("/runs/{run_id}/anomalies/keys")
def anomaly_keys(
    run_id: str,
    request: Request,
    kind: str | None = None,
    reason_code: str | None = None,
    blocking: bool | None = None,
    resolved: bool | None = None,
    status: STATUS = "unresolved",
    limit: int = Query(2000, ge=1, le=20000),
):
    """Stable keys for legacy callers; the batch endpoint selects server-side."""
    request.app.state.sync.get_run(run_id)
    with Session(request.app.state.engine) as session:
        query = anomaly_query(
            run_id,
            reason=reason_code or kind,
            blocking=blocking,
            resolved=resolved,
            status=status,
        )
        keys = list(
            session.scalars(
                query.order_by(SyncAnomaly.blocking.desc(), SyncAnomaly.id)
                .limit(limit)
                .with_only_columns(SyncAnomaly.key)
            )
        )
        return dict(keys=keys, total=len(keys))


@router.get("/runs/{run_id}/anomalies/detail")
def anomaly_detail(run_id: str, request: Request, key: str = Query(min_length=1)):
    """One anomaly with its full details, loaded only when the row is expanded."""
    request.app.state.sync.get_run(run_id)
    with Session(request.app.state.engine) as session:
        row = session.scalar(
            select(SyncAnomaly).where(
                SyncAnomaly.run_id == run_id, SyncAnomaly.key == key
            )
        )
        if row is None:
            raise ValueError("异常不存在或已被重新计算")
        resolution = session.scalar(
            select(SyncResolution).where(
                SyncResolution.run_id == run_id,
                SyncResolution.anomaly_key == key,
            )
        )
        item = anomaly_item(row, (resolution.decision or {}).get("action") if resolution else None)
        item["details"] = row.details
        item["decision"] = (resolution.decision or {}) if resolution else {}
        return item


@router.post("/runs/{run_id}/resolutions", status_code=202)
def resolutions(run_id: str, payload: Decisions, request: Request):
    return request.app.state.sync.resolutions(
        run_id,
        [d.model_dump(exclude_none=True) for d in payload.decisions],
        [b.model_dump(exclude_none=True) for b in payload.batches],
    )


@router.post("/runs/{run_id}/resolutions/impact")
def impact(run_id: str, payload: DecisionKeys, request: Request):
    return request.app.state.sync.impact(
        run_id,
        [d.model_dump(exclude_none=True) for d in payload.decisions],
        [b.model_dump(exclude_none=True) for b in payload.batches],
    )


@router.post("/runs/{run_id}/publish")
def publish(run_id: str, request: Request):
    return request.app.state.sync.publish(run_id)


@router.post("/versions/{version_id}/rollback")
def rollback(version_id: str, request: Request):
    return request.app.state.sync.rollback(version_id)


@router.get("/history")
def history(
    request: Request, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)
):
    return request.app.state.sync.history(offset, limit)


@version_router.get("/version")
def version(request: Request):
    return request.app.state.sync.version()


@version_router.get("/versions/{version_id}/report")
def version_report(version_id: str, request: Request):
    return request.app.state.sync.version_report(version_id)
