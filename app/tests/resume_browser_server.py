"""Disposable browser server with offline resume provider and a tiny real bank."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alembic import command
from alembic.config import Config
from test_resume_question_imports import QuestionProvider

from backend.catalog.models import BankVersion
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.learning.models import AppSetting
from backend.main import create_app
from backend.sync.config import SyncSettings
from backend.sync.identity import document_uid, enrich_question, legacy_id
from backend.sync.parser import isolated_parser
from backend.sync.payload import rebuild, statistics
from backend.sync.repository import apply_catalog, now


class BrowserProvider(QuestionProvider):
    def generate_json(self, messages):
        time.sleep(0.4)
        return super().generate_json(messages)


if __name__ == "__main__":
    import uvicorn

    database = Path(sys.argv[1]).resolve()
    if (
        not database.is_relative_to((ROOT / "tests/artifacts").resolve())
        or database.exists()
    ):
        raise SystemExit("Browser database must be new and under tests/artifacts")
    database.parent.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_URL"] = "sqlite:///" + database.as_posix()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    notes = database.parent / "notes"
    notes.mkdir()
    (notes / "Java.md").write_text(
        "# Java\n\n### 1.1.1 什么是事务？\n\n事务保持一致性。\n\n### 1.1.2 什么是索引？\n\n索引用于检索。\n",
        encoding="utf-8",
    )
    config = database.parent / "notes.json"
    config.write_text(
        json.dumps(
            {
                "files": [
                    {
                        "key": "java",
                        "path": "Java.md",
                        "aliases": [],
                        "role": "questions",
                        "module": "java",
                        "required": True,
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    settings = SyncSettings(notes, config)
    manifest = [
        dict(f, id=document_uid(f["path"]), content_version=1)
        for f in settings.read_manifest()
    ]
    document = isolated_parser(manifest).Document("Java.md")
    questions = []
    for pos in [2, 6]:
        title = document.headings[pos][1]
        source = document.extract(pos, [2, 6])
        source["verification"] = "current_source"
        questions.append(
            enrich_question(
                {
                    "id": legacy_id(title),
                    "q": title,
                    "c": "java",
                    "f": "unrated",
                    "sources": [source],
                    "topics": [],
                    "primary": 0,
                    "active": True,
                    "kind": "knowledge",
                    "details": {"project_name": "商城", "module": "事务与数据库"},
                }
            )
        )
    payload = rebuild(
        {"questions": questions, "topics": [], "modules": [["java", "Java", "#123456"]]}
    )
    engine = make_engine()
    with writing(engine) as session:
        session.add(BankVersion(id="empty", created_at=now(), report={}))
        session.add(
            AppSetting(
                key="bank", value={"version": "empty", "modules": payload["modules"]}
            )
        )
        session.flush()
        apply_catalog(
            session, payload, manifest, "resume-browser-v1", statistics(payload)
        )
    app = create_app(engine, settings, resume_provider=BrowserProvider())
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[2]), access_log=False)
