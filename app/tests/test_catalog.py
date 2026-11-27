import hashlib
from pathlib import Path
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from importer.legacy import parser as old
from importer.build import prepare, publish, normalized_heading
from backend.db import writing
from backend.catalog.models import *


def test_snapshot_ids_counts_sources_topics_and_gaps(engine, client):
    snapshot = old.load_existing_bank()
    data = client.get("/api/catalog/bootstrap").json()
    report = data["report"]
    categories, topics, rows, declared = old.parse_index()
    assert {q["id"] for q in data["questions"]} == {
        q["id"] for q in snapshot["questions"]
    }
    assert all(old.qid(q["title"]) == q["id"] for q in data["questions"])
    assert report["allQuestions"] == len(snapshot["questions"]) == 1250
    assert report["actual"] == dict(
        categories=len(categories),
        topics=len(topics),
        questions=len({old.qid(r["q"]) for r in rows}),
        sources=sum(len(r["sources"]) for r in rows),
    )
    assert all(report["actual"][key] == value for key, value in declared.items())
    assert set().union(*(set(n["ids"]) for n in data["nodes"])) == {
        q["id"] for q in data["questions"]
    }
    assert all(len(n["ids"]) == len(set(n["ids"])) for n in data["nodes"])
    assert len(data["nodes"]) > len(topics)
    assert report["withoutResume"] == len(
        {q["id"] for q in data["questions"]}
        - {q for t in data["topics"] for q in t["ids"]}
    )
    assert all(
        t["id"] in topics
        and set(t["ids"])
        == set(next(s["ids"] for s in snapshot["topics"] if s["id"] == t["id"]))
        for t in data["topics"]
    )
    for code, prereq in [("S08", "C12"), ("G06", "G05")]:
        topic = next(t for t in data["topics"] if t["id"] == code)
        assert not topic["ids"] and prereq in topic["prerequisites"]
    assert sum(not t["ids"] for t in data["topics"]) == len(report["zeroTopics"]) == 18
    assert report["multiSource"] > 0 and report["multiTopic"] > 0
    assert any(len({p["project"] for p in t["projects"]}) > 1 for t in data["topics"])


def test_sources_are_contiguous_and_unlocated_are_snapshot_only(engine):
    payload, report = prepare()
    assert {old.canonical(a["question"]) for a in report["unlocated"]} == {
        "long和int可以相互转换吗",
        "为什么String是不可变的？",
    }
    original = {q["id"]: q for q in old.load_existing_bank()["questions"]}
    for q in payload["questions"]:
        for i, s in enumerate(q["sources"]):
            if s["verification"] == "snapshot_only":
                assert s["raw"] == original[q["id"]]["sources"][i]["raw"]
                assert q["id"] in {a["question_id"] for a in report["unlocated"]}
            else:
                doc = old.Document(s["file"])
                assert s["raw"] == "\n".join(doc.lines[s["line"] - 1 : s["end"]])
                assert doc.match(s["line"] - 1, q["q"])
            assert s["markdown"] in s["raw"] or not s["markdown"]
    spring = next(
        q for q in payload["questions"] if "SpringBoot里面有哪些重要的注解" in q["q"]
    )
    answer = spring["sources"][spring["primary"]]["markdown"]
    for term in (
        "@ConfigurationProperties",
        "@EnableConfigurationProperties",
        "@ConfigurationPropertiesScan",
        "`@Bean`",
    ):
        assert term in answer
    assert "springboot怎么开启事务" not in answer


def test_project_evidence_and_shared_identity(client):
    data = client.get("/api/catalog/bootstrap").json()
    for topic in data["topics"]:
        for project in topic["projects"]:
            line = (
                (old.BASE / project["file"])
                .read_text(encoding="utf-8")
                .splitlines()[project["line"] - 1]
            )
            assert project["evidence"] in (old.plain(line), topic["evidence"])
    shared = next(t["ids"][0] for t in data["topics"] if t["ids"])
    client.post(
        f"/api/learning/{shared}/progress", json={"action": "mastered"}
    ).raise_for_status()
    assert (
        client.get("/api/catalog/questions/" + shared).json()["progress"]["status"]
        == "mastered"
    )
    assert (
        client.get("/api/catalog/bootstrap").json()["progress"][shared]["status"]
        == "mastered"
    )


def test_combined_filters_and_explicit_order(client):
    data = client.get("/api/catalog/bootstrap").json()
    q = next(q for q in data["questions"] if q["frequency"] == "high")
    node = next(n for n in data["nodes"] if q["id"] in n["ids"])
    client.post("/api/learning/" + q["id"] + "/progress", json={"action": "weak"})
    filters = dict(
        node=node["id"], search=q["title"], frequency=q["frequency"], weak=True
    )
    result = client.post("/api/catalog/questions", json=filters).json()
    assert [r["id"] for r in result] == [q["id"]]
    assert (
        client.post(
            "/api/catalog/questions", json=dict(filters, frequency="low")
        ).json()
        == []
    )
    first = client.post("/api/catalog/questions", json={}).json()
    assert first == client.post("/api/catalog/questions", json={}).json()
    assert [q["id"] for q in first] == [q["id"] for q in data["questions"]]


def test_publish_is_deterministic_and_idempotent(engine):
    assert normalized_heading("1 MySQL面试题") == normalized_heading("MySQL")
    assert normalized_heading("5 Spring面试题") == normalized_heading("Spring")
    assert normalized_heading("SpringBoot") == normalized_heading("Spring Boot")
    first, report = prepare()
    second, other = prepare()
    assert first == second and report == other
    with writing(engine) as session:
        assert publish(session)["reused"]
    with Session(engine) as session:
        assert session.scalar(
            select(func.count()).select_from(Question).where(Question.active)
        ) == len(first["questions"])
