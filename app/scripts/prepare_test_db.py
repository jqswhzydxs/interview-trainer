"""Create an isolated database; refuses to overwrite any existing file."""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.config import ROOT
from backend.db import make_engine, writing
from alembic import command
from alembic.config import Config
from importer.build import publish

target = Path(sys.argv[1]).resolve()
allowed = (ROOT / "tests/artifacts").resolve()
if not target.is_relative_to(allowed) or target.exists():
    raise SystemExit("Test database must be a new file under app/tests/artifacts")
target.parent.mkdir(parents=True, exist_ok=True)
os.environ["DATABASE_URL"] = "sqlite:///" + target.as_posix()
command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
engine = make_engine()
with writing(engine) as session:
    report = publish(session)
with writing(engine) as session:
    assert publish(session)["reused"]
engine.dispose()
print("EMPTY_DB_REBUILD_OK", report["allQuestions"], report["version"])
