"""Grouped, server-paged anomaly listing and conditional batch selections.

The browser must never download every anomaly: the list endpoint is compact and
paged, details are fetched one row at a time, and "select all filtered" is
resolved by the server from a filter plus the keys the user unchecked.
"""

import json
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.sync.models import SyncAnomaly, SyncResolution
from backend.sync.service import expand_selection
from test_sync import anomalies, sync_app  # noqa: F401
from test_sync_async import (  # noqa: F401
    CountingPlanner,
    add_anomalies,
    missing_row,
    ready_run,
)


def get(env, run, path="", **params):
    return env["client"].get(f"/api/sync/runs/{run['id']}/anomalies{path}", params=params)


def seed(env, run, missing=25, answers=3):
    rows = [
        (f"missing:fake:{i}", "source_missing", False, missing_row(i))
        for i in range(missing)
    ]
    rows += [
        (
            f"answer:fake:{i}",
            "answer_removed",
            True,
            dict(question_uid=f"q-answer-{i}", title=f"答案题 {i}"),
        )
        for i in range(answers)
    ]
    add_anomalies(env, run, rows)
    return rows


def test_grouped_pagination_and_lazy_detail(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run)

    groups = get(env, run, "/groups").json()
    by_reason = {g["reason_code"]: g for g in groups["items"]}
    assert by_reason["source_missing"]["total"] == 25
    assert by_reason["answer_removed"]["total"] == 3
    assert by_reason["answer_removed"]["blocking"] == 3
    assert groups["unresolved"] == 28
    assert "details" not in json.dumps(groups["items"])

    page = get(env, run, reason_code="source_missing", page=3, page_size=10).json()
    assert page["page"] == 3 and page["page_size"] == 10
    assert page["total"] == 25 and page["total_pages"] == 3
    assert page["reason_code"] == "source_missing"
    assert len(page["items"]) == 5
    assert {item["reason_code"] for item in page["items"]} == {"source_missing"}
    assert page["items"][0]["title"].startswith("伪造题目")
    assert "details" not in page["items"][0]
    assert page["unresolved"] == 28 and page["warnings"] == 25

    key = page["items"][0]["key"]
    detail = get(env, run, "/detail", key=key).json()
    assert detail["key"] == key
    assert detail["details"]["old_question"]["title"] == page["items"][0]["title"]
    assert detail["action"] is None
    assert get(env, run, "/detail", key="missing:absent").status_code == 422


def test_offset_limit_remains_compatible(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run, missing=25, answers=0)
    page = get(env, run, offset=20, limit=10).json()
    assert page["page"] == 3 and page["page_size"] == 10
    assert page["offset"] == 20 and len(page["items"]) == 5
    # Default limit stays small: one page ships ten compact rows, not 137 details.
    default = get(env, run).json()
    assert default["page_size"] == 10 and len(default["items"]) == 10
    with_details = get(env, run, include_details=True, reason_code="source_missing").json()
    assert with_details["items"][0]["details"]["old_question"]["question_uid"]


def test_all_matching_selection_is_expanded_server_side(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run, missing=5, answers=0)
    planner = CountingPlanner(env["service"].planner)
    env["service"].planner = planner
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(
            batches=[
                dict(
                    decision="defer",
                    selection=dict(
                        mode="all_matching",
                        reason_code="source_missing",
                        status="unresolved",
                        excluded_keys=["missing:fake:0"],
                    ),
                )
            ]
        ),
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["accepted"] == 4 and body["queued"] is True
    assert body["decision_revision"] == 1
    assert env["service"].wait_resolve(run["id"], timeout=60)
    assert planner.calls == 1
    with Session(env["db"]) as session:
        keys = set(
            session.scalars(
                select(SyncResolution.anomaly_key).where(
                    SyncResolution.run_id == run["id"]
                )
            )
        )
    assert keys == {f"missing:fake:{i}" for i in range(1, 5)}


def test_explicit_and_conditional_batches_share_one_request(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run, missing=5, answers=2)
    planner = CountingPlanner(env["service"].planner)
    env["service"].planner = planner
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(
            decisions=[
                dict(anomaly_key=f"answer:fake:{i}", action="accept") for i in range(2)
            ],
            batches=[
                dict(
                    decision="keep_snapshot",
                    selection=dict(
                        mode="all_matching",
                        reason_code="source_missing",
                        status="unresolved",
                    ),
                )
            ],
        ),
    )
    assert response.status_code == 202, response.text
    assert response.json()["accepted"] == 7
    assert env["service"].wait_resolve(run["id"], timeout=60)
    assert planner.calls == 1


def test_bulk_action_is_validated_against_reason_code(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run, missing=0, answers=2)
    planner = CountingPlanner(env["service"].planner)
    env["service"].planner = planner
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(
            batches=[
                dict(
                    decision="keep_snapshot",
                    selection=dict(
                        mode="all_matching", reason_code="answer_removed"
                    ),
                )
            ]
        ),
    )
    assert response.status_code == 422, response.text
    assert "不支持" in response.json()["detail"]
    assert planner.calls == 0


def test_empty_selection_is_rejected(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run, missing=2, answers=0)
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(
            batches=[
                dict(
                    decision="defer",
                    selection=dict(
                        mode="all_matching",
                        reason_code="file_split",
                        status="unresolved",
                    ),
                )
            ]
        ),
    )
    assert response.status_code == 422, response.text
    assert "没有可处理" in response.json()["detail"]


def test_impact_accepts_conditional_selection_without_planning(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run, missing=5, answers=0)
    planner = CountingPlanner(env["service"].planner)
    env["service"].planner = planner
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions/impact",
        json=dict(
            batches=[
                dict(
                    decision="deleted",
                    selection=dict(
                        mode="all_matching",
                        reason_code="source_missing",
                        status="unresolved",
                        excluded_keys=["missing:fake:1"],
                    ),
                )
            ]
        ),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 4 and body["ignored"] == 0
    assert body["only_preview"] is True
    assert planner.calls == 0


def fake_row(index, kind="source_missing", resolved=False):
    return SimpleNamespace(
        key=f"missing:{index}",
        kind=kind,
        resolved=resolved,
        details=missing_row(index),
    )


def test_expand_selection_handles_large_groups_without_keys():
    rows = {row.key: row for row in (fake_row(i) for i in range(137))}
    excluded = ["missing:0", "missing:1"]
    expanded = expand_selection(
        rows,
        [
            dict(
                decision="keep_snapshot",
                selection=dict(
                    mode="all_matching",
                    reason_code="source_missing",
                    status="unresolved",
                    excluded_keys=excluded,
                ),
            )
        ],
    )
    assert len(expanded) == 135
    assert {item["anomaly_key"] for item in expanded}.isdisjoint(excluded)
    assert all(item["action"] == "keep_snapshot" for item in expanded)
    assert all(item["question_uid"].startswith("q-fake-") for item in expanded)


def test_expand_selection_rejects_stale_explicit_keys():
    rows = {row.key: row for row in (fake_row(i) for i in range(2))}
    try:
        expand_selection(
            rows,
            [
                dict(
                    decision="defer",
                    selection=dict(mode="explicit", keys=["missing:0", "missing:gone"]),
                )
            ],
        )
    except ValueError as error:
        assert "重新计算" in str(error)
    else:  # pragma: no cover - the call must raise
        raise AssertionError("stale keys must be rejected")


def test_explicit_selection_mode_is_supported(sync_app):
    env = sync_app
    run = ready_run(env)
    seed(env, run, missing=3, answers=0)
    planner = CountingPlanner(env["service"].planner)
    env["service"].planner = planner
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(
            batches=[
                dict(
                    decision="defer",
                    selection=dict(
                        mode="explicit", keys=["missing:fake:0", "missing:fake:2"]
                    ),
                )
            ]
        ),
    )
    assert response.status_code == 202, response.text
    assert response.json()["accepted"] == 2
    assert env["service"].wait_resolve(run["id"], timeout=60)
    assert planner.calls == 1
    with Session(env["db"]) as session:
        keys = set(
            session.scalars(
                select(SyncResolution.anomaly_key).where(
                    SyncResolution.run_id == run["id"]
                )
            )
        )
    assert keys == {"missing:fake:0", "missing:fake:2"}
