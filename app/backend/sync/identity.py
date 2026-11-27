"""Permanent UIDs are independent of current wording and legacy text hashes."""

import re

from backend.sync.config import sha
from importer.legacy import parser as legacy

PARSER_VERSION = "markdown-sync-v1"


def canonical(text):
    # Difficulty annotations are presentation, never a semantic fuzzy match.
    text = re.sub(r"\[(.*?)\]\([^)]*\)", r"\1", text)
    text = re.sub(
        r"\[(?:简单|中等|困难|Easy|Medium|Hard)\]\s*$", "", legacy.plain(text)
    )
    return legacy.canonical(text)


def legacy_id(text):
    return legacy.qid(text)


def document_uid(path):
    return "doc-" + sha(path.replace("\\", "/"))[:24]


def source_state(sources):
    if any(s.get("verification") == "snapshot_only" for s in sources):
        return "source_missing"
    if any(s.get("markdown") for s in sources):
        return "active"
    return (
        "link_only"
        if sources and all(s.get("kind") == "link" for s in sources)
        else "answer_missing"
    )


def enrich_question(q):
    q.setdefault("question_uid", q["id"])
    q.setdefault("legacy_question_id", legacy_id(q["q"]))
    q["canonical_text"] = canonical(q["q"])
    q["content_fingerprint"] = sha(q["canonical_text"])
    q.setdefault("active", True)
    q.setdefault("state", source_state(q["sources"]))
    q.setdefault("aliases", [])
    for s in q["sources"]:
        s["link_only"] = not bool(s.get("markdown")) and s.get("kind") == "link"
        s["answer_missing"] = not bool(s.get("markdown"))
        s["unlocated"] = s.get("verification") == "snapshot_only"
        s.setdefault("document_uid", document_uid(s["file"]))
        s.setdefault("source_content_hash", sha(s["raw"]))
        s.setdefault("chunk_content_hash", sha(s.get("markdown", "")))
        s.setdefault("context_fingerprint", sha(s.get("markdown", "")[:1000]))
        s.setdefault("parser_version", "legacy-v1")
        s.setdefault("brief", "")
    return q
