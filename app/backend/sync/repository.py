"""Catalog snapshots and atomic catalog writes. Learning tables are never written here."""

import json
import sqlite3
import uuid
from contextlib import closing
from copy import deepcopy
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
from backend.config import ROOT
from backend.learning.models import AppSetting
from backend.sync.config import SyncError, sha
from backend.sync.identity import (
    PARSER_VERSION,
    canonical,
    document_uid,
    enrich_question,
    legacy_id,
)
from backend.sync.models import (
    CatalogEvent,
    CatalogSnapshot,
    NoteDocument,
    QuestionAlias,
    QuestionVersion,
    RagChunk,
)


def now():
    return datetime.now(timezone.utc).isoformat()


def current_version(session):
    setting = session.get(AppSetting, "bank")
    if not setting:
        raise SyncError("题库尚未初始化，请先运行初始化命令")
    return setting.value["version"]


def export_catalog(session, question_ids=None):
    topics = []
    topic_links = list(
        session.scalars(
            select(QuestionResumeTopic).order_by(QuestionResumeTopic.position)
        )
    )
    for t in session.scalars(select(ResumeTopic).order_by(ResumeTopic.position)):
        projects = [
            dict(name=p.project, text=p.evidence, file=p.file, line=p.line)
            for p in session.scalars(
                select(ProjectRelation).where(ProjectRelation.topic_id == t.id)
            )
        ]
        topics.append(
            dict(
                id=t.id,
                name=t.name,
                category=t.category,
                relation=t.relation,
                evidence=t.evidence,
                status=t.status,
                gap=t.gap,
                prerequisites=t.prerequisites,
                partial=t.status == "部分覆盖",
                projects=projects,
                ids=[l.question_id for l in topic_links if l.topic_id == t.id],
            )
        )
    questions = []
    query = select(Question).order_by(Question.position, Question.id)
    if question_ids is not None:
        query = query.where(Question.id.in_(question_ids))
    for q in session.scalars(query):
        sources = []
        rows = session.execute(
            select(QuestionSource, SourceDocument)
            .join(SourceDocument, SourceDocument.id == QuestionSource.document_id)
            .where(
                QuestionSource.question_id == q.id,
                QuestionSource.version_id == q.version_id,
            )
            .order_by(QuestionSource.position)
        )
        for s, d in rows:
            sources.append(
                dict(
                    file=d.path,
                    document_uid=d.document_uid or document_uid(d.path),
                    line=s.start_line,
                    end=s.end_line,
                    section=s.section_path,
                    markdown=s.markdown,
                    brief=s.brief,
                    raw=s.raw_markdown,
                    missing=s.missing,
                    kind=s.kind,
                    verification=s.verification,
                    source_content_hash=s.content_hash,
                    parser_version=s.parser_version,
                    context_fingerprint=s.context_fingerprint,
                    chunk_content_hash=s.chunk_content_hash,
                    last_located_version=s.last_located_version,
                    last_indexed_version=s.last_indexed_version,
                    rag_index_status=s.rag_index_status,
                )
            )
        aliases = [
            dict(
                text=a.text,
                canonical_text=a.canonical_text,
                legacy_question_id=a.legacy_question_id,
                fingerprint=a.fingerprint,
            )
            for a in session.scalars(
                select(QuestionAlias).where(QuestionAlias.question_uid == q.id)
            )
        ]
        questions.append(
            enrich_question(
                dict(
                    id=q.id,
                    q=q.title,
                    c=q.module,
                    f=q.frequency,
                    kind=q.kind,
                    details=deepcopy(q.details),
                    position=q.position,
                    primary=q.primary_source,
                    active=q.active,
                    state=q.state,
                    sources=sources,
                    aliases=aliases,
                    topics=[l.topic_id for l in topic_links if l.question_id == q.id],
                )
            )
        )
    nodes = [
        {c.name: getattr(n, c.name) for c in n.__table__.columns}
        for n in session.scalars(select(CatalogNode).order_by(CatalogNode.position))
    ]
    edges = [
        dict(question_id=e.question_id, node_id=e.node_id, position=e.position)
        for e in session.scalars(select(QuestionCatalogNode))
    ]
    return dict(
        questions=questions,
        topics=topics,
        nodes=nodes,
        edges=edges,
        modules=session.get(AppSetting, "bank").value["modules"],
    )


def public_manifest(manifest, include_text=True):
    return [
        {k: v for k, v in f.items() if include_text or k != "text"} for f in manifest
    ]


def with_aliases(session, payload):
    payload = deepcopy(payload)
    questions = {q["id"]: q for q in payload["questions"]}
    extra = list(
        session.scalars(select(Question.id).where(Question.id.not_in(list(questions))))
    )
    if extra:
        for q in export_catalog(session, extra)["questions"]:
            q["active"] = False
            q["state"] = "retired"
            q["topics"] = []
            # Identities introduced after a rollback are historical snapshots;
            # their uploaded documents need not exist in the restored manifest.
            for source in q["sources"]:
                source["verification"] = "snapshot_only"
            payload["questions"].append(q)
            questions[q["id"]] = q
    for alias in session.scalars(select(QuestionAlias).order_by(QuestionAlias.id)):
        q = questions.get(alias.question_uid)
        if q is not None and not any(
            a["text"] == alias.text for a in q.get("aliases", [])
        ):
            q.setdefault("aliases", []).append(
                dict(
                    text=alias.text,
                    canonical_text=alias.canonical_text,
                    legacy_question_id=alias.legacy_question_id,
                    fingerprint=alias.fingerprint,
                )
            )
    return payload


def legacy_manifest(captured, expected, created_at=None):
    path = ROOT / "docs/protected-inputs.json"
    legacy_hashes = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    protected = {
        key.replace("\\", "/"): value
        for key, value in legacy_hashes.items()
    }
    result = []
    for entry in captured:
        key_path = next(
            (p for p in protected if "note-" + sha(p)[:16] == entry["key"]), None
        )
        original = next(
            (
                p
                for p in [entry["path"], *entry.get("aliases", []), key_path]
                if p and (p in expected or p in protected)
            ),
            None,
        )
        if original is None:
            continue
        fingerprint = expected.get(original, protected.get(original, ""))
        result.append(
            dict(
                entry,
                id=document_uid(original),
                path=original,
                exists=True,
                sha256=fingerprint,
                content_version=1,
                text=entry["text"] if entry["sha256"] == fingerprint else "",
                last_parsed_at=created_at,
            )
        )
    return result


def seed_legacy_history(session, captured, current):
    directory = (
        Path(session.get_bind().engine.url.database).resolve().parent / "releases"
    )
    known = set(session.scalars(select(Question.id)))
    for bank in session.scalars(select(BankVersion).where(BankVersion.id != current)):
        if session.get(CatalogSnapshot, bank.id):
            continue
        if len(bank.id) != 24 or any(c not in "0123456789abcdef" for c in bank.id):
            continue
        path = directory / (bank.id + ".json")
        if not path.is_file():
            continue
        payload = json.loads(path.read_text(encoding="utf-8"))
        ids = [q["id"] for q in payload.get("questions", [])]
        if not ids or len(ids) != len(set(ids)) or not set(ids).issubset(known):
            continue
        expected = {
            d.path: d.content_hash
            for d in session.scalars(
                select(SourceDocument).where(SourceDocument.version_id == bank.id)
            )
        }
        manifest = legacy_manifest(captured, expected, bank.created_at)
        for q in payload["questions"]:
            for s in q["sources"]:
                s.setdefault("verification", "snapshot_only")
                s.setdefault(
                    "last_located_version",
                    bank.id if s["verification"] == "current_source" else None,
                )
            enrich_question(q)
            if not session.get(QuestionVersion, (q["id"], bank.id)):
                session.add(
                    QuestionVersion(
                        question_uid=q["id"], catalog_version=bank.id, payload=q
                    )
                )
        session.add(
            CatalogSnapshot(
                version_id=bank.id,
                payload=payload,
                manifest=manifest,
                parser_version="legacy-v1",
            )
        )


def ensure_baseline(session, settings, captured):
    version = current_version(session)
    existing = session.get(CatalogSnapshot, version)
    if existing and list(session.scalars(select(NoteDocument.id).limit(1))):
        return
    payload = export_catalog(session)
    expected = {
        d.path: d.content_hash
        for d in session.scalars(
            select(SourceDocument).where(SourceDocument.version_id == version)
        )
    }
    manifest = legacy_manifest(
        captured, expected, session.get(BankVersion, version).created_at
    )
    for f in manifest:
        uid = f["id"]
        if not session.get(NoteDocument, uid):
            session.add(
                NoteDocument(
                    id=uid,
                    config_key=f["key"],
                    path=f["path"],
                    aliases=f.get("aliases", []),
                    role=f["role"],
                    module=f["module"],
                    size=f["size"],
                    mtime_ns=f["mtime_ns"],
                    sha256=f["sha256"],
                    content_version=1,
                    last_parsed_at=f["last_parsed_at"],
                    state="present",
                    content_snapshot=f["text"],
                )
            )
    if not existing:
        session.add(
            CatalogSnapshot(
                version_id=version,
                payload=payload,
                manifest=manifest,
                parser_version="legacy-v1",
            )
        )
    for q in payload["questions"]:
        item = session.get(Question, q["id"])
        item.question_uid = q["id"]
        item.legacy_question_id = q["legacy_question_id"]
        item.canonical_text = q["canonical_text"]
        item.content_fingerprint = q["content_fingerprint"]
        if not session.get(QuestionVersion, (q["id"], version)):
            session.add(
                QuestionVersion(
                    question_uid=q["id"], catalog_version=version, payload=q
                )
            )
    seed_legacy_history(session, captured, version)
    session.flush()


def registered_manifest(session):
    return [
        dict(
            id=d.id,
            key=d.config_key,
            path=d.path,
            aliases=d.aliases,
            role=d.role,
            module=d.module,
            size=d.size,
            mtime_ns=d.mtime_ns,
            sha256=d.sha256,
            content_version=d.content_version,
            last_parsed_at=d.last_parsed_at,
            exists=d.state == "present",
            text=d.content_snapshot,
        )
        for d in session.scalars(select(NoteDocument))
    ]


def sqlite_backup(engine, run_id):
    database = Path(engine.url.database).resolve()
    directory = database.parent / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / ("before-" + run_id + ".db")
    if destination.exists():
        return str(destination)
    with (
        closing(sqlite3.connect(str(database))) as source,
        closing(sqlite3.connect(str(destination))) as target,
    ):
        source.backup(target)
        if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SyncError("发布前数据库备份完整性校验失败")
    return str(destination)


def apply_catalog(
    session, payload, manifest, version, report, operation="publish", fault=None
):
    """Caller owns BEGIN IMMEDIATE. Any exception rolls back the entire publication."""
    created = not session.get(BankVersion, version)
    if created:
        session.add(BankVersion(id=version, created_at=now(), report=report))
        session.flush()
    for model in (QuestionCatalogNode, QuestionResumeTopic, ProjectRelation):
        session.execute(delete(model))
    for n in session.scalars(
        select(CatalogNode).order_by(CatalogNode.position.desc())
    ).all():
        session.delete(n)
        session.flush()
    session.execute(delete(ResumeTopic))
    incoming = {q["id"] for q in payload["questions"]}
    for q in session.scalars(select(Question)):
        if q.id not in incoming:
            q.active = False
            q.state = "retired"
    files = {f["id"]: f for f in manifest}
    old_chunks = list(
        session.scalars(select(RagChunk).where(RagChunk.rag_index_status != "retired"))
    )
    delta = []
    active_hashes = {
        (q["id"], s["document_uid"], s["chunk_content_hash"])
        for q in payload["questions"]
        if q["active"]
        for s in q["sources"]
        if s["verification"] == "current_source"
    }
    deactivated = set()
    for chunk in old_chunks:
        key = (chunk.question_uid, chunk.source_document_id, chunk.chunk_content_hash)
        if key not in active_hashes:
            chunk.rag_index_status = "retired"
            if key not in deactivated:
                delta.append(
                    dict(
                        source_document_id=chunk.source_document_id,
                        question_uid=chunk.question_uid,
                        source_content_hash=chunk.source_content_hash,
                        chunk_content_hash=chunk.chunk_content_hash,
                        action="deactivate",
                    )
                )
                deactivated.add(key)
    for q in payload["questions"]:
        item = session.get(Question, q["id"])
        if not item:
            item = Question(id=q["id"])
            session.add(item)
        values = dict(
            title=q["q"],
            module=q["c"],
            frequency=q["f"],
            position=q["position"],
            primary_source=q["primary"],
            active=q["active"],
            state=q["state"],
            version_id=version,
            question_uid=q["id"],
            legacy_question_id=q["legacy_question_id"],
            canonical_text=q["canonical_text"],
            content_fingerprint=q["content_fingerprint"],
            kind=q.get("kind", "knowledge"),
            details=deepcopy(q.get("details", {})),
        )
        for k, v in values.items():
            setattr(item, k, v)
    session.flush()
    for q in payload["questions"]:
        for s in q["sources"]:
            if s["verification"] == "current_source":
                s["last_located_version"] = version
        if not session.get(QuestionVersion, (q["id"], version)):
            session.add(
                QuestionVersion(
                    question_uid=q["id"], catalog_version=version, payload=q
                )
            )
        all_aliases = [
            dict(text=q["q"], legacy_question_id=legacy_id(q["q"])),
            *q.get("aliases", []),
        ]
        for a in all_aliases:
            key = canonical(a["text"])
            legacy_key = a.get("legacy_question_id") or legacy_id(a["text"])
            exists = session.scalar(
                select(QuestionAlias.id).where(
                    QuestionAlias.question_uid == q["id"],
                    QuestionAlias.canonical_text == key,
                    QuestionAlias.legacy_question_id == legacy_key,
                )
            )
            if not exists:
                session.add(
                    QuestionAlias(
                        question_uid=q["id"],
                        text=a["text"],
                        canonical_text=key,
                        fingerprint=sha(key),
                        legacy_question_id=legacy_key,
                        first_version=version,
                    )
                )
                session.flush()
        for order, s in enumerate(q["sources"]):
            uid = s["document_uid"]
            doc_id = sha(version + uid)[:32]
            if created:
                if not session.get(SourceDocument, doc_id):
                    session.add(
                        SourceDocument(
                            id=doc_id,
                            path=s["file"],
                            document_uid=uid,
                            content_hash=files.get(uid, {}).get("sha256", ""),
                            version_id=version,
                        )
                    )
                    session.flush()
                session.add(
                    QuestionSource(
                        question_id=q["id"],
                        document_id=doc_id,
                        start_line=s["line"],
                        end_line=s["end"],
                        section_path=s["section"],
                        markdown=s["markdown"],
                        brief=s.get("brief", ""),
                        raw_markdown=s["raw"],
                        missing=s["missing"],
                        kind=s["kind"],
                        content_hash=s["source_content_hash"],
                        verification=s["verification"],
                        position=order,
                        version_id=version,
                        parser_version=s.get("parser_version", PARSER_VERSION),
                        context_fingerprint=s["context_fingerprint"],
                        chunk_content_hash=s["chunk_content_hash"],
                        last_located_version=version
                        if s["verification"] == "current_source"
                        else s.get("last_located_version"),
                        last_indexed_version=s.get("last_indexed_version"),
                        rag_index_status="pending",
                        link_only=not s["markdown"] and s["kind"] == "link",
                        answer_missing=not s["markdown"],
                        unlocated=s["verification"] == "snapshot_only",
                    )
                )
            same_hash = next(
                (
                    c
                    for c in reversed(old_chunks)
                    if c.question_uid == q["id"]
                    and c.source_document_id == uid
                    and c.chunk_content_hash == s["chunk_content_hash"]
                ),
                None,
            )
            prior = same_hash or next(
                (
                    c
                    for c in reversed(old_chunks)
                    if c.question_uid == q["id"] and c.source_document_id == uid
                ),
                None,
            )
            action = (
                "unchanged"
                if prior and prior.chunk_content_hash == s["chunk_content_hash"]
                else "replace"
                if prior
                else "add"
            )
            if not q["active"] or s["verification"] == "snapshot_only":
                action = "deactivate"
            chunk_id = sha(version + q["id"] + uid + str(s["line"]))
            chunk = session.get(RagChunk, chunk_id)
            if not chunk:
                chunk = RagChunk(
                    id=chunk_id,
                    source_document_id=uid,
                    question_uid=q["id"],
                    source_content_hash=s["source_content_hash"],
                    chunk_content_hash=s["chunk_content_hash"],
                    catalog_version=version,
                    last_indexed_version=prior.last_indexed_version if prior else None,
                    rag_index_status="retired" if action == "deactivate" else "pending",
                )
                session.add(chunk)
            else:
                chunk.rag_index_status = (
                    "retired" if action == "deactivate" else "pending"
                )
            delta.append(
                dict(
                    source_document_id=uid,
                    question_uid=q["id"],
                    source_content_hash=s["source_content_hash"],
                    chunk_content_hash=s["chunk_content_hash"],
                    action=action,
                )
            )
    if fault:
        fault("questions_written")
    for n in payload["nodes"]:
        session.add(CatalogNode(**n))
        session.flush()
    session.add_all(QuestionCatalogNode(**e) for e in payload["edges"])
    for position, t in enumerate(payload["topics"]):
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
                position=position,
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
    for f in manifest:
        d = session.get(NoteDocument, f["id"])
        if not d:
            d = NoteDocument(id=f["id"])
            session.add(d)
        values = dict(
            config_key=f["key"],
            path=f["path"],
            aliases=f.get("aliases", []),
            role=f["role"],
            module=f["module"],
            size=f["size"],
            mtime_ns=f["mtime_ns"],
            sha256=f["sha256"],
            content_version=f["content_version"],
            last_parsed_at=now(),
            state="present" if f["exists"] else "missing",
            content_snapshot=f["text"],
        )
        for k, v in values.items():
            setattr(d, k, v)
    if not session.get(CatalogSnapshot, version):
        session.add(
            CatalogSnapshot(
                version_id=version,
                payload=deepcopy(payload),
                manifest=deepcopy(manifest),
                parser_version=PARSER_VERSION,
            )
        )
    session.get(AppSetting, "bank").value = dict(
        version=version, modules=payload["modules"]
    )
    session.add(
        CatalogEvent(
            id="event-" + uuid.uuid4().hex,
            kind="CatalogPublished",
            catalog_version=version,
            created_at=now(),
            status="pending",
            payload=dict(
                operation=operation, chunks=delta, message="题库已更新，AI 索引待重建。"
            ),
        )
    )
    if fault:
        fault("before_commit")
    session.flush()
