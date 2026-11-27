"""A fresh checkout must work with fictional examples and no personal files."""

import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from backend.config import ROOT
from backend.db import make_engine, writing
from backend.main import create_app
from backend.sync.config import SyncSettings
from importer.build import publish
from importer.legacy import parser


@pytest.fixture(scope="session", autouse=True)
def frozen_registered_notes():
    # These tests intentionally do not read the legacy personal baseline.
    yield


def test_default_notes_are_portable_examples(monkeypatch):
    monkeypatch.delenv("NOTES_ROOT", raising=False)
    monkeypatch.setenv("NOTES_SYNC_CONFIG", str(ROOT / "importer/notes.json"))
    settings = SyncSettings.default()
    assert settings.notes_root == (ROOT.parent / "examples/notes").resolve()
    assert all(item["exists"] for item in settings.read_manifest())


def test_public_snapshot_does_not_require_generated_html(monkeypatch, tmp_path):
    monkeypatch.delenv("BANK_SNAPSHOT", raising=False)
    monkeypatch.setattr(parser, "OUT", tmp_path / "not-generated.html")
    snapshot = parser.load_existing_bank()
    assert len(snapshot["questions"]) == 3
    assert all(q["id"] == parser.qid(q["q"]) for q in snapshot["questions"])


def test_project_evidence_has_no_hardcoded_personal_projects(monkeypatch):
    monkeypatch.delenv("PROJECT_LINKS_FILE", raising=False)
    topics = {"K01": {"id": "K01", "evidence": "示例基础技能", "indexLine": 7, "prerequisites": []}}
    parser.project_links(topics)
    assert topics["K01"]["projects"] == [{"name": "基础技能", "text": "示例基础技能", "file": parser.INDEX.relative_to(parser.BASE).as_posix(), "line": 7}]


def test_local_evidence_mapping_retains_original_references(monkeypatch, tmp_path):
    path = tmp_path / "mapping.json"
    evidence = {"K01": {"projects": [{"name": "虚构示例", "file": "示例简历.md", "line": 3, "text": "示例基础技能"}], "prerequisites": ["K02"]}}
    path.write_text(json.dumps(evidence), encoding="utf-8")
    monkeypatch.setenv("PROJECT_LINKS_FILE", str(path))
    topics = {"K01": {"id": "K01", "evidence": "示例基础技能", "indexLine": 7}}
    parser.project_links(topics)
    assert topics["K01"]["projects"] == evidence["K01"]["projects"]
    assert topics["K01"]["prerequisites"] == ["K02"]


def test_legacy_manifest_uses_release_hashes_without_personal_audit_file(monkeypatch, tmp_path):
    from backend.sync import repository
    monkeypatch.setattr(repository, "ROOT", tmp_path)
    result = repository.legacy_manifest(
        [{"key": "example", "path": "example.md", "sha256": "known-hash", "text": "example"}],
        {"example.md": "known-hash"},
    )
    assert len(result) == 1
    assert result[0]["path"] == "example.md"
    assert result[0]["text"] == "example"


def test_empty_database_bootstraps_and_review_records_persist(monkeypatch, tmp_path):
    examples = ROOT.parent / "examples/notes"
    monkeypatch.setenv("NOTES_ROOT", str(examples))
    monkeypatch.setenv("NOTES_SYNC_CONFIG", str(ROOT / "importer/notes.json"))
    monkeypatch.setenv("BANK_SNAPSHOT", str(ROOT.parent / "examples/bank.json"))
    monkeypatch.delenv("PROJECT_LINKS_FILE", raising=False)
    monkeypatch.setattr(parser, "BASE", examples)
    monkeypatch.setattr(parser, "INDEX", examples / "知识点索引.md")
    monkeypatch.setattr(parser, "RESUME", examples / "示例简历.md")
    dbfile = tmp_path / "study.db"
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + dbfile.as_posix())
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    engine = make_engine("sqlite:///" + dbfile.as_posix())
    with writing(engine) as session:
        assert publish(session)["allQuestions"] == 3
    with TestClient(create_app(engine, SyncSettings.default())) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        questions = client.get("/api/catalog/bootstrap").json()["questions"]
        assert len(questions) == 3
        identity = questions[0]["id"]
        response = client.post(f"/api/review/{identity}", json={"action": "checkin"})
        assert response.status_code == 200
        assert response.json()["review"]["count"] == 1
        assert client.post(f"/api/review/{identity}", json={"action": "checkin"}).json()["changed"] is False
        run_id = client.post("/api/sync/scan").json()["run_id"]
        client.app.state.sync.future.result(timeout=30)
        run = client.get(f"/api/sync/runs/{run_id}").json()
        assert run["status"] in {"ready", "no_changes"}, run.get("error")
    engine.dispose()
