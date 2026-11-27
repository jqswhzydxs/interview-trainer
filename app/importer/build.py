"""Snapshot-preserving import. Relocation must match question text, never neighboring lines."""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete, select

from backend.catalog.models import (
    BankVersion,
    CatalogNode,
    ProjectRelation,
    Question,
    QuestionCatalogNode,
    QuestionResumeTopic,
    QuestionSource,
    ResumeTopic,
    SourceDocument,
)
from backend.importer.models import ImportAnomaly, ImportRun
from backend.learning.models import AppSetting
from importer.legacy import parser as old


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def normalized_heading(value):
    value = old.canonical(value).strip(" #：:")
    value = re.sub(r"^\d+\s+", "", value)
    value = re.sub(r"(?:面试题|面试篇)$", "", value).strip()
    aliases = {
        "springboot": "Spring Boot",
        "spring boot": "Spring Boot",
        "java": "Java",
        "mysql": "MySQL",
        "redis": "Redis",
        "jvm": "JVM",
        "spring": "Spring",
        "java基础": "Java 基础",
        "java 基础知识": "Java 基础",
        "java基础知识": "Java 基础",
        "java集合": "Java 集合",
        "java并发编程": "Java 并发编程",
        "java虚拟机": "JVM",
        "springmvc": "Spring MVC",
        "springcloud": "Spring Cloud",
        "mybatis": "MyBatis",
        "object": "Object",
    }
    return aliases.get(value.lower(), value)


def prepare():
    data = old.load_existing_bank()
    categories, topics, rows, declared = old.parse_index()
    old.project_links(topics)
    for topic in topics.values():
        for evidence in topic["projects"]:
            evidence["file"] = old.normfile(evidence["file"])
    questions = data["questions"]
    bank = {q["id"]: q for q in questions}
    if len(bank) != len(questions) or any(
        old.qid(q["q"]) != q["id"] for q in questions
    ):
        raise ValueError("快照稳定题目 ID 不一致")
    row_map = {(file, line): row for row in rows for file, line, _ in row["sources"]}
    for topic in topics.values():
        for file, line in topic.pop("refs", []):
            row = row_map.get((file, line))
            if not row or old.qid(row["q"]) not in bank:
                raise ValueError(
                    f"{topic['id']}: 索引关联无法映射到快照：{file}:{line}"
                )
            identity = old.qid(row["q"])
            if identity not in topic["ids"]:
                topic["ids"].append(identity)
        if len(topic["ids"]) != topic["declared"]:
            raise ValueError(f"{topic['id']}: 解析数量与索引声明不一致")
        topic["status"] = (
            "暂无专属原题"
            if not topic["ids"]
            else ("部分覆盖" if topic.get("partial") else "已收录")
        )
    anomalies, docs, positions = [], {}, {}
    for q in questions:
        for i, source in enumerate(q["sources"]):
            name = old.normfile(source["file"])
            try:
                if name not in docs:
                    docs[name] = old.Document(name)
                pos = docs[name].locate(source["line"], q["q"], anomalies)
                positions[q["id"], i] = (name, pos)
            except (ValueError, FileNotFoundError):
                anomalies.append(
                    dict(
                        status="snapshot_preserved",
                        question_id=q["id"],
                        question=q["q"],
                        file=name,
                        old_line=source["line"],
                        message="当前原文无法定位；保留旧题库快照，未绑定相邻内容",
                    )
                )
    boundaries = {}
    for name, pos in positions.values():
        boundaries.setdefault(name, set()).add(pos)
    boundaries = {name: sorted(items) for name, items in boundaries.items()}
    for q in questions:
        refreshed = []
        for i, source in enumerate(q["sources"]):
            location = positions.get((q["id"], i))
            if location:
                name, pos = location
                current = docs[name].extract(pos, boundaries[name])
                current["verification"] = "current_source"
                if current["raw"] != source["raw"]:
                    anomalies.append(
                        dict(
                            status="source_updated",
                            question_id=q["id"],
                            file=name,
                            old_line=source["line"],
                            line=pos + 1,
                        )
                    )
                refreshed.append(current)
            else:
                refreshed.append(
                    dict(
                        source,
                        file=old.normfile(source["file"]),
                        verification="snapshot_only",
                    )
                )
        q["sources"] = refreshed
        answers = [i for i, s in enumerate(refreshed) if s["markdown"]]
        q["primary"] = next(
            (i for i in answers if refreshed[i].get("brief")),
            answers[0] if answers else 0,
        )
    actual = dict(
        categories=len(categories),
        topics=len(topics),
        questions=len({old.qid(r["q"]) for r in rows}),
        sources=sum(len(r["sources"]) for r in rows),
    )
    if any(actual[key] != value for key, value in declared.items()):
        raise ValueError("简历索引声明与实际解析不一致")
    nodes, edges = {}, {}
    modules = {m[0]: m[1] for m in data["modules"]}
    for order, q in enumerate(questions):
        q["sort_keys"] = []
        for source in q["sources"]:
            module = next(
                (m for study, m, raw in old.FILE_MAP if source["file"] in (study, raw)),
                q["c"],
            )
            root = "module:" + module
            if root not in nodes:
                nodes[root] = dict(
                    id=root,
                    parent_id=None,
                    name=modules.get(module, module),
                    module=module,
                    position=len(nodes),
                )
            path, parent = [], root
            edges[q["id"], parent] = min(edges.get((q["id"], parent), order), order)
            # The snapshot contains the verified original section path for missing questions.
            sections = source["section"].split(" / ")
            if sections and old.canonical(sections[-1]) == old.canonical(q["q"]):
                sections.pop()
            for heading in sections:
                name = normalized_heading(heading)
                if not name or name == modules.get(module):
                    continue
                path.append(name.casefold())
                identity = "node:" + digest(module + "/" + "/".join(path))[:20]
                if identity not in nodes:
                    nodes[identity] = dict(
                        id=identity,
                        parent_id=parent,
                        name=name,
                        module=module,
                        position=len(nodes),
                    )
                edges[q["id"], identity] = min(
                    edges.get((q["id"], identity), order), order
                )
                parent = identity
            q["sort_keys"].append(
                (
                    nodes[root]["position"],
                    nodes[parent]["position"],
                    source["line"],
                    q["id"],
                )
            )
    for order, q in enumerate(sorted(questions, key=lambda q: min(q["sort_keys"]))):
        q["position"] = order
    for q in questions:
        del q["sort_keys"]
    report = dict(
        allQuestions=len(questions),
        actual=actual,
        declared=declared,
        withoutResume=sum(not q["topics"] for q in questions),
        catalogNodes=len(nodes),
        zeroTopics=[t["id"] for t in topics.values() if not t["ids"]],
        partialTopics=[t["id"] for t in topics.values() if t.get("partial")],
        missingAnswers=sum(
            not any(s["markdown"] for s in q["sources"]) for q in questions
        ),
        multiSource=sum(len(q["sources"]) > 1 for q in questions),
        multiTopic=sum(len(q["topics"]) > 1 for q in questions),
        anomalies=anomalies,
        unlocated=[a for a in anomalies if a["status"] == "snapshot_preserved"],
    )
    payload = dict(
        questions=questions,
        topics=list(topics.values()),
        nodes=list(nodes.values()),
        edges=[
            dict(question_id=q, node_id=n, position=p) for (q, n), p in edges.items()
        ],
        modules=data["modules"],
    )
    version = digest(json.dumps(payload, ensure_ascii=False, sort_keys=True))[:24]
    report["version"] = version
    return payload, report


def publish(session):
    payload, report = prepare()
    version = report["version"]
    existing = session.get(BankVersion, version)
    if existing:
        return dict(existing.report, reused=True)
    now = datetime.now(timezone.utc).isoformat()
    previous_ids = set(session.scalars(select(Question.id).where(Question.active)))
    current_ids = {q["id"] for q in payload["questions"]}
    report["diff"] = dict(
        added=sorted(current_ids - previous_ids),
        removed=sorted(previous_ids - current_ids),
        retained=len(current_ids & previous_ids),
    )
    session.add(BankVersion(id=version, created_at=now, report=report))
    session.flush()
    # Published release files are immutable source snapshots for future RAG reindexing.
    # Verification databases keep their release files beside the disposable DB.
    releases = (
        Path(session.get_bind().engine.url.database).resolve().parent / "releases"
    )
    releases.mkdir(parents=True, exist_ok=True)
    (releases / f"{version}.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    for model in (QuestionCatalogNode, ProjectRelation, QuestionResumeTopic):
        session.execute(delete(model))
    # Parent nodes are inserted in pre-order. Clear old tree children first.
    for node in session.scalars(
        select(CatalogNode).order_by(CatalogNode.position.desc())
    ).all():
        session.delete(node)
        session.flush()
    session.execute(delete(ResumeTopic))
    for q in session.scalars(select(Question)):
        q.active = False
    for order, q in enumerate(payload["questions"]):
        values = dict(
            title=q["q"],
            module=q["c"],
            frequency=q["f"],
            position=q["position"],
            primary_source=q["primary"],
            active=True,
            version_id=version,
            question_uid=q["id"],
            legacy_question_id=q["id"],
            canonical_text=old.canonical(q["q"]),
            content_fingerprint=digest(old.canonical(q["q"])),
            state=(
                "source_missing"
                if any(s["verification"] == "snapshot_only" for s in q["sources"])
                else "active"
                if any(s["markdown"] for s in q["sources"])
                else "link_only"
                if all(s["kind"] == "link" for s in q["sources"])
                else "answer_missing"
            ),
        )
        item = session.get(Question, q["id"])
        if item:
            for k, v in values.items():
                setattr(item, k, v)
        else:
            session.add(Question(id=q["id"], **values))
    session.flush()
    for q in payload["questions"]:
        for order, s in enumerate(q["sources"]):
            file_path = old.BASE / s["file"]
            document_hash = (
                hashlib.sha256(file_path.read_bytes()).hexdigest()
                if file_path.exists()
                else digest("missing")
            )
            document_id = digest(version + s["file"])[:32]
            if not session.get(SourceDocument, document_id):
                session.add(
                    SourceDocument(
                        id=document_id,
                        path=s["file"],
                        content_hash=document_hash,
                        version_id=version,
                        document_uid="doc-" + digest(s["file"])[:24],
                    )
                )
                session.flush()
            session.add(
                QuestionSource(
                    question_id=q["id"],
                    document_id=document_id,
                    start_line=s["line"],
                    end_line=s["end"],
                    section_path=s["section"],
                    markdown=s["markdown"],
                    raw_markdown=s["raw"],
                    missing=s.get("missing", ""),
                    kind=s.get("kind", "heading"),
                    content_hash=digest(s["raw"]),
                    verification=s["verification"],
                    position=order,
                    version_id=version,
                    brief=s.get("brief", ""),
                    chunk_content_hash=digest(s["markdown"]),
                    link_only=not s["markdown"] and s["kind"] == "link",
                    answer_missing=not s["markdown"],
                    unlocated=s["verification"] == "snapshot_only",
                    last_located_version=version
                    if s["verification"] == "current_source"
                    else None,
                )
            )
    for node in payload["nodes"]:
        session.add(CatalogNode(**node))
        session.flush()
    session.add_all(QuestionCatalogNode(**edge) for edge in payload["edges"])
    for order, t in enumerate(payload["topics"]):
        session.add(
            ResumeTopic(
                id=t["id"],
                name=t["name"],
                category=t["category"],
                relation=t["relation"],
                evidence=t["evidence"],
                status=t["status"],
                gap=t.get("gap", ""),
                prerequisites=t["prerequisites"],
                position=order,
            )
        )
        session.flush()
        session.add_all(
            QuestionResumeTopic(question_id=q, topic_id=t["id"], position=i)
            for i, q in enumerate(t["ids"])
        )
        session.add_all(
            ProjectRelation(
                topic_id=t["id"],
                project=p["name"],
                evidence=p["text"],
                file=p["file"],
                line=p["line"],
            )
            for p in t["projects"]
        )
    setting = session.get(AppSetting, "bank")
    if setting:
        setting.value = dict(version=version, modules=payload["modules"])
    else:
        session.add(
            AppSetting(
                key="bank", value=dict(version=version, modules=payload["modules"])
            )
        )
    run_id = "bank:" + version
    session.add(
        ImportRun(
            id=run_id,
            kind="catalog",
            content_hash=version,
            created_at=now,
            report=report,
        )
    )
    session.flush()
    session.add_all(
        ImportAnomaly(run_id=run_id, details=a) for a in report["anomalies"]
    )
    return report
