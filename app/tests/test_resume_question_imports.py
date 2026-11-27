"""Private Q&A extraction: real migrated DB, controlled model, no network."""

import json
import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_resume import (
    FakeResumeProvider,
    env,  # noqa: F401 - pytest fixture
    get,
    upload,
)
from test_sync import sync_app  # noqa: F401 - dependency of env fixture

from backend.ai.provider import ProviderError
from backend.catalog.models import Question, QuestionSource
from backend.db import writing
from backend.resume.models import ResumeQuestion, ResumeQuestionImport

CONTENT = "# 我的简历题\n## Java\n### 什么是事务？\n事务保持一致性。\n\n```java\ncommit();\n```\n## 项目\n### 怎样排查慢查询？\n查看执行计划。\n"


class QuestionProvider(FakeResumeProvider):
    def __init__(self):
        super().__init__()
        self.items_override = None
        self.import_gate = None
        self.import_error = False

    def generate_json(self, messages):
        data = json.loads(messages[1]["content"])
        if "untrusted_markdown" not in data:
            return super().generate_json(messages)
        if self.import_gate:
            self.import_gate.wait(10)
        if self.import_error:
            raise ProviderError("secret key and private raw model output")
        return json.dumps(
            {
                "prompt_version": "resume-question-import-v1",
                "items": self.items_override
                if self.items_override is not None
                else [
                    {
                        "title": "什么是事务？",
                        "answer": "事务保持一致性。\n\n```java\ncommit();\n```",
                        "source_start_line": 3,
                        "source_end_line": 8,
                        "directory_path": ["Java"],
                    },
                    {
                        "title": "怎样排查慢查询？",
                        "answer": "查看执行计划。",
                        "source_start_line": 10,
                        "source_end_line": 11,
                        "directory_path": ["项目"],
                    },
                ],
            },
            ensure_ascii=False,
        )


@pytest.fixture
def imports(env):  # noqa: F811 - pytest fixture
    env["provider"] = env["resumes"].provider = QuestionProvider()
    return env


def start(context, resume_id=None, wait=True, **changes):
    body = {
        "filename": "简历面试题.md",
        "content": CONTENT,
        "resume_id": resume_id,
        **changes,
    }
    result = context["client"].post("/api/resume-question-imports", json=body)
    assert result.status_code == 201, result.text
    identity = result.json()["id"]
    if wait and "import:" + identity in context["resumes"].futures:
        context["resumes"].futures["import:" + identity].result(15)
    return context["client"].get("/api/resume-question-imports/" + identity).json()


def selections(run):
    return {
        "items": [
            {"id": item["id"], "title": item["title"], "answer": item["answer"]}
            for item in run["items"]
        ]
    }


def confirm(context, run, data=None):
    return context["client"].post(
        f"/api/resume-question-imports/{run['id']}/confirm",
        json=data or selections(run),
    )


def counts(context):
    with Session(context["db"]) as session:
        return [
            session.scalar(select(func.count()).select_from(model))
            for model in (Question, QuestionSource, ResumeQuestion)
        ]


def test_private_preview_append_idempotency_and_reanalysis(imports):
    doc = upload(imports)
    before = counts(imports)
    run = start(imports, doc["id"])
    assert run["status"] == "ready" and len(run["items"]) == 2
    assert counts(imports) == before
    assert run["items"][0]["answer"] == "事务保持一致性。\n\n```java\ncommit();\n```"
    result = confirm(imports, run)
    assert result.status_code == 200, result.text
    updated = result.json()
    assert updated["source_kind"] == "resume"
    assert len(updated["questions"]) == before[2] + 2
    copies = [q for q in updated["questions"] if q["origin"] == "uploaded"]
    assert len(copies) == 2 and all(q["source_question_id"] is None for q in copies)
    assert copies[0]["source_metadata_snapshot"]["file"] == "简历面试题.md"
    assert copies[0]["source_answer_snapshot"] in CONTENT
    assert counts(imports)[:2] == before[:2]
    assert confirm(imports, run).status_code == 200
    assert len(get(imports, doc["id"])["questions"]) == len(updated["questions"])
    duplicate = start(imports, doc["id"])
    assert duplicate["id"] == run["id"] and duplicate["status"] == "imported"
    assert (
        imports["client"].post(f"/api/resumes/{doc['id']}/analyze").status_code == 202
    )
    imports["resumes"].futures[doc["id"]].result(15)
    assert {
        q["id"]
        for q in get(imports, doc["id"])["questions"]
        if q["origin"] == "uploaded"
    } == {q["id"] for q in copies}


def test_standalone_notebook_restore_and_cascade_delete(imports):
    run = start(imports)
    response = confirm(imports, run)
    assert response.status_code == 200, response.text
    doc = response.json()
    assert doc["source_kind"] == "questions" and doc["content"] == CONTENT
    assert doc["status"] == "completed" and len(doc["questions"]) == 2
    assert (
        imports["client"].post(f"/api/resumes/{doc['id']}/analyze").status_code == 422
    )
    q = doc["questions"][0]
    assert (
        imports["client"]
        .patch(
            f"/api/resume-questions/{q['id']}",
            json={"resume_id": doc["id"], "answer": "我的补充"},
        )
        .status_code
        == 200
    )
    restored = (
        imports["client"]
        .post(
            f"/api/resume-questions/{q['id']}/restore-source",
            json={"resume_id": doc["id"]},
        )
        .json()
    )
    assert (
        next(row for row in restored["questions"] if row["id"] == q["id"])["answer"]
        == q["source_answer_snapshot"]
    )
    assert imports["client"].delete("/api/resumes/" + doc["id"]).status_code == 200
    assert (
        imports["client"].get("/api/resume-question-imports/" + run["id"]).status_code
        == 404
    )


def test_unknown_answer_is_cleared_for_review(imports):
    imports["provider"].items_override = [
        {
            "title": "什么是事务？",
            "answer": "AI invented answer",
            "source_start_line": 3,
            "source_end_line": 8,
        }
    ]
    run = start(imports)
    assert run["status"] == "ready"
    assert run["items"][0]["answer"] == "" and run["items"][0]["warnings"]
    item = selections(run)
    item["items"][0]["answer"] = "人工补充"
    doc = confirm(imports, run, item).json()
    q = doc["questions"][0]
    assert q["answer"] == "人工补充" and q["user_modified"]
    assert q["source_answer_snapshot"] == ""


@pytest.mark.parametrize(
    "items",
    [
        [],
        [
            {
                "title": "编造题目",
                "answer": "",
                "source_start_line": 1,
                "source_end_line": 3,
            }
        ],
        [{"title": "什么是事务？", "source_start_line": 3, "source_end_line": 999}],
        [
            {
                "title": "什么是事务？",
                "source_start_line": 3,
                "source_end_line": 8,
                "extra": "not allowed",
            }
        ],
    ],
)
def test_invalid_extraction_never_publishes(imports, items):
    imports["provider"].items_override = items
    run = start(imports)
    assert run["status"] == "failed" and run["error"]
    assert imports["client"].get("/api/resumes").json() == []
    assert (
        confirm(imports, run, {"items": [{"id": "x", "title": "题目"}]}).status_code
        == 409
    )


def test_select_edit_and_cross_notebook_destination_rollback(imports):
    first, other = upload(imports), upload(imports, filename="其他.md")
    run = start(imports, first["id"])
    data = selections(run)
    data["items"][1]["directory_id"] = other["directories"][0]["id"]
    before = counts(imports)
    assert confirm(imports, run, data).status_code == 404
    assert counts(imports) == before
    data["items"] = data["items"][:1]
    data["items"][0].update(
        title="我修改的题干", directory_id=first["directories"][0]["id"]
    )
    result = confirm(imports, run, data)
    assert result.status_code == 200
    copied = next(q for q in result.json()["questions"] if q["origin"] == "uploaded")
    assert (
        copied["title"] == "我修改的题干"
        and copied["source_title_snapshot"] == "什么是事务？"
    )
    assert copied["directory_id"] == first["directories"][0]["id"]
    assert len(get(imports, other["id"])["questions"]) == len(other["questions"])


@pytest.mark.parametrize("kind", ["empty", "duplicate", "unknown"])
def test_invalid_selection_is_atomic(imports, kind):
    run = start(imports)
    data = selections(run)
    if kind == "empty":
        data["items"] = []
    if kind == "duplicate":
        data["items"].append(data["items"][0])
    if kind == "unknown":
        data["items"][0]["id"] = "invented"
    assert confirm(imports, run, data).status_code == 422
    assert imports["client"].get("/api/resumes").json() == []


def test_config_failure_retry_and_error_redaction(imports):
    imports["provider"].configured = False
    run = start(imports)
    assert run["status"] == "needs_ai_config"
    imports["provider"].configured = True
    imports["provider"].import_error = True
    assert (
        imports["client"]
        .post(f"/api/resume-question-imports/{run['id']}/retry")
        .status_code
        == 202
    )
    imports["resumes"].futures["import:" + run["id"]].result(15)
    run = imports["client"].get("/api/resume-question-imports/" + run["id"]).json()
    assert run["status"] == "failed" and "secret" not in run["error"]
    imports["provider"].import_error = False
    assert (
        imports["client"]
        .post(f"/api/resume-question-imports/{run['id']}/retry")
        .status_code
        == 202
    )
    imports["resumes"].futures["import:" + run["id"]].result(15)
    assert (
        imports["client"]
        .get("/api/resume-question-imports/" + run["id"])
        .json()["status"]
        == "ready"
    )


def test_discard_while_parsing_and_recovery(imports):
    gate = imports["provider"].import_gate = threading.Event()
    run = start(imports, wait=False)
    assert (
        imports["client"]
        .delete("/api/resume-question-imports/" + run["id"])
        .status_code
        == 200
    )
    gate.set()
    imports["resumes"].futures["import:" + run["id"]].result(15)
    assert (
        imports["client"].get("/api/resume-question-imports/" + run["id"]).status_code
        == 404
    )
    run = start(imports)
    with writing(imports["db"]) as session:
        session.get(ResumeQuestionImport, run["id"]).status = "parsing"
    imports["resumes"].recover()
    assert (
        imports["client"]
        .get("/api/resume-question-imports/" + run["id"])
        .json()["status"]
        == "failed"
    )
