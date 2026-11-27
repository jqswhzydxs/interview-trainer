"""Asynchronous preview recomputation: batching, revisions, recovery and
lightweight status. Everything runs on temporary databases and note copies."""

import threading
import time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.catalog.models import Question
from backend.db import writing
from backend.learning.models import LearningProgress
from backend.sync.models import SyncAnomaly, SyncResolution, SyncRun
from test_sync import anomalies, decisions, publish, scan, sync_app  # noqa: F401


class GatedPlanner:
    """Blocks the first recomputation so the API must answer before it finishes."""

    def __init__(self, real):
        self.real = real
        self.calls = 0
        self.started = threading.Event()
        self.release = threading.Event()

    def __call__(self, base, parsed, manifest, decisions=None):
        self.calls += 1
        if self.calls == 1:
            self.started.set()
            assert self.release.wait(20), "test gate was never released"
        return self.real(base, parsed, manifest, decisions)


class CountingPlanner:
    def __init__(self, real):
        self.real = real
        self.calls = 0
        self.sizes = []

    def __call__(self, base, parsed, manifest, decisions=None):
        self.calls += 1
        self.sizes.append(len(decisions or {}))
        return self.real(base, parsed, manifest, decisions)


class BoomPlanner:
    def __init__(self):
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        raise RuntimeError("planner boom")


def ready_run(env):
    env["file"].write_text(
        env["file"].read_text(encoding="utf-8") + "\n\n补充一句说明。\n",
        encoding="utf-8",
    )
    run = scan(env)
    assert run["status"] == "ready", anomalies(env, run)
    return run


def add_anomalies(env, run, rows):
    with writing(env["db"]) as session:
        for key, kind, blocking, details in rows:
            session.add(
                SyncAnomaly(
                    run_id=run["id"],
                    key=key,
                    kind=kind,
                    blocking=blocking,
                    resolved=False,
                    details=details,
                )
            )


def missing_row(index):
    return dict(
        old_question=dict(
            question_uid=f"q-fake-{index}",
            title=f"伪造题目 {index}",
            sources=[
                dict(document_uid="doc-a", file="A.md", verification="current_source")
            ],
        ),
        source=dict(document_uid="doc-a", file="A.md", line=1),
    )


def run_json(env, run):
    return env["client"].get("/api/sync/runs/" + run["id"]).json()


def test_batch_of_126_decisions_runs_one_plan(sync_app):
    env = sync_app
    run = ready_run(env)
    add_anomalies(
        env,
        run,
        [
            (f"missing:fake:{i}", "source_missing", False, missing_row(i))
            for i in range(126)
        ],
    )
    planner = CountingPlanner(env["service"].planner)
    env["service"].planner = planner
    items = [
        dict(anomaly_key=f"missing:fake:{i}", action="keep_snapshot")
        for i in range(126)
    ]
    started = time.perf_counter()
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions", json=dict(decisions=items)
    )
    elapsed = time.perf_counter() - started
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["accepted"] == 126 and body["queued"]
    assert body["status"] == "resolving"
    assert elapsed < 2.0, elapsed  # saving decisions never waits for plan()
    assert env["service"].wait_resolve(run["id"], timeout=120)
    assert planner.calls == 1, planner.calls
    assert planner.sizes == [126]
    assert run_json(env, run)["status"] in ("ready", "blocked")
    with Session(env["db"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(SyncResolution)
                .where(SyncResolution.run_id == run["id"])
            )
            == 126
        )


def test_resolutions_returns_before_plan_and_learning_stays_writable(sync_app):
    env = sync_app
    run = ready_run(env)
    add_anomalies(
        env, run, [("missing:fake:0", "source_missing", False, missing_row(0))]
    )
    planner = GatedPlanner(env["service"].planner)
    env["service"].planner = planner
    started = time.perf_counter()
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(
            decisions=[dict(anomaly_key="missing:fake:0", action="keep_snapshot")]
        ),
    )
    elapsed = time.perf_counter() - started
    assert response.status_code == 202, response.text
    assert elapsed < 2.0, elapsed
    assert run_json(env, run)["status"] == "resolving"
    assert planner.started.wait(10), "background recomputation never started"
    # plan() runs outside any SQLite write transaction: learning writes do not
    # wait for the expensive recomputation.
    write_started = time.perf_counter()
    progress = env["client"].post(
        f"/api/learning/{env['uid']}/progress", json=dict(action="mastered")
    )
    write_elapsed = time.perf_counter() - write_started
    assert progress.status_code == 200, progress.text
    assert write_elapsed < 3.0, write_elapsed
    planner.release.set()
    assert env["service"].wait_resolve(run["id"], timeout=120)
    assert run_json(env, run)["status"] in ("ready", "blocked")


def test_new_decision_during_recompute_discards_stale_result_and_coalesces(sync_app):
    env = sync_app
    run = ready_run(env)
    add_anomalies(
        env,
        run,
        [("missing:fake:0", "source_missing", False, missing_row(0))]
        + [("missing:fake:1", "source_missing", False, missing_row(1))],
    )
    planner = GatedPlanner(env["service"].planner)
    env["service"].planner = planner
    first = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(
            decisions=[dict(anomaly_key="missing:fake:0", action="keep_snapshot")]
        ),
    )
    assert first.status_code == 202, first.text
    assert planner.started.wait(10)
    # Arrives while the first plan() is still running: only bumps the revision
    # and flags a rerun instead of starting a second concurrent computation.
    second = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions",
        json=dict(decisions=[dict(anomaly_key="missing:fake:1", action="defer")]),
    )
    assert second.status_code == 202, second.text
    assert second.json()["accepted"] == 1
    assert second.json()["decision_revision"] == 2
    planner.release.set()
    assert env["service"].wait_resolve(run["id"], timeout=120)
    final = run_json(env, run)
    assert final["status"] in ("ready", "blocked")
    assert final["preview_revision"] == final["decision_revision"] == 2
    assert planner.calls == 2, planner.calls


def title_mismatch_run(env):
    env["file"].write_text(
        env["file"]
        .read_text(encoding="utf-8")
        .replace("1.1.1 什么是事务？", "1.1.1 什么是事务的机制？"),
        encoding="utf-8",
    )
    run = scan(env)
    assert run["status"] == "blocked", anomalies(env, run)
    return run


def test_identical_decision_is_idempotent(sync_app):
    env = sync_app
    run = title_mismatch_run(env)
    match = next(a for a in anomalies(env, run) if a["kind"] == "title_matching")
    item = dict(anomaly_key=match["key"], action="defer")
    first = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions", json=dict(decisions=[item])
    )
    assert first.status_code == 202, first.text
    assert env["service"].wait_resolve(run["id"], timeout=120)
    revision = run_json(env, run)["decision_revision"]
    again = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions", json=dict(decisions=[item])
    )
    assert again.status_code == 202, again.text
    assert again.json()["accepted"] == 0 and not again.json()["queued"]
    assert again.json()["decision_revision"] == revision
    with Session(env["db"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(SyncResolution)
                .where(SyncResolution.run_id == run["id"])
            )
            == 1
        )


def test_failed_recompute_keeps_decisions_and_can_be_retried(sync_app):
    env = sync_app
    run = ready_run(env)
    add_anomalies(
        env, run, [("missing:fake:0", "source_missing", False, missing_row(0))]
    )
    item = dict(anomaly_key="missing:fake:0", action="keep_snapshot")
    real = env["service"].planner
    env["service"].planner = BoomPlanner()
    assert (
        env["client"]
        .post(f"/api/sync/runs/{run['id']}/resolutions", json=dict(decisions=[item]))
        .status_code
        == 202
    )
    assert env["service"].wait_resolve(run["id"], timeout=120)
    failed = run_json(env, run)
    assert failed["status"] == "failed" and "boom" in (failed["error"] or "")
    with Session(env["db"]) as session:
        assert (
            session.scalar(
                select(func.count())
                .select_from(SyncResolution)
                .where(SyncResolution.run_id == run["id"])
            )
            == 1
        )
    env["service"].planner = real
    retry = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions", json=dict(decisions=[item])
    )
    assert retry.status_code == 202, retry.text
    assert retry.json()["retry"] and retry.json()["queued"]
    assert env["service"].wait_resolve(run["id"], timeout=120)
    assert run_json(env, run)["status"] in ("ready", "blocked")


def test_recover_requeues_resolving_and_fails_orphan_states(sync_app):
    env = sync_app
    run = ready_run(env)
    with writing(env["db"]) as session:
        row = session.get(SyncRun, run["id"])
        row.status = "resolving"
        row.decision_revision = 1
        row.preview_revision = 0
    assert env["service"].recover() == [run["id"]]
    assert env["service"].wait_resolve(run["id"], timeout=120)
    recovered = run_json(env, run)
    assert recovered["status"] in ("ready", "blocked")
    assert recovered["preview_revision"] == recovered["decision_revision"] == 1

    with writing(env["db"]) as session:
        row = session.get(SyncRun, run["id"])
        row.status = "publishing"
    assert env["service"].recover() == []
    assert run_json(env, run)["status"] == "failed"


def test_publish_rejects_preview_revision_mismatch(sync_app):
    env = sync_app
    run = ready_run(env)
    with writing(env["db"]) as session:
        row = session.get(SyncRun, run["id"])
        row.decision_revision = row.preview_revision + 1
    response = env["client"].post(f"/api/sync/runs/{run['id']}/publish")
    assert response.status_code == 409, response.text
    assert "重新生成" in response.json()["detail"]


def test_anomalies_pagination_filters_counts_and_keys(sync_app):
    env = sync_app
    run = ready_run(env)
    rows = []
    for i in range(40):
        rows.append((f"missing:page:{i}", "source_missing", True, missing_row(i)))
    for i in range(5):
        rows.append((f"answer:page:{i}", "answer_removed", False, dict()))
    add_anomalies(env, run, rows)
    page = env["client"].get(
        f"/api/sync/runs/{run['id']}/anomalies", params=dict(limit=20)
    ).json()
    assert len(page["items"]) == 20
    assert page["limit"] == 20 and page["offset"] == 0
    assert page["total"] == 45 and page["unresolved"] == 45 and page["resolved"] == 0
    assert page["filtered"] == 45
    assert page["warnings"] == 5
    assert page["by_kind"]["source_missing"] == 40
    assert all(a["resolved"] is False for a in page["items"])
    second = env["client"].get(
        f"/api/sync/runs/{run['id']}/anomalies", params=dict(limit=20, offset=20)
    ).json()
    assert [a["key"] for a in second["items"]][:1] == ["missing:page:20"]
    answer = env["client"].get(
        f"/api/sync/runs/{run['id']}/anomalies",
        params=dict(kind="answer_removed", status="all"),
    ).json()
    assert answer["filtered"] == 5 and all(
        a["kind"] == "answer_removed" for a in answer["items"]
    )
    keys = env["client"].get(
        f"/api/sync/runs/{run['id']}/anomalies/keys",
        params=dict(kind="source_missing"),
    ).json()
    assert keys["total"] == 40 and "details" not in keys
    assert all(k.startswith("missing:page:") for k in keys["keys"])
    # A resolved anomaly disappears from the default page but stays in "all".
    with writing(env["db"]) as session:
        session.scalar(
            select(SyncAnomaly).where(
                SyncAnomaly.run_id == run["id"],
                SyncAnomaly.key == "missing:page:0",
            )
        ).resolved = True
    default = env["client"].get(f"/api/sync/runs/{run['id']}/anomalies").json()
    assert default["unresolved"] == 44 and default["resolved"] == 1
    assert all(a["key"] != "missing:page:0" for a in default["items"])
    everything = env["client"].get(
        f"/api/sync/runs/{run['id']}/anomalies",
        params=dict(status="all", limit=200),
    ).json()
    assert everything["filtered"] == 45


def test_impact_estimate_needs_no_details_and_no_plan(sync_app):
    env = sync_app
    run = ready_run(env)
    planner = CountingPlanner(env["service"].planner)
    env["service"].planner = planner
    add_anomalies(
        env,
        run,
        [
            ("missing:impact:0", "source_missing", True, missing_row(0)),
            ("missing:impact:1", "source_missing", True, missing_row(0)),
        ],
    )
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions/impact",
        json=dict(
            decisions=[
                dict(anomaly_key="missing:impact:0", action="deleted"),
                dict(anomaly_key="missing:impact:1", action="keep_snapshot"),
            ]
        ),
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] == 2 and body["sources"] == 2
    assert body["questions_without_source"] == 1
    assert body["questions_with_other_sources"] == 0
    assert body["only_preview"] is True
    assert planner.calls == 0


def test_version_is_lightweight_and_reads_no_markdown(sync_app, monkeypatch):
    env = sync_app
    run = ready_run(env)
    publish(env, run)
    reads = []
    original = type(env["file"]).read_bytes

    def counting_read(path):
        reads.append(str(path))
        return original(path)

    monkeypatch.setattr(type(env["file"]), "read_bytes", counting_read)
    response = env["client"].get("/api/catalog/version")
    assert response.status_code == 200
    body = response.json()
    assert "report" not in body
    assert body["status"] in ("latest", "changed")
    assert body["version"] == run["target_version"]
    assert len(response.content) < 2048, len(response.content)
    assert reads == [], reads


def test_batch_delete_keeps_question_identity_and_learning(sync_app):
    env = sync_app
    env["client"].post(
        f"/api/learning/{env['uid']}/progress", json=dict(action="mastered")
    ).raise_for_status()
    env["client"].post(
        f"/api/review/{env['uid']}", json=dict(action="checkin")
    ).raise_for_status()
    env["file"].unlink()
    run = scan(env)
    assert run["status"] == "blocked", anomalies(env, run)
    missing = [a for a in anomalies(env, run) if a["kind"] == "source_missing"]
    assert len(missing) == 2
    decisions(
        env,
        run,
        [dict(anomaly_key=a["key"], action="deleted") for a in missing],
    )
    with Session(env["db"]) as session:
        question = session.scalar(
            select(Question).where(Question.question_uid == env["uid"])
        )
        assert question is not None and question.question_uid == env["uid"]
        progress = session.scalar(
            select(LearningProgress).where(
                LearningProgress.question_id == env["uid"]
            )
        )
        assert progress is not None and progress.status == "mastered"
    # Publishing a catalog whose single note disappeared is an edge case; the
    # important invariant is that identity and learning rows survive regardless.
    response = env["client"].post(f"/api/sync/runs/{run['id']}/publish")
    assert response.status_code in (200, 409, 422), response.text
    with Session(env["db"]) as session:
        assert (
            session.scalar(select(Question).where(Question.question_uid == env["uid"]))
        ) is not None
