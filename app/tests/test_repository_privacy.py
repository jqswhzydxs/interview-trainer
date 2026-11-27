"""Exercise publishing checks against disposable Git repositories."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def repository(tmp_path):
    root = tmp_path / "repo"
    root.mkdir()
    guard = root / ".githooks/check_public.py"
    guard.parent.mkdir()
    shutil.copy2(Path(__file__).resolve().parents[2] / ".githooks/check_public.py", guard)
    run_git(root, "init", "-b", "main")
    run_git(root, "config", "user.name", "Privacy Test")
    run_git(root, "config", "user.email", "test@example.com")
    return root


def run_git(root, *args):
    return subprocess.run(["git", "-c", "safe.directory=" + root.as_posix(), "-C", str(root), *args], capture_output=True, check=True).stdout.decode().strip()


def check(root, mode="staged", stdin=""):
    return subprocess.run([sys.executable, str(root / ".githooks/check_public.py"), mode], input=stdin, capture_output=True, text=True)


def test_source_for_resume_feature_is_publishable(repository):
    source = repository / "app/backend/resume/service.py"
    source.parent.mkdir(parents=True)
    source.write_text("def parse_resume(text): return text\n", encoding="utf-8")
    run_git(repository, "add", ".")
    assert check(repository).returncode == 0


@pytest.mark.parametrize("relative", ["app/.env", "app/data/study.db", "private/questions.md", "面试随机刷题.html"])
def test_staged_private_artifacts_are_rejected(repository, relative):
    path = repository / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("private test input", encoding="utf-8")
    run_git(repository, "add", ".")
    result = check(repository)
    assert result.returncode == 1
    assert "BLOCKED" in result.stderr


def test_personal_marker_in_source_is_rejected_without_echoing_value(repository):
    (repository / ".gitignore").write_text(".privacy-markers.json\n", encoding="utf-8")
    marker = "fictional-private-marker"
    (repository / ".privacy-markers.json").write_text(json.dumps({"markers": [marker]}), encoding="utf-8")
    (repository / "README.md").write_text(marker, encoding="utf-8")
    run_git(repository, "add", ".")
    result = check(repository)
    assert result.returncode == 1
    assert marker not in result.stdout + result.stderr


def test_push_rejects_private_file_even_after_later_commit_deletes_it(repository):
    secret = repository / ".env"
    secret.write_text("LLM_API_KEY=fake-test-value\n", encoding="utf-8")
    run_git(repository, "add", ".")
    run_git(repository, "commit", "-m", "unsafe test ancestor")
    run_git(repository, "rm", ".env")
    run_git(repository, "commit", "-m", "remove from latest tree")
    tip = run_git(repository, "rev-parse", "HEAD")
    assert check(repository, "head").returncode == 0
    result = check(repository, "push", f"refs/heads/main {tip} refs/heads/main {'0' * 40}\n")
    assert result.returncode == 1
    assert ".env" in result.stderr
