"""All edits, SQLite backups and sync publications stay in disposable copies."""

import json
import os
import shutil
import sqlite3
import threading
from hashlib import sha256
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.catalog.models import BankVersion
from backend.config import ROOT
from backend.db import make_engine, writing
from backend.learning.models import AnswerView, AppSetting, LearningProgress
from backend.main import create_app
from backend.review.models import Checkin, ReviewSchedule, LearningEvent
from backend.sync.config import SyncError, SyncSettings
from backend.sync.identity import document_uid, enrich_question, legacy_id
from backend.sync.models import (
    CatalogEvent,
    QuestionAlias,
    RagChunk,
)
from backend.sync.parser import isolated_parser
from backend.sync.payload import rebuild, statistics
from backend.sync.repository import apply_catalog, now


def migrate(database, revision="head"):
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = "sqlite:///" + database.as_posix()
    try:
        command.upgrade(Config(str(ROOT / "alembic.ini")), revision)
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous


@pytest.fixture
def sync_app(tmp_path):
    notes = tmp_path / "notes"
    notes.mkdir()
    file = notes / "Java.md"
    file.write_text(
        "# Java\n\n### 1.1.1 什么是事务？\n\n事务保持一致性。\n\n### 1.1.2 什么是索引？\n\n索引用于检索。\n",
        encoding="utf-8",
    )
    config = tmp_path / "notes.json"
    config.write_text(
        json.dumps(
            dict(
                files=[
                    dict(
                        key="java",
                        path="Java.md",
                        aliases=[],
                        role="questions",
                        module="java",
                        required=True,
                    )
                ]
            )
        ),
        encoding="utf-8",
    )
    settings = SyncSettings(notes, config)
    database = tmp_path / "study.db"
    migrate(database)
    db = make_engine("sqlite:///" + database.as_posix())
    manifest = settings.read_manifest()
    manifest = [
        dict(f, id=document_uid(f["path"]), content_version=1) for f in manifest
    ]
    parser = isolated_parser(manifest)
    doc = parser.Document("Java.md")
    questions = []
    for pos in [2, 6]:
        title = doc.headings[pos][1]
        s = doc.extract(pos, [2, 6])
        s["verification"] = "current_source"
        questions.append(
            enrich_question(
                dict(
                    id=legacy_id(title),
                    q=title,
                    c="java",
                    f="unrated",
                    sources=[s],
                    topics=["J01"],
                    primary=0,
                    active=True,
                )
            )
        )
    payload = rebuild(
        dict(
            questions=questions,
            topics=[
                dict(
                    id="J01",
                    name="Java",
                    category="语言",
                    relation="简历直接涉及",
                    evidence="Java",
                    gap="",
                    prerequisites=[],
                    partial=False,
                    projects=[
                        dict(name="基础技能", text="Java", file="Java.md", line=1)
                    ],
                    ids=[q["id"] for q in questions],
                )
            ],
            modules=[["java", "Java", "#123456"]],
        )
    )
    with writing(db) as session:
        session.add(BankVersion(id="empty", created_at=now(), report={}))
        session.add(
            AppSetting(
                key="bank", value=dict(version="empty", modules=payload["modules"])
            )
        )
        session.flush()
        report = statistics(payload)
        report["version"] = "mini-base"
        apply_catalog(session, payload, manifest, "mini-base", report)
    app = create_app(db, settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield dict(
            client=client,
            app=app,
            service=app.state.sync,
            db=db,
            file=file,
            notes=notes,
            config=config,
            settings=settings,
            uid=questions[0]["id"],
            second=questions[1]["id"],
            base="mini-base",
            payload=payload,
        )
    db.dispose()


def scan(env):
    response = env["client"].post("/api/sync/scan")
    response.raise_for_status()
    run_id = response.json()["run_id"]
    env["service"].future.result(timeout=60)
    run = env["client"].get("/api/sync/runs/" + run_id).json()
    assert run["status"] != "failed", run
    return run


def anomalies(env, run, **params):
    params.setdefault("limit", 200)
    # The list endpoint is compact by default (the UI loads details lazily);
    # these assertions inspect candidate identities, so ask for full rows.
    params.setdefault("include_details", True)
    return env["client"].get(
        f"/api/sync/runs/{run['id']}/anomalies", params=params
    ).json()["items"]


def publish(env, run):
    response = env["client"].post(f"/api/sync/runs/{run['id']}/publish")
    assert response.status_code == 200, response.text
    result = response.json()
    if env.get("prune_verified_backups") and result.get("backup_path"):
        path = Path(result["backup_path"]).resolve()
        assert path.parent == Path(env["db"].url.database).resolve().parent / "backups"
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as backup:
            assert backup.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        backup.close()
        path.unlink()
    return result


def detail(env, uid=None):
    return env["client"].get("/api/catalog/questions/" + (uid or env["uid"])).json()


def decisions(env, run, items):
    response = env["client"].post(
        f"/api/sync/runs/{run['id']}/resolutions", json=dict(decisions=items)
    )
    assert response.status_code in (200, 202), response.text
    if response.json().get("queued"):
        # Decisions are acknowledged in a short transaction; the preview is
        # recomputed in the background, outside any SQLite write transaction.
        assert env["service"].wait_resolve(run["id"], timeout=120), "重算超时"
    result = env["client"].get("/api/sync/runs/" + run["id"]).json()
    assert result["status"] != "failed", result
    return result


def test_hash_no_change_and_scan_dedup(sync_app):
    env = sync_app
    gate = threading.Event()
    original = env["settings"].read_manifest

    def held(*args, **kwargs):
        assert gate.wait(10)
        return original(*args, **kwargs)

    object.__setattr__(env["settings"], "read_manifest", held)
    first = env["client"].post("/api/sync/scan").json()
    second = env["client"].post("/api/sync/scan").json()
    assert first["run_id"] == second["run_id"] and second["reused"]
    gate.set()
    env["service"].future.result(timeout=60)
    assert env["service"].get_run(first["run_id"])["status"] == "no_changes"
    object.__setattr__(env["settings"], "read_manifest", original)
    os.utime(env["file"], None)
    result = scan(env)
    assert result["status"] == "no_changes" and result["summary"]["changedFiles"] == 0
    assert env["client"].get("/api/catalog/version").json()["version"] == env["base"]


def test_answer_diff_publish_idempotent_backup_and_learning_rollback(sync_app):
    env = sync_app
    client = env["client"]
    uid = env["uid"]
    client.post(
        f"/api/learning/{uid}/progress", json=dict(action="weak")
    ).raise_for_status()
    client.post(
        f"/api/learning/{uid}/progress", json=dict(action="view")
    ).raise_for_status()
    client.post(f"/api/review/{uid}", json=dict(action="checkin")).raise_for_status()

    def learning_snapshot():
        with Session(env["db"]) as s:
            return {
                m.__tablename__: [
                    {c.name: getattr(row, c.name) for c in row.__table__.columns}
                    for row in s.scalars(select(m))
                ]
                for m in (LearningProgress, AnswerView, Checkin, ReviewSchedule, LearningEvent)
            }

    learning = learning_snapshot()
    env["file"].write_text(
        env["file"]
        .read_text(encoding="utf-8")
        .replace(
            "事务保持一致性。",
            "事务保持一致性。\n\n- 新列表\n\n```java\n// code\n```\n\n| 项 | 值 |\n|---|---|\n| A | 1 |",
        ),
        encoding="utf-8",
    )
    assert env["client"].get("/api/catalog/version").json()["status"] == "changed"
    run = scan(env)
    assert run["status"] == "ready", anomalies(env, run)
    assert run["summary"]["answersChanged"] == 1
    assert "新列表" not in json.dumps(detail(env), ensure_ascii=False)
    changes = client.get(f"/api/sync/runs/{run['id']}/changes").json()
    diff = next(c for c in changes["items"] if c["kind"] == "answer_changed")["diff"]
    assert "+- 新列表" in diff and "什么是索引" not in diff
    result = publish(env, run)
    assert Path(result["backup_path"]).is_file()
    with sqlite3.connect(result["backup_path"]) as s:
        assert s.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert "新列表" in json.dumps(detail(env), ensure_ascii=False)
    assert publish(env, run)["reused"]
    assert learning_snapshot() == learning
    response = client.post("/api/sync/versions/" + env["base"] + "/rollback")
    assert response.status_code == 200, response.text
    assert "新列表" not in json.dumps(detail(env), ensure_ascii=False)
    assert learning_snapshot() == learning
    with Session(env["db"]) as s:
        assert (
            s.scalar(
                select(func.count())
                .select_from(CatalogEvent)
                .where(CatalogEvent.kind == "CatalogPublished")
            )
            >= 3
        )


def test_line_move_and_rename_preserve_uid(sync_app):
    env = sync_app
    env["file"].write_text(
        "\n\n\n" + env["file"].read_text(encoding="utf-8"), encoding="utf-8"
    )
    run = scan(env)
    assert run["summary"]["sourcesMoved"] == 2
    assert run["summary"]["answersChanged"] == 0
    publish(env, run)
    assert detail(env)["sources"][0]["start_line"] == 6
    renamed = env["notes"] / "Java改名.md"
    env["file"].rename(renamed)
    config = json.loads(env["config"].read_text())
    config["files"][0]["path"] = renamed.name
    env["config"].write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
    run = scan(env)
    assert run["status"] == "ready", anomalies(env, run)
    assert run["summary"]["newQuestions"] == 0
    publish(env, run)
    assert detail(env)["id"] == env["uid"]
    assert detail(env)["sources"][0]["file"] == renamed.name


def test_title_change_requires_manual_same_preserves_learning_and_alias(sync_app):
    env = sync_app
    env["client"].post(f"/api/review/{env['uid']}", json=dict(action="checkin")).raise_for_status()
    with Session(env["db"]) as session:
        event_ids = list(session.scalars(select(LearningEvent.event_id)))
    env["client"].post(
        f"/api/learning/{env['uid']}/progress", json=dict(action="mastered")
    ).raise_for_status()
    env["file"].write_text(
        env["file"].read_text(encoding="utf-8").replace("什么是事务？", "事务是什么？"),
        encoding="utf-8",
    )
    run = scan(env)
    assert run["status"] == "blocked"
    assert env["client"].post(f"/api/sync/runs/{run['id']}/publish").status_code == 409
    match = next(a for a in anomalies(env, run) if a["kind"] == "title_matching")
    decisions(env, run, [dict(anomaly_key=match["key"], action="defer")])
    assert env["client"].post(f"/api/sync/runs/{run['id']}/publish").status_code == 409
    run = decisions(
        env,
        run,
        [dict(anomaly_key=match["key"], action="same", question_uid=env["uid"])],
    )
    assert run["status"] == "ready", anomalies(env, run)
    publish(env, run)
    result = detail(env)
    assert result["id"] == env["uid"] and "事务是什么" in result["title"]
    assert result["progress"]["status"] == "mastered"
    with Session(env["db"]) as s:
        assert list(s.scalars(select(LearningEvent.event_id))) == event_ids
        assert s.scalar(
            select(QuestionAlias.id).where(
                QuestionAlias.question_uid == env["uid"],
                QuestionAlias.text.like("%什么是事务%"),
            )
        )


def test_missing_snapshot_recovery_and_answer_deletion(sync_app):
    env = sync_app
    original = env["file"].read_text(encoding="utf-8")
    env["file"].write_text(
        original.replace("### 1.1.1 什么是事务？\n\n事务保持一致性。\n\n", ""),
        encoding="utf-8",
    )
    run = scan(env)
    missing = next(
        a
        for a in anomalies(env, run)
        if a["kind"] == "source_missing" and a["blocking"]
    )
    run = decisions(
        env, run, [dict(anomaly_key=missing["key"], action="keep_snapshot")]
    )
    publish(env, run)
    assert detail(env)["state"] == "source_missing"
    assert "事务保持一致性" in detail(env)["sources"][0]["markdown"]
    assert detail(env)["sources"][0]["last_located_version"] == env["base"]
    env["file"].write_text(original, encoding="utf-8")
    run = scan(env)
    publish(env, run)
    assert detail(env)["state"] == "active"
    env["file"].write_text(original.replace("事务保持一致性。", ""), encoding="utf-8")
    run = scan(env)
    assert run["summary"]["answersRemoved"] == 1
    assert run["summary"]["after"]["missingAnswers"] == 1
    removal = next(a for a in anomalies(env, run) if a["kind"] == "answer_removed")
    run = decisions(env, run, [dict(anomaly_key=removal["key"], action="accept")])
    publish(env, run)
    assert detail(env)["state"] == "answer_missing"
    assert "什么是索引" not in detail(env)["sources"][0]["markdown"]


def test_publish_failure_atomic_and_stale_preview(sync_app):
    env = sync_app
    env["file"].write_text(
        env["file"]
        .read_text(encoding="utf-8")
        .replace("保持一致性", "保证一致性并隔离"),
        encoding="utf-8",
    )
    run = scan(env)

    def fail(stage):
        raise RuntimeError("injected " + stage)

    env["service"].fault = fail
    response = env["client"].post(f"/api/sync/runs/{run['id']}/publish")
    assert response.status_code == 500
    assert env["client"].get("/api/catalog/version").json()["version"] == env["base"]
    assert "保证一致性并隔离" not in json.dumps(detail(env), ensure_ascii=False)
    with Session(env["db"]) as s:
        assert not s.get(BankVersion, run["target_version"])
    env["service"].fault = None
    run = scan(env)
    env["file"].write_text(
        env["file"].read_text(encoding="utf-8") + "\nchanged after preview\n",
        encoding="utf-8",
    )
    assert env["client"].post(f"/api/sync/runs/{run['id']}/publish").status_code == 409
    assert env["client"].get("/api/catalog/version").json()["version"] == env["base"]


def test_config_security_and_html_are_text(sync_app):
    env = sync_app
    for path in (
        "../secret.md",
        "C:/secret.md",
        "node_modules/a.md",
        "随机刷题/app/docs/a.md",
        ".git/a.md",
    ):
        with pytest.raises(SyncError):
            env["settings"].safe_path(path)
    env["file"].write_text(
        env["file"]
        .read_text(encoding="utf-8")
        .replace(
            "事务保持一致性。",
            "<script>window.hacked=1</script>\n<img src=x onerror=alert(1)>",
        ),
        encoding="utf-8",
    )
    run = scan(env)
    changes = env["client"].get(f"/api/sync/runs/{run['id']}/changes").json()
    assert any("<script>" in c["diff"] for c in changes["items"])
    assert (
        env["client"]
        .post("/api/sync/scan", headers={"Origin": "https://bad.example"})
        .status_code
        == 403
    )


def test_distinct_question_not_merged_and_multiple_positions_require_confirmation(
    sync_app,
):
    env = sync_app
    original = env["file"].read_text(encoding="utf-8")
    env["file"].write_text(
        original.replace("什么是事务？", "线程上下文切换如何影响 CPU 缓存？").replace(
            "事务保持一致性。", "独立的新问题答案。"
        ),
        encoding="utf-8",
    )
    run = scan(env)
    assert run["summary"]["newQuestions"] == 1
    assert not any(a["kind"] == "title_matching" for a in anomalies(env, run))
    missing = next(
        a
        for a in anomalies(env, run)
        if a["kind"] == "source_missing" and a["blocking"]
    )
    run = decisions(
        env, run, [dict(anomaly_key=missing["key"], action="keep_snapshot")]
    )
    publish(env, run)
    assert detail(env)["id"] == env["uid"] and detail(env)["state"] == "source_missing"
    env["file"].write_text(
        original + "\n### 1.2.1 什么是索引？\n\n第二个候选位置。\n", encoding="utf-8"
    )
    run = scan(env)
    ambiguous = next(
        a for a in anomalies(env, run) if a["kind"] == "multiple_locations"
    )
    assert len(ambiguous["details"]["candidates"]) == 2
    assert env["client"].post(f"/api/sync/runs/{run['id']}/publish").status_code == 409


def test_split_merge_and_multisource_selective_updates(sync_app):
    env = sync_app
    original = env["file"].read_text(encoding="utf-8")
    split = original.index("### 1.1.2")
    a, b = env["notes"] / "Part1.md", env["notes"] / "Part2.md"
    a.write_text(original[:split], encoding="utf-8")
    b.write_text("# Java\n\n" + original[split:], encoding="utf-8")
    env["file"].unlink()
    config = json.loads(env["config"].read_text())
    item = config["files"][0]
    config["files"] = [
        dict(item, path="Part1.md", aliases=["Java.md"]),
        dict(item, key="part2", path="Part2.md", aliases=["Java.md"]),
    ]
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    run = scan(env)
    split_anomaly = next(x for x in anomalies(env, run) if x["kind"] == "file_split")
    run = decisions(env, run, [dict(anomaly_key=split_anomaly["key"], action="accept")])
    publish(env, run)
    assert detail(env)["sources"][0]["file"] == "Part1.md"
    merged = env["notes"] / "Merged.md"
    merged.write_text(original, encoding="utf-8")
    a.unlink()
    b.unlink()
    config["files"] = [
        dict(item, key="merged", path="Merged.md", aliases=["Part1.md", "Part2.md"])
    ]
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    run = scan(env)
    merge_anomaly = next(x for x in anomalies(env, run) if x["kind"] == "file_merged")
    run = decisions(env, run, [dict(anomaly_key=merge_anomaly["key"], action="accept")])
    publish(env, run)
    other = env["notes"] / "Other.md"
    other.write_text(
        "# Java\n\n### 1.1.1 什么是事务？\n\n另一个来源的答案。\n", encoding="utf-8"
    )
    config["files"].append(dict(item, key="other", path="Other.md", aliases=[]))
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    run = scan(env)
    publish(env, run)
    before = detail(env)["sources"]
    assert len(before) == 2
    other.write_text(
        other.read_text(encoding="utf-8").replace(
            "另一个来源的答案", "只更新这个来源的答案"
        ),
        encoding="utf-8",
    )
    run = scan(env)
    assert run["summary"]["answersChanged"] == 1
    publish(env, run)
    after = detail(env)["sources"]
    assert before[0]["raw_markdown"] == after[0]["raw_markdown"]
    assert "只更新这个来源" in after[1]["markdown"]


def test_full_registered_notes_copy_and_complete_spring_answer(engine, tmp_path):
    config = tmp_path / "notes.json"
    shutil.copy2(SyncSettings.default().config_path, config)
    notes = tmp_path / "notes"
    notes.mkdir()
    settings = SyncSettings(notes, config)
    for f in settings.entries():
        destination = notes / f["path"]
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(SyncSettings.default().notes_root / f["path"], destination)
    app = create_app(engine, settings)
    with TestClient(app, raise_server_exceptions=False) as client:
        env = dict(
            client=client,
            service=app.state.sync,
            db=engine,
            prune_verified_backups=True,
        )
        baseline = scan(env)
        assert baseline["status"] == "no_changes"
        assert baseline["summary"]["scannedFiles"] == len(settings.entries()) == 28
        assert baseline["summary"]["after"]["missingAnswers"] == 93
        assert baseline["summary"]["after"]["unlocated"] == 2
        bootstrap = client.get("/api/catalog/bootstrap").json()
        spring = next(
            q
            for q in bootstrap["questions"]
            if "SpringBoot里面有哪些重要的注解" in q["title"]
        )
        previous = client.get("/api/catalog/questions/" + spring["id"]).json()
        source = previous["sources"][previous["primary_source"]]
        file = notes / source["file"]
        raw = file.read_text(encoding="utf-8")
        heading = source["raw_markdown"].splitlines()[0]
        file.write_text(
            raw.replace(heading, heading + "\n\n同步副本测试：新增说明。", 1),
            encoding="utf-8",
        )
        run = scan(env)
        (tmp_path / "full-run.json").write_text(
            json.dumps(
                dict(run=run, anomalies=anomalies(env, run)),
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        assert run["status"] == "ready", [
            (
                a["kind"],
                a["details"].get("old_question", {}).get("title"),
                a["details"].get("candidate", {}).get("title"),
            )
            for a in anomalies(env, run)
            if a["blocking"] and not a["resolved"]
        ]
        assert run["summary"]["resumeChanges"] == 0
        publish(env, run)
        current = client.get("/api/catalog/questions/" + spring["id"]).json()
        answer = current["sources"][current["primary_source"]]["markdown"]
        for term in (
            "同步副本测试",
            "@ConfigurationProperties",
            "@EnableConfigurationProperties",
            "@ConfigurationPropertiesScan",
            "`@Bean`",
        ):
            assert term in answer
        assert "springboot怎么开启事务" not in answer
        for uid in ("q-8ac3350db2c43816ea8f", "q-c46f09437988c6cde609"):
            question = client.get("/api/catalog/questions/" + uid).json()
            assert question["state"] == "source_missing"
            assert all(
                s["verification"] == "snapshot_only" for s in question["sources"]
            )
        # The index remains the authority for dedicated/partial coverage. Change
        # actual authored evidence and association rows in the disposable notes.
        title = "9.9.9 Quartz 的 Job 和 Trigger 有什么关系？"
        content = (
            file.read_text(encoding="utf-8").rstrip()
            + "\n\n### "
            + title
            + "\n\nJob 定义任务，Trigger 定义触发规则。\n"
        )
        file.write_text(content, encoding="utf-8")
        position = next(
            i + 1
            for i, line in enumerate(content.splitlines())
            if line == "### " + title
        )
        index_file = notes / "项目学习/简历相关八股原题索引.md"
        text = index_file.read_text(encoding="utf-8")
        text = text.replace(
            "## 三、每个知识点对应的题目数量",
            f"| {title} | {source['file']} | {position}／补充的 Quartz 专属原题 |\n\n## 三、每个知识点对应的题目数量",
        )
        text = text.replace(
            "共 111 个覆盖项、907 道不同原文条目、992 处核验出处",
            "共 111 个覆盖项、908 道不同原文条目、993 处核验出处",
        )
        text = text.replace(
            "- **U03 Quartz 定时调度：0 题**（专属原题 0）。",
            f"- **U03 Quartz 定时调度：1 题**。定位：`{source['file']}:{position}`。",
        )
        lines = text.splitlines()
        lines = [
            line.replace("（部分覆盖，细项缺口见下一节）", "")
            if line.startswith("- **C09 ") and "：14 题**" in line
            else line
            for line in lines
        ]
        index_file.write_text("\n".join(lines), encoding="utf-8")
        run = scan(env)
        assert run["status"] == "ready", anomalies(env, run)
        assert (
            run["summary"]["before"]["zeroTopics"] == 18
            and run["summary"]["after"]["zeroTopics"] == 17
        )
        assert (
            run["summary"]["before"]["partialTopics"] == 4
            and run["summary"]["after"]["partialTopics"] == 3
        )
        publish(env, run)
        topic = next(
            t
            for t in client.get("/api/catalog/bootstrap").json()["topics"]
            if t["id"] == "U03"
        )
        assert len(topic["ids"]) == 1 and topic["status"] == "已收录"
        # Recovery must work for the two actual legacy snapshots, without binding
        # either of them to the nearby conversion/final answer paragraphs.
        legacy_ids = ("q-8ac3350db2c43816ea8f", "q-c46f09437988c6cde609")
        old_snapshots = {}
        for uid in legacy_ids:
            old_question = client.get("/api/catalog/questions/" + uid).json()
            old_source = old_question["sources"][0]
            old_snapshots[uid] = old_source["markdown"]
            original_file = notes / old_source["file"]
            original_file.write_text(
                original_file.read_text(encoding="utf-8").rstrip()
                + "\n\n"
                + old_source["raw_markdown"]
                + "\n",
                encoding="utf-8",
            )
        run = scan(env)
        assert run["status"] == "ready", anomalies(env, run)
        assert (
            run["summary"]["before"]["unlocated"] == 2
            and run["summary"]["after"]["unlocated"] == 0
        )
        publish(env, run)
        for uid in legacy_ids:
            restored = client.get("/api/catalog/questions/" + uid).json()
            assert restored["id"] == uid and restored["state"] == "active"
            assert restored["sources"][0]["markdown"] == old_snapshots[uid]


def test_link_answer_and_code_fence_question_boundary(sync_app):
    env = sync_app
    path = env["notes"] / "Algo.md"
    path.write_text(
        "# 算法\n\n- [18. 四数之和](https://leetcode.cn/problems/4sum/)⭐⭐\n\n独立文字答案。\n\n```java\n### 代码内的标题不是下一题？\n```\n\n| 项 | 值 |\n|---|---|\n| A | 1 |\n\n- [19. 删除链表节点](https://leetcode.cn/problems/remove-nth-node-from-end-of-list/)⭐\n\n下一题答案，不能串入前题。\n",
        encoding="utf-8",
    )
    config = json.loads(env["config"].read_text())
    config["files"].append(
        dict(key="algo", path=path.name, module="algo", role="questions", aliases=[])
    )
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    run = scan(env)
    assert run["summary"]["newQuestions"] == 2
    publish(env, run)
    q = env["client"].get("/api/catalog/questions/" + legacy_id("18. 四数之和")).json()
    assert "独立文字答案" in q["sources"][0]["markdown"]
    assert "| A | 1 |" in q["sources"][0]["markdown"]
    assert "代码内的标题" in q["sources"][0]["markdown"]
    assert "下一题答案" not in q["sources"][0]["markdown"]


@pytest.mark.parametrize("basis", ["study", "stars"])
def test_multisource_frequency_can_decrease_without_old_aggregate_masking(
    sync_app, basis
):
    env = sync_app
    config = json.loads(env["config"].read_text())
    if basis == "study":
        uid = env["uid"]
        other_text = "# Java\n\n### 1.1.1 什么是事务？\n\n另一个来源。\n"
        basis_file = env["notes"] / "Study.md"
        basis_file.write_text("## P0\n\n| 原题 | 1.1.1 |\n", encoding="utf-8")
        config["files"][0]["frequency_file"] = basis_file.name
        config["files"].append(
            dict(key="study", path=basis_file.name, role="frequency", module="java")
        )
        module = "java"
    else:
        uid = legacy_id("18. 四数之和")
        other_text = "# 算法\n\n### [18. 四数之和](https://leetcode.cn/problems/4sum/)\n\n另一个来源。\n"
        basis_file = env["notes"] / "Algo.md"
        basis_file.write_text(
            "# 算法\n\n- [18. 四数之和](https://leetcode.cn/problems/4sum/)⭐⭐⭐\n\n算法答案。\n",
            encoding="utf-8",
        )
        config["files"].append(
            dict(key="algo", path=basis_file.name, role="questions", module="algo")
        )
        module = "algo"
    other = env["notes"] / "Other.md"
    other.write_text(other_text, encoding="utf-8")
    config["files"].append(
        dict(key="other", path=other.name, role="questions", module=module)
    )
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    run = scan(env)
    publish(env, run)
    high = detail(env, uid)
    assert high["frequency"] == "high" and len(high["sources"]) == 2
    other_source = next(s for s in high["sources"] if s["file"] == other.name)
    assert scan(env)["status"] == "no_changes"

    for replacement, expected in [
        ("P2" if basis == "study" else "⭐", "low"),
        ("", "unrated"),
    ]:
        if basis == "study":
            basis_file.write_text(
                f"## {replacement or '未分级'}\n\n| 原题 | 1.1.1 |\n", encoding="utf-8"
            )
        else:
            basis_file.write_text(
                "# 算法\n\n- [18. 四数之和](https://leetcode.cn/problems/4sum/)"
                + replacement
                + "\n\n算法答案。\n",
                encoding="utf-8",
            )
        run = scan(env)
        changes = (
            env["client"].get(f"/api/sync/runs/{run['id']}/changes").json()["items"]
        )
        assert any(
            c["kind"] == "frequency_changed" and c["question_uid"] == uid
            for c in changes
        )
        publish(env, run)
        actual = detail(env, uid)
        assert actual["frequency"] == expected and actual["id"] == uid
        unchanged = next(s for s in actual["sources"] if s["file"] == other.name)
        assert unchanged["raw_markdown"] == other_source["raw_markdown"]
        assert unchanged["content_hash"] == other_source["content_hash"]
        assert scan(env)["status"] == "no_changes"


def test_rag_outbox_failure_keeps_published_catalog_and_hash_deltas(sync_app):
    env = sync_app
    env["file"].write_text(
        env["file"]
        .read_text(encoding="utf-8")
        .replace("事务保持一致性。", "事务答案已更新。"),
        encoding="utf-8",
    )
    run = scan(env)
    published = publish(env, run)
    current_version = published["target_version"]
    question = detail(env)
    source = question["sources"][0]
    with writing(env["db"]) as session:
        event = session.scalar(
            select(CatalogEvent).where(CatalogEvent.catalog_version == current_version)
        )
        chunks = event.payload["chunks"]
        assert {c["action"] for c in chunks} == {"replace", "unchanged", "deactivate"}
        updated = next(
            c
            for c in chunks
            if c["question_uid"] == env["uid"] and c["action"] == "replace"
        )
        assert updated["source_document_id"] == source["source_document_id"]
        assert updated["source_content_hash"] == source["content_hash"]
        assert (
            updated["chunk_content_hash"]
            == sha256(source["markdown"].encode()).hexdigest()
        )
        assert all(
            c["action"] == "add"
            for e in session.scalars(
                select(CatalogEvent).where(CatalogEvent.catalog_version == env["base"])
            )
            for c in e.payload["chunks"]
        )
        # Simulate a future index consumer failing after the catalog transaction.
        event.status = "failed"
        for chunk in session.scalars(
            select(RagChunk).where(RagChunk.catalog_version == current_version)
        ):
            chunk.rag_index_status = "failed"
    metadata = env["client"].get("/api/catalog/version").json()
    assert (
        metadata["version"] == current_version
        and metadata["rag_index_status"] == "pending"
    )
    assert "事务答案已更新" in detail(env)["sources"][0]["markdown"]
    assert detail(env)["id"] == env["uid"]


def test_0001_upgrade_preserves_existing_identity_and_progress(tmp_path):
    database = tmp_path / "old.db"
    migrate(database, "0001")
    old_body = "#### 简要回答\n\n旧答案。\n\n#### 详细解析\n\n更多原文。"
    with sqlite3.connect(database) as c:
        c.execute(
            "INSERT INTO bank_versions(id,created_at,report) VALUES ('old','2026-11-20','{}')"
        )
        c.execute(
            "INSERT INTO questions(id,title,module,frequency,position,active,primary_source,version_id) VALUES ('q-kept','1.2.3 原题？','java','high',0,1,0,'old')"
        )
        c.execute(
            "INSERT INTO learning_progress(question_id,viewed,status) VALUES ('q-kept',1,'mastered')"
        )
        before = c.execute("select * from learning_progress").fetchall()
        c.execute(
            "INSERT INTO source_documents(id,path,content_hash,version_id) VALUES ('document','Java.md','hash','old')"
        )
        c.execute(
            "INSERT INTO question_sources(question_id,document_id,start_line,end_line,section_path,markdown,raw_markdown,missing,kind,content_hash,verification,position,version_id) VALUES ('q-kept','document',1,5,'Java',?,?,'','heading','hash','snapshot_only',0,'old')",
            (old_body, "原题\n" + old_body),
        )
    migrate(database)
    with sqlite3.connect(database) as c:
        assert c.execute(
            "select id,question_uid,legacy_question_id from questions"
        ).fetchone() == ("q-kept", "q-kept", "q-kept")
        assert c.execute("select * from learning_progress").fetchall() == before
        assert c.execute(
            "select question_uid,legacy_question_id from question_aliases"
        ).fetchone() == ("q-kept", "q-kept")
        assert c.execute(
            "select brief,chunk_content_hash,answer_missing,unlocated from question_sources"
        ).fetchone() == ("旧答案。", sha256(old_body.encode()).hexdigest(), 0, 1)
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_new_question_and_document_identity_survive_title_rename_and_rollback(sync_app):
    env = sync_app
    path = env["notes"] / "Extra.md"
    path.write_text(
        "# Java\n\n### 1.2.1 什么是缓存？\n\n缓存保存可复用结果。\n", encoding="utf-8"
    )
    config = json.loads(env["config"].read_text())
    config["files"].append(
        dict(key="extra", path=path.name, module="java", role="questions", aliases=[])
    )
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    run = scan(env)
    publish(env, run)
    uid = legacy_id("1.2.1 什么是缓存？")
    original_document = detail(env, uid)["sources"][0]["source_document_id"]
    env["client"].post(f"/api/review/{uid}", json=dict(action="checkin")).raise_for_status()
    with Session(env["db"]) as session:
        events_before = [(r.event_id, r.question_id, r.bank_version_id) for r in session.scalars(select(LearningEvent))]
    env["client"].post(
        f"/api/learning/{uid}/progress", json=dict(action="mastered")
    ).raise_for_status()
    path.write_text(
        path.read_text(encoding="utf-8").replace("什么是缓存？", "缓存是什么？"),
        encoding="utf-8",
    )
    run = scan(env)
    matching = next(a for a in anomalies(env, run) if a["kind"] == "title_matching")
    run = decisions(
        env, run, [dict(anomaly_key=matching["key"], action="same", question_uid=uid)]
    )
    publish(env, run)
    renamed = env["notes"] / "ExtraRenamed.md"
    path.rename(renamed)
    config["files"][-1]["path"] = renamed.name
    env["config"].write_text(json.dumps(config), encoding="utf-8")
    run = scan(env)
    publish(env, run)
    assert detail(env, uid)["sources"][0]["source_document_id"] == original_document
    response = env["client"].post("/api/sync/versions/" + env["base"] + "/rollback")
    response.raise_for_status()
    assert env["client"].get("/api/catalog/questions/" + uid).status_code == 422
    with Session(env["db"]) as session:
        assert [(r.event_id, r.question_id, r.bank_version_id) for r in session.scalars(select(LearningEvent))] == events_before
    assert any(r["id"] == uid and r["orphan"] for r in env["client"].get("/api/review").json()["planned"])
    assert env["client"].get("/api/catalog/version").json()["status"] == "changed"
    run = scan(env)
    assert run["status"] == "ready", anomalies(env, run)
    assert run["summary"]["newQuestions"] == 0 and run["summary"]["ambiguities"] == 0
    publish(env, run)
    restored = detail(env, uid)
    assert (
        restored["question_uid"] == uid and restored["progress"]["status"] == "mastered"
    )
    assert restored["title"] == "1.2.1 缓存是什么？"
    assert restored["sources"][0]["source_document_id"] == original_document
    with Session(env["db"]) as session:
        assert [(r.event_id, r.question_id, r.bank_version_id) for r in session.scalars(select(LearningEvent))] == events_before


def test_symlink_or_windows_junction_cannot_escape_notes_root(sync_app):
    env = sync_app
    outside = env["notes"].parent / "outside"
    outside.mkdir()
    (outside / "secret.md").write_text("not an allowed source", encoding="utf-8")
    link = env["notes"] / "linked"
    if os.name == "nt":
        import subprocess

        def quote(value):
            return "'" + str(value).replace("'", "''") + "'"

        script = (
            "New-Item -ItemType Junction -Path "
            + quote(link)
            + " -Target "
            + quote(outside)
            + " | Out-Null"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    else:
        link.symlink_to(outside, target_is_directory=True)
    try:
        with pytest.raises(SyncError):
            env["settings"].safe_path("linked/secret.md")
    finally:
        if os.name == "nt":
            link.rmdir()
        else:
            link.unlink()
