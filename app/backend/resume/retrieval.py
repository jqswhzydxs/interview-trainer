"""Bounded lexical RAG over current database sources, without network search."""

from collections import defaultdict

from sqlalchemy import select

from backend.ai.provider import ProviderError
from backend.ai.service import bigrams
from backend.catalog.models import (
    CatalogNode,
    Question,
    QuestionCatalogNode,
    QuestionSource,
    SourceDocument,
)
from backend.resume.prompts import rerank_messages
from backend.resume.schemas import Rerank
from backend.sync.identity import canonical
from backend.sync.models import QuestionAlias


def source_snapshot(question, source, document):
    return {
        "question_id": question.id,
        "question_uid": question.question_uid or question.id,
        "source_id": source.id,
        "file": document.path,
        "section_path": source.section_path,
        "start_line": source.start_line,
        "end_line": source.end_line,
        "verification": source.verification,
        "bank_version": source.version_id,
        "content_hash": source.content_hash,
        "unlocated": source.unlocated,
        "answer_missing": source.answer_missing,
    }


def located(source):
    return (
        source.verification in {"current_source", "verified", "exact", "relocated"}
        and not source.unlocated
        and source.start_line > 0
        and source.end_line >= source.start_line
    )


class RetrievalIndex:
    def __init__(self, session):
        aliases, nodes, sources = (
            defaultdict(list),
            defaultdict(list),
            defaultdict(list),
        )
        for row in session.scalars(select(QuestionAlias)):
            aliases[row.question_uid].extend([row.text, row.canonical_text])
        for identity, name in session.execute(
            select(QuestionCatalogNode.question_id, CatalogNode.name).join(
                CatalogNode, CatalogNode.id == QuestionCatalogNode.node_id
            )
        ):
            nodes[identity].append(name)
        questions = list(session.scalars(select(Question).where(Question.active)))
        for source, document in session.execute(
            select(QuestionSource, SourceDocument)
            .join(SourceDocument, SourceDocument.id == QuestionSource.document_id)
            .join(Question, Question.id == QuestionSource.question_id)
            .where(
                Question.active,
                QuestionSource.version_id == Question.version_id,
            )
        ):
            sources[source.question_id].append((source, document))
        self.rows = []
        for q in questions:
            available = sources[q.id]
            if not available:
                continue
            available.sort(
                key=lambda pair: (
                    not located(pair[0]),
                    pair[0].answer_missing,
                    not bool(pair[0].markdown.strip()),
                    pair[0].position,
                    pair[0].id,
                )
            )
            source, document = available[0]
            fields = [
                canonical(" ".join([q.title, q.canonical_text, *aliases[q.id]])),
                canonical(
                    " ".join(
                        [
                            q.module,
                            q.kind,
                            *nodes[q.id],
                            *[s.section_path for s, _ in available],
                        ]
                    )
                ),
                canonical(
                    " ".join(s.markdown + " " + s.raw_markdown for s, _ in available)
                ),
            ]
            self.rows.append(
                {
                    "question_id": q.id,
                    "title": q.title,
                    "module": q.module,
                    "section_path": source.section_path,
                    "summary": (source.brief or source.markdown)[:240],
                    "source": source_snapshot(q, source, document),
                    "fields": [(text, bigrams(text)) for text in fields],
                }
            )

    def candidates(self, topic, limit=12):
        terms = [canonical(t) for t in [topic.name, *topic.search_terms] if t.strip()]
        hits = []
        for row in self.rows:
            strengths = []
            for text, grams in row["fields"]:
                strengths.append(
                    max(
                        (
                            1.0
                            if term in text
                            else len(bigrams(term) & grams)
                            / max(1, len(bigrams(term)))
                            * 0.72
                            for term in terms
                        ),
                        default=0,
                    )
                )
            score = min(
                1.0,
                max(strengths[0] * 0.86, strengths[1] * 0.58, strengths[2] * 0.48)
                + strengths[1] * 0.08
                + strengths[2] * 0.06,
            )
            if score >= 0.24:
                hits.append(dict(row, score=round(score, 4)))
        return sorted(hits, key=lambda r: (-r["score"], r["question_id"]))[:limit]


def model_candidates(candidates):
    return [
        {
            "question_id": r["question_id"],
            "title": r["title"][:500],
            "module": r["module"][:100],
            "section_path": r["section_path"][:300],
            "summary": r["summary"],
            "score": r["score"],
        }
        for r in candidates
    ]


def rank_candidates(provider, topic, candidates):
    """Resolve model-only short IDs in the exact request pool, never in the bank."""
    if not candidates:
        return [], None
    pool = {f"C{index:02d}": row for index, row in enumerate(candidates, 1)}
    payload = model_candidates(candidates)
    for alias, row in zip(pool, payload, strict=True):
        row["question_id"] = alias
    invalid_output = False
    for attempt in range(2):
        try:
            raw = provider.generate_json(
                rerank_messages(topic, payload, repair=bool(attempt))
            )
            result = Rerank.model_validate_json(raw)
            if any(
                selection.question_id not in pool for selection in result.selections
            ):
                raise ValueError("Unknown candidate reference")
            # Duplicate valid IDs are one choice, not a reason to discard a resume.
            selected = {}
            for selection in result.selections:
                prior = selected.get(selection.question_id)
                if prior is None or selection.confidence > prior.confidence:
                    selected[selection.question_id] = selection
            return [
                (
                    pool[selection.question_id],
                    selection.reason,
                    selection.confidence,
                    "llm_rerank",
                )
                for selection in selected.values()
            ], None
        except (ProviderError, AttributeError):
            break
        except ValueError:
            # Do not echo or retain the invalid model response in logs/prompts.
            invalid_output = True
    selections = [
        (
            row,
            "标题与检索词高度匹配（模型重排未通过或不可用）",
            row["score"],
            "deterministic",
        )
        for row in candidates
        if row["score"] >= 0.7
    ][:3]
    cause = "重排返回未通过候选校验" if invalid_output else "模型重排不可用"
    warning = cause + (
        "，已采用高置信度确定性匹配"
        if selections
        else "，此主题没有高置信度确定性匹配，已跳过"
    )
    return selections, warning
