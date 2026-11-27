"""Offline candidate selection contracts; the model never supplies bank identities."""

import json

import pytest

from backend.resume.retrieval import rank_candidates
from backend.resume.schemas import RERANK_PROMPT_VERSION, Topic


def topic():
    return Topic(
        name="事务",
        type="knowledge",
        project_name="",
        relation="direct",
        evidence="使用事务",
        start_line=1,
        end_line=1,
        search_terms=["事务"],
        confidence=0.9,
    )


def candidates():
    return [
        {
            "question_id": "stable-bank-a",
            "title": "事务原子性",
            "module": "db",
            "section_path": "事务",
            "summary": "原文摘要",
            "score": 0.9,
        },
        {
            "question_id": "stable-bank-b",
            "title": "隔离级别",
            "module": "db",
            "section_path": "事务",
            "summary": "原文摘要",
            "score": 0.6,
        },
    ]


def choice(identity, confidence=0.9, **extra):
    return dict(
        question_id=identity, reason="与项目事务相关", confidence=confidence, **extra
    )


def result(*selections):
    return {"prompt_version": RERANK_PROMPT_VERSION, "selections": list(selections)}


class QueueProvider:
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.calls = []

    def generate_json(self, messages):
        self.calls.append(messages)
        response = next(self.responses)
        return (
            json.dumps(response, ensure_ascii=False)
            if isinstance(response, dict)
            else response
        )


def test_short_references_map_to_real_ids_and_duplicate_choices_deduplicate():
    provider = QueueProvider(
        result(choice("C01", 0.8), choice("C01", 0.95), choice("C02"))
    )
    selections, warning = rank_candidates(provider, topic(), candidates())
    assert warning is None
    assert [s[0]["question_id"] for s in selections] == [
        "stable-bank-a",
        "stable-bank-b",
    ]
    assert selections[0][2] == 0.95
    assert all(s[3] == "llm_rerank" for s in selections)
    messages = provider.calls[0]
    payload = json.loads(messages[1]["content"])
    assert [c["question_id"] for c in payload["candidates"]] == ["C01", "C02"]
    assert "stable-bank" not in json.dumps(messages)
    schema = json.loads(messages[0]["content"].split("Schema:\n")[1])
    assert schema["$defs"]["Selection"]["properties"]["question_id"]["enum"] == [
        "C01",
        "C02",
    ]


def test_unknown_id_is_rejected_then_one_bounded_repair_can_succeed():
    provider = QueueProvider(result(choice("C99")), result(choice("C02")))
    selections, warning = rank_candidates(provider, topic(), candidates())
    assert len(provider.calls) == 2
    assert warning is None
    assert [s[0]["question_id"] for s in selections] == ["stable-bank-b"]
    assert selections[0][3] == "llm_rerank"
    assert "上一次输出未通过" in provider.calls[1][0]["content"]
    assert "C99" not in json.dumps(provider.calls[1])


@pytest.mark.parametrize(
    "invalid",
    [
        result(choice("invented")),
        result(choice("stable-bank-b")),
        result(choice("C01"), choice("C99")),
        result(choice("C01", confidence=1.1)),
        result(choice("C01", answer="模型编造的答案")),
        "not JSON",
    ],
)
def test_invalid_model_output_never_becomes_a_knowledge_base_match(invalid):
    provider = QueueProvider(invalid, invalid)
    selections, warning = rank_candidates(provider, topic(), candidates())
    assert len(provider.calls) == 2
    assert "未通过候选校验" in warning
    assert len(selections) == 1
    assert selections[0][0]["question_id"] == "stable-bank-a"
    assert selections[0][3] == "deterministic"


def test_no_confident_fallback_is_skipped_without_inventing_a_question():
    rows = candidates()
    rows[0]["score"] = 0.69
    selections, warning = rank_candidates(
        QueueProvider(result(choice("C99")), result(choice("C99"))), topic(), rows
    )
    assert selections == []
    assert "没有高置信度" in warning


def test_valid_empty_selection_does_not_trigger_fallback_or_retry():
    provider = QueueProvider(result())
    selections, warning = rank_candidates(provider, topic(), candidates())
    assert selections == []
    assert warning is None
    assert len(provider.calls) == 1
