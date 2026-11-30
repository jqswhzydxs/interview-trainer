import os
import shutil
import subprocess
import sqlite3
from contextlib import closing
from pathlib import Path
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from backend.db import make_engine, writing
from backend.main import create_app
from backend.config import ROOT
from importer.build import publish
from importer.legacy import parser as old
from backend.sync.config import SyncSettings


@pytest.fixture(scope="session", autouse=True)
def frozen_registered_notes(tmp_path_factory):
    """Exercise the historical baseline in copies, including missing tracked inputs.

    A locally removed note must neither be recreated in the workspace nor make
    the regression suite depend on destructive restoration of user files.
    """
    settings = SyncSettings.default()
    folder = tmp_path_factory.mktemp("registered-notes")
    repo = Path(os.getenv("BASELINE_GIT_ROOT", str(settings.notes_root)))
    baseline_ref = os.getenv("BASELINE_GIT_REF", "HEAD")
    for entry in settings.entries():
        source = settings.safe_path(entry["path"])
        destination = folder / entry["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.is_file():
            shutil.copy2(source, destination)
        else:
            snapshot = subprocess.run(["git", "-c", "safe.directory=" + repo.as_posix(), "-C", str(repo),
                                       "show", baseline_ref + ":" + entry["path"]], capture_output=True, check=True)
            destination.write_bytes(snapshot.stdout)
    prior_env = os.environ.get("NOTES_ROOT")
    prior = old.BASE, old.INDEX, old.RESUME
    os.environ["NOTES_ROOT"] = str(folder)
    old.BASE = folder
    for entry in settings.entries():
        if entry["role"] == "resume_index":
            old.INDEX = folder / entry["path"]
        if entry["role"] == "resume":
            old.RESUME = folder / entry["path"]
    yield folder
    old.BASE, old.INDEX, old.RESUME = prior
    if prior_env is None:
        os.environ.pop("NOTES_ROOT", None)
    else:
        os.environ["NOTES_ROOT"] = prior_env


@pytest.fixture(scope="session")
def baseline(tmp_path_factory):
    if not os.getenv("RUN_PRIVATE_BASELINE_TESTS") == "1":
        pytest.skip("Legacy 1250-question regressions require the ignored personal baseline; see docs/repository-privacy.md. Public bootstrap tests run independently.")
    folder = tmp_path_factory.mktemp("baseline")
    database = folder / "study.db"
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = "sqlite:///" + database.as_posix()
    try:
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
    engine = make_engine("sqlite:///" + database.as_posix())
    with writing(engine) as session:
        publish(session)
    engine.dispose()
    return database


@pytest.fixture
def engine(baseline, tmp_path):
    path = tmp_path / "study.db"
    shutil.copy2(baseline, path)
    db = make_engine("sqlite:///" + path.as_posix())
    yield db
    db.dispose()


@pytest.fixture
def client(engine):
    with TestClient(create_app(engine)) as client:
        yield client


@pytest.fixture(scope="session")
def public_baseline(tmp_path_factory):
    """Frozen fictional catalog; never reads the ignored personal baseline."""
    database = tmp_path_factory.mktemp("public-baseline") / "study.db"
    examples = ROOT.parent / "examples/notes"
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", "sqlite:///" + database.as_posix())
        patch.setenv("NOTES_ROOT", str(examples))
        patch.setenv("NOTES_SYNC_CONFIG", str(ROOT / "importer/notes.json"))
        patch.setenv("BANK_SNAPSHOT", str(ROOT.parent / "examples/bank.json"))
        patch.delenv("PROJECT_LINKS_FILE", raising=False)
        patch.setattr(old, "BASE", examples)
        patch.setattr(old, "INDEX", examples / "知识点索引.md")
        patch.setattr(old, "RESUME", examples / "示例简历.md")
        command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
        db = make_engine("sqlite:///" + database.as_posix())
        try:
            with writing(db) as session:
                publish(session)
                from sqlalchemy import select
                from backend.catalog.models import CatalogNode, Question, QuestionCatalogNode
                session.add(CatalogNode(id="public-all", parent_id=None, name="公开练习", module="example", position=99))
                session.flush()
                for position, identity in enumerate(session.scalars(select(Question.id))):
                    session.add(QuestionCatalogNode(question_id=identity, node_id="public-all", position=position))
        finally:
            db.dispose()
    return database


@pytest.fixture
def public_engine(public_baseline, tmp_path):
    database = tmp_path / "public-study.db"
    # SQLite backup includes committed WAL pages even while other handles exist.
    with closing(sqlite3.connect(public_baseline)) as source, closing(sqlite3.connect(database)) as target:
        source.backup(target)
    db = make_engine("sqlite:///" + database.as_posix())
    yield db
    db.dispose()
