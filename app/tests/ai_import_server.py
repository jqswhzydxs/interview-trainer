"""Disposable real-browser server. Never opens the user's production database."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from alembic import command
from alembic.config import Config

from backend.catalog.models import BankVersion
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.learning.models import AppSetting
from backend.main import create_app
from backend.sync.config import SyncSettings
from backend.sync.repository import apply_catalog, now


class TableFakeProvider:
    name, model, configured = "fake", "offline-browser", True

    def test_connection(self):
        return True

    def analyze_chunks(self, chunks, allow_generation=False):
        return [seed for chunk in chunks for seed in chunk["seeds"]]

    def analyze_document(self, document, allow_generation=False):
        return self.analyze_chunks(document.chunks(24000), allow_generation)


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
    (notes / "示例.md").write_text("# 示例\n", encoding="utf-8")
    config = database.parent / "notes.json"
    config.write_text(
        json.dumps(
            dict(
                files=[
                    dict(
                        key="example",
                        path="示例.md",
                        aliases=[],
                        role="questions",
                        module="algo",
                        required=True,
                    )
                ]
            )
        ),
        encoding="utf-8",
    )
    engine = make_engine()
    with writing(engine) as session:
        session.add(BankVersion(id="empty", created_at=now(), report={}))
        session.add(AppSetting(key="bank", value=dict(version="empty", modules=[])))
        session.flush()
        apply_catalog(
            session,
            dict(questions=[], nodes=[], edges=[], topics=[], modules=[]),
            [],
            "browser-base",
            {},
        )
    app = create_app(engine, SyncSettings(notes, config), TableFakeProvider())
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[2]))
