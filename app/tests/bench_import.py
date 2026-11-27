"""Profile the AI-import review endpoints on a copy of the real study database.

    .venv\\Scripts\\python.exe tests/bench_import.py

Never touches data/study.db: the SQLite backup API copies it to a temp dir.
"""

import cProfile
import io
import json
import pstats
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from backend.ai.models import ImportItem, ImportRun  # noqa: E402
from backend.db import make_engine  # noqa: E402
from backend.main import create_app  # noqa: E402


def copy_database(source: Path, target: Path) -> None:
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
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


def timed(label, fn, report):
    started = time.perf_counter()
    value = fn()
    report[label] = round(time.perf_counter() - started, 3)
    return value


def main() -> int:
    source = APP / "data" / "study.db"
    if not source.exists():
        print(json.dumps({"error": "missing data/study.db"}))
        return 2
    workdir = Path(tempfile.mkdtemp(prefix="import-bench-"))
    target = workdir / "study.db"
    copy_database(source, target)
    engine = make_engine(f"sqlite:///{target.as_posix()}")
    app = create_app(engine)
    report = {}
    with Session(engine) as session:
        runs = list(
            session.scalars(select(ImportRun).order_by(ImportRun.created_at.desc()))
        )
        report["runs"] = [
            dict(id=r.id, status=r.status, filename=r.filename, content=len(r.content or ""))
            for r in runs[:5]
        ]
        chosen = next(
            (r for r in runs if session.scalar(select(ImportItem.id).where(ImportItem.run_id == r.id))),
            None,
        )
        if not chosen:
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0
        run_id = chosen.id
        items = list(session.scalars(select(ImportItem).where(ImportItem.run_id == run_id)))
        report["items"] = len(items)
        item = items[0]
        report["item_id"] = item.id
        report["content_bytes"] = len(chosen.content.encode())

    with TestClient(app) as client:
        full = timed("get_import", lambda: client.get(f"/api/imports/{run_id}"), report)
        report["get_import_bytes"] = len(full.content)
        timed("get_import_warm", lambda: client.get(f"/api/imports/{run_id}"), report)
        data = full.json()
        report["get_import_status"] = data["status"]
        revision = data["revision"]

        def edit():
            return client.patch(
                f"/api/imports/{run_id}/items/{item.id}",
                json=dict(revision=revision, fields={"module": "性能测试模块"}),
            )

        response = timed("edit_item", edit, report)
        report["edit_status"] = response.status_code
        report["edit_bytes"] = len(response.content)
        if response.status_code == 200:
            revision = response.json()["revision"]

        def batch():
            return client.post(
                f"/api/imports/{run_id}/items/batch",
                json=dict(item_ids=[i.id for i in items], min_confidence=0.0),
            )

        response = timed("batch_accept", batch, report)
        report["batch_status"] = response.status_code
        report["batch_bytes"] = len(response.content)

        if report.get("edit_status") == 200:
            run_again = client.get(f"/api/imports/{run_id}").json()
            profiler = cProfile.Profile()
            profiler.enable()
            client.patch(
                f"/api/imports/{run_id}/items/{items[1].id}",
                json=dict(revision=run_again["revision"], fields={"module": "性能测试模块2"}),
            )
            profiler.disable()
            stream = io.StringIO()
            pstats.Stats(profiler, stream=stream).sort_stats("cumulative").print_stats(18)
            report["profile"] = stream.getvalue().splitlines()[-24:]

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
