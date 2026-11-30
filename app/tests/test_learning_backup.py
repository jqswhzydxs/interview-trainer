import copy
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from backend.learning.models import AnswerView


@pytest.fixture
def engine(public_engine):
    return public_engine


def sample(client):
    return client.get("/api/catalog/bootstrap").json()["questions"][0]["id"]


def test_reads_navigation_and_filters_never_increment_views(client, engine):
    identity = sample(client)
    for _ in range(3):
        client.get("/api/catalog/bootstrap")
        client.get("/api/catalog/questions/" + identity)
        client.post(
            "/api/learning/navigate",
            json=dict(filters={}, mode="sequential", current=identity, delta=1),
        )
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AnswerView)) == 0
    for _ in range(3):
        client.post(
            "/api/learning/" + identity + "/progress", json={"action": "view"}
        ).raise_for_status()
    assert client.get("/api/catalog/bootstrap").json()["todayViewed"] == 1
    assert (
        client.get("/api/catalog/questions/" + identity).json()["review"]["count"] == 0
    )


def test_random_round_no_duplicates_and_resume_cursor(client):
    boot = client.get("/api/catalog/bootstrap").json()
    node = next(n for n in boot["nodes"] if 2 <= len(n["ids"]) <= 6)
    request = dict(filters=dict(node=node["id"]), mode="random", delta=0)
    result = client.post("/api/learning/navigate", json=request).json()
    ids = [result["id"]]
    assert result == client.post("/api/learning/navigate", json=request).json()
    for _ in range(result["total"] - 1):
        result = client.post(
            "/api/learning/navigate", json=dict(request, delta=1)
        ).json()
        ids.append(result["id"])
    assert set(ids) == set(node["ids"]) and len(ids) == len(set(ids))
    assert (
        client.post("/api/learning/navigate", json=dict(request, delta=1)).json()[
            "round"
        ]
        == 2
    )
    client.put(
        "/api/learning/preferences/all",
        json={"value": {"current": ids[-1], "node": node["id"]}},
    )
    assert (
        client.get("/api/catalog/bootstrap").json()["settings"]["ui:all"]["current"]
        == ids[-1]
    )


def test_legacy_backup_preview_commit_idempotence_orphans_and_roundtrip(client):
    identity = sample(client)
    payload = dict(
        format="interview-notebook-backup",
        version=1,
        state=dict(
            progress={
                identity: dict(viewed=True, status="mastered"),
                "q-removed": dict(viewed=True, status="weak"),
            },
            daily={"2026-11-20": [identity, "q-removed"]},
            views={"all": {"current": identity, "mode": "sequential"}},
            checkins=dict(
                version=1,
                records={
                    identity: {
                        "2026-11-20": {"checked": True},
                        "2026-11-21": {"checked": True},
                    },
                    "q-removed": {"2026-11-19": {"checked": True}},
                },
            ),
        ),
    )
    preview = client.post("/api/backup/preview", json={"payload": payload}).json()
    assert preview["matched"] == [identity] and preview["unmatched"] == ["q-removed"]
    assert preview["newCheckins"] == 3 and preview["newLearning"] == 2
    assert client.get("/api/review").json()["planned"] == []
    assert (
        client.post(
            "/api/backup/import", json=dict(payload=payload, digest="changed")
        ).status_code
        == 422
    )
    body = dict(payload=payload, digest=preview["digest"], target_digest=preview.get('target_digest'))
    assert not client.post("/api/backup/import", json=body).json()["repeated"]
    repeated = client.post("/api/backup/import", json=body).json()
    assert (
        repeated["repeated"]
        and repeated["newCheckins"] == 0
        and repeated["duplicates"] == 3
    )
    export = client.get("/api/backup/export").json()
    assert export["state"]["checkins"]["records"]["q-removed"]["2026-11-19"]["checked"]
    assert export["state"]["daily"]["2026-11-20"] == sorted([identity, "q-removed"])
    again = client.post("/api/backup/preview", json={"payload": export}).json()
    assert again["newCheckins"] == 0 and again["newLearning"] == 0
    assert (
        client.post(
            "/api/backup/import", json=dict(payload=export, digest=again["digest"], target_digest=again.get('target_digest'))
        ).status_code
        == 200
    )
    assert len(client.get("/api/review").json()["history"]["2026-11-20"]) == 1
    assert any(e["orphan"] for e in client.get("/api/review").json()["planned"])


def test_backup_invalid_data_is_reported_and_script_keys_rejected(client):
    payload = dict(
        format="interview-notebook-backup",
        version=1,
        state=dict(
            progress={},
            checkins=dict(
                version=1,
                records={
                    "__proto__": {"2026-11-20": {"checked": True}},
                    "q-test": {"2026-02-30": {"checked": True}},
                },
            ),
        ),
    )
    report = client.post("/api/backup/preview", json={"payload": payload}).json()
    assert len(report["anomalies"]) == 2 and report["newCheckins"] == 0
    payload["state"]["progress"] = []
    assert (
        client.post("/api/backup/preview", json={"payload": payload}).status_code == 422
    )
    assert (
        client.post(
            "/api/review/q-test",
            headers={"Origin": "https://evil.example"},
            json={"action": "checkin"},
        ).status_code
        == 403
    )
