"""Measure the note-sync preview pipeline on a copy of the real study database.

Run from the app directory:

    .venv\\Scripts\\python.exe tests/bench_sync.py

The script never touches data/study.db: it copies it (SQLite backup API) into a
throw-away directory, scans the real notes with the real parser/planner, then
records request sizes and latency for the endpoints changed by the async
preview work. It prints a JSON report and exits non-zero only on hard errors.
"""

import gzip
import json
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.db import make_engine  # noqa: E402
from backend.main import create_app  # noqa: E402
from backend.sync.models import SyncAnomaly, SyncChange, SyncPreview, SyncRun  # noqa: E402


def copy_database(source: Path, target: Path) -> None:
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    # The copy may predate the newest migrations; bring it to head in place.
    import os

    from alembic import command
    from alembic.config import Config

    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = "sqlite:///" + target.as_posix()
    try:
        command.upgrade(Config(str(APP / "alembic.ini")), "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous


def payload_bytes(run: SyncRun) -> int:
    return len(json.dumps(run.staged or {}, ensure_ascii=False, separators=(",", ":")).encode())


def main() -> int:
    report = {}
    source = APP / "data" / "study.db"
    if not source.exists():
        print(json.dumps({"error": f"missing {source}"}))
        return 2
    workdir = Path(tempfile.mkdtemp(prefix="sync-bench-"))
    target = workdir / "study.db"
    copy_database(source, target)
    engine = make_engine(f"sqlite:///{target.as_posix()}")
    app = create_app(engine)
    durations = []
    with TestClient(app) as client:
        service = app.state.sync
        started = time.perf_counter()
        scan_response = client.post("/api/sync/scan")
        run_id = scan_response.json()["run_id"]
        service.future.result(timeout=300)
        report["scan_seconds"] = round(time.perf_counter() - started, 3)
        with Session(engine) as session:
            run = session.get(SyncRun, run_id)
            stage_bytes = payload_bytes(run)
            staged = run.staged or {}
            anomalies = session.scalars(
                select(SyncAnomaly).where(SyncAnomaly.run_id == run_id)
            ).all()
            changes = session.scalar(
                select(func.count())
                .select_from(SyncChange)
                .where(SyncChange.run_id == run_id)
            )
            preview = session.get(SyncPreview, run_id)
            report["run"] = {
                "status": run.status,
                "questions": (run.summary or {}).get("after"),
                "anomalies": len(anomalies),
                "unresolved": sum(1 for a in anomalies if not a.resolved),
                "warnings": sum(1 for a in anomalies if not a.blocking),
                "changes": changes,
                "staged_bytes": stage_bytes,
                "preview_bytes": len(preview.payload) if preview else 0,
            }
            kinds = Counter(a.kind for a in anomalies if not a.resolved)
            report["run"]["unresolved_by_kind"] = dict(kinds)
            # Size the old, unpaginated anomalies response exactly as the API
            # used to serialise it (every column of every row).
            old_rows = [
                {c.name: getattr(a, c.name) for c in a.__table__.columns} for a in anomalies
            ]
            report["old_anomalies_bytes"] = len(
                json.dumps({"items": old_rows}, ensure_ascii=False).encode()
            )
            decisions = [
                {"anomaly_key": a.key, "action": "defer"}
                for a in anomalies
                if not a.resolved
            ][:126]

        version_started = time.perf_counter()
        version_response = client.get("/api/catalog/version")
        report["version"] = {
            "bytes": len(version_response.content),
            "seconds": round(time.perf_counter() - version_started, 4),
            "has_report": "report" in version_response.json(),
        }
        repeats = []
        for _ in range(4):
            again = time.perf_counter()
            client.get("/api/catalog/version")
            repeats.append(round(time.perf_counter() - again, 4))
        report["version"]["repeat_seconds"] = repeats
        first_page = client.get(
            f"/api/sync/runs/{run_id}/anomalies?page=1&page_size=10"
        )
        report["anomalies_first_page"] = {
            "bytes": len(first_page.content),
            "gzip_bytes": len(gzip.compress(first_page.content)),
            "items": len(first_page.json()["items"]),
            "total": first_page.json()["total"],
            "total_pages": first_page.json()["total_pages"],
        }
        groups = client.get(f"/api/sync/runs/{run_id}/anomalies/groups")
        report["anomalies_groups"] = {
            "bytes": len(groups.content),
            "items": groups.json()["items"],
        }
        keys = client.get(f"/api/sync/runs/{run_id}/anomalies/keys")
        report["anomalies_keys"] = {
            "bytes": len(keys.content),
            "keys": len(keys.json()["keys"]),
        }
        impact = client.post(
            f"/api/sync/runs/{run_id}/resolutions/impact",
            json={"decisions": decisions[:40]},
        )
        report["impact"] = {
            "status": impact.status_code,
            "bytes": len(impact.content),
            "body": impact.json(),
        }

        original = service.planner
        calls = []

        def timed(*args, **kwargs):
            started_at = time.perf_counter()
            result = original(*args, **kwargs)
            calls.append(round(time.perf_counter() - started_at, 3))
            return result

        service.planner = timed
        submit_started = time.perf_counter()
        response = client.post(
            f"/api/sync/runs/{run_id}/resolutions", json={"decisions": decisions}
        )
        submit_seconds = time.perf_counter() - submit_started
        body = response.json()
        service.wait_resolve(run_id, timeout=300)
        report["batch"] = {
            "decisions": len(decisions),
            "status_code": response.status_code,
            "submit_seconds": round(submit_seconds, 3),
            "submit_bytes": len(response.content),
            "queued": body.get("queued"),
            "accepted": body.get("accepted"),
            "plan_calls": len(calls),
            "plan_seconds": calls,
            "wall_until_ready": round(time.perf_counter() - submit_started, 3),
        }
        with Session(engine) as session:
            run = session.get(SyncRun, run_id)
            report["batch"]["final_status"] = run.status
            report["batch"]["decision_revision"] = run.decision_revision
            report["batch"]["preview_revision"] = run.preview_revision
            report["after"] = {
                "staged_bytes": payload_bytes(run),
                "anomalies": session.scalar(
                    select(func.count())
                    .select_from(SyncAnomaly)
                    .where(SyncAnomaly.run_id == run_id)
                ),
            }
    report["workdir"] = str(workdir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
