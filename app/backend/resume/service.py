"""SQLite-owned notebooks. Model calls never hold a database write transaction."""

import base64
import binascii
import hashlib
import json
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import delete, func, inspect, select
from sqlalchemy.orm import Session

from backend.ai.provider import ProviderError
from backend.catalog.models import Question, QuestionSource, SourceDocument
from backend.catalog.service import columns
from backend.db import writing
from backend.learning.models import LearningProgress
from backend.resume.models import (
    ResumeDirectory,
    ResumeDocument,
    ResumeQuestion,
    ResumeTopic,
)
from backend.resume.prompts import analysis_messages
from backend.resume.retrieval import RetrievalIndex, rank_candidates, source_snapshot
from backend.resume.schemas import MAX_BYTES, PROMPT_VERSION, Analysis

ACTIVE = {"analyzing", "retrieving", "assembling"}


def now():
    return datetime.now(UTC).isoformat()


def uid():
    return uuid.uuid4().hex


def owned(session, model, identity, resume_id=None):
    row = session.get(model, identity)
    if row is None or (resume_id is not None and row.resume_id != resume_id):
        raise HTTPException(404, "当前简历中没有此资源")
    return row


def next_position(session, model, resume_id, field, parent):
    return (
        session.scalar(
            select(func.max(model.position)).where(
                model.resume_id == resume_id, getattr(model, field) == parent
            )
        )
        or 0
    ) + 1


def decode_upload(data):
    if not data.filename.endswith(".md") or data.filename in {".md", "..md"}:
        raise ValueError("只支持文件名以 .md 结尾的 Markdown 文件")
    if any(c in data.filename for c in "/\\:\x00") or any(
        ord(c) < 32 for c in data.filename
    ):
        raise ValueError("文件名不能包含路径、NUL 或控制字符")
    try:
        raw = (
            base64.b64decode(data.content_base64, validate=True)
            if data.content_base64 is not None
            else data.content.encode("utf-8", errors="strict")
        )
    except (ValueError, UnicodeError, binascii.Error):
        raise ValueError("Markdown 编码无效，只支持 UTF-8 / UTF-8 BOM") from None
    if len(raw) > MAX_BYTES:
        raise ValueError("Markdown 文件最大 2 MB")
    try:
        content = raw.decode("utf-8-sig", errors="strict")
    except UnicodeError:
        raise ValueError("Markdown 编码无效，只支持 UTF-8 / UTF-8 BOM") from None
    if not content.strip():
        raise ValueError("Markdown 不能是空文件")
    if "\x00" in content:
        raise ValueError("Markdown 不能包含 NUL 字符")
    return content, hashlib.sha256(raw).hexdigest()


def chunks_for(content, limit):
    lines, batch, size, start = content.splitlines(), [], 0, 1
    for number, line in enumerate(lines, 1):
        cost = len(line) + 16
        if cost > limit:
            raise ValueError("简历单行超过模型输入限制，请换行后重新上传")
        if batch and size + cost > limit:
            yield {"start_line": start, "end_line": number - 1, "lines": batch}
            batch, size, start = [], 0, number
        batch.append({"line": number, "text": line})
        size += cost
    if batch:
        yield {"start_line": start, "end_line": len(lines), "lines": batch}


def validate_evidence(item, lines, start, end):
    if not start <= item.start_line <= item.end_line <= end:
        raise ValueError("模型证据行号超出当前简历范围")
    excerpt = "\n".join(lines[item.start_line - 1 : item.end_line])
    evidence = item.evidence.replace("\r\n", "\n")
    offset = excerpt.find(evidence)
    if offset < 0:
        raise ValueError("模型证据与简历原文不一致")
    if (
        excerpt[:offset].count("\n")
        or evidence.count("\n") != item.end_line - item.start_line
    ):
        raise ValueError("模型证据行号没有精确对应引用原文")


class ResumeService:
    def __init__(self, engine, provider):
        self.engine, self.provider = engine, provider
        self.executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="resume-analysis"
        )
        self.futures = {}
        self.lock = threading.Lock()
        from backend.resume.question_imports import QuestionImports

        self.question_imports = QuestionImports(self)

    def close(self):
        self.executor.shutdown(wait=True)

    def recover(self):
        if not inspect(self.engine).has_table("resume_documents"):
            return
        with writing(self.engine) as session:
            for doc in session.scalars(
                select(ResumeDocument).where(ResumeDocument.status.in_(ACTIVE))
            ):
                doc.status, doc.error, doc.run_token = (
                    "failed",
                    "分析被服务重启中断，原文和上次结果已保留，请重新分析",
                    "",
                )
                doc.updated_at = now()
        self.question_imports.recover()

    def _document_view(self, doc):
        return {
            key: value
            for key, value in columns(doc).items()
            if key not in {"content", "run_token", "excluded_source_ids"}
        }

    def list(self):
        with Session(self.engine) as session:
            return [
                self._document_view(doc)
                for doc in session.scalars(
                    select(ResumeDocument).order_by(
                        ResumeDocument.created_at.desc(), ResumeDocument.id
                    )
                )
            ]

    def get(self, identity, status_only=False):
        with Session(self.engine) as session:
            session.connection().exec_driver_sql("BEGIN")
            doc = owned(session, ResumeDocument, identity)
            result = self._document_view(doc)
            if status_only:
                return result
            questions = [
                columns(q)
                for q in session.scalars(
                    select(ResumeQuestion)
                    .where(ResumeQuestion.resume_id == identity)
                    .order_by(ResumeQuestion.position, ResumeQuestion.id)
                )
            ]
            states = {
                p.question_id: {"viewed": p.viewed, "status": p.status}
                for p in session.scalars(
                    select(LearningProgress).where(
                        LearningProgress.question_id.in_(
                            [
                                q["source_question_id"]
                                for q in questions
                                if q["source_question_id"]
                            ]
                        )
                    )
                )
            }
            for question in questions:
                question["learning_state"] = states.get(
                    question["source_question_id"], {"viewed": False, "status": ""}
                )
            return dict(
                result,
                content=doc.content,
                topics=[
                    columns(t)
                    for t in session.scalars(
                        select(ResumeTopic)
                        .where(ResumeTopic.resume_id == identity)
                        .order_by(ResumeTopic.position)
                    )
                ],
                directories=[
                    columns(d)
                    for d in session.scalars(
                        select(ResumeDirectory)
                        .where(ResumeDirectory.resume_id == identity)
                        .order_by(ResumeDirectory.position, ResumeDirectory.id)
                    )
                ],
                questions=questions,
            )

    def create(self, data):
        content, digest = decode_upload(data)
        identity, stamp = uid(), now()
        with writing(self.engine) as session:
            session.add(
                ResumeDocument(
                    id=identity,
                    display_name=data.filename[:-3],
                    filename=data.filename,
                    content=content,
                    sha256=digest,
                    status="uploaded",
                    error=None,
                    progress=0,
                    created_at=stamp,
                    updated_at=stamp,
                    analysis_version=0,
                    prompt_version=PROMPT_VERSION,
                    provider="",
                    model="",
                    run_token="",
                    warnings=[],
                    excluded_source_ids=[],
                )
            )
        return identity

    def rename(self, identity, name):
        with writing(self.engine) as session:
            doc = owned(session, ResumeDocument, identity)
            doc.display_name, doc.updated_at = name, now()
        return self.get(identity)

    def delete(self, identity):
        with writing(self.engine) as session:
            doc = owned(session, ResumeDocument, identity)
            from backend.knowledge.goals import purge_resume
            purge_resume(session, identity)
            from backend.knowledge.service import purge_resume_scope
            purge_resume_scope(session, identity)
            session.execute(
                delete(ResumeQuestion).where(ResumeQuestion.resume_id == identity)
            )
            # All nodes in a tree disappear in one statement; no dangling parent.
            session.execute(
                delete(ResumeDirectory).where(ResumeDirectory.resume_id == identity)
            )
            session.execute(
                delete(ResumeTopic).where(ResumeTopic.resume_id == identity)
            )
            session.delete(doc)
        return {"ok": True}

    def start(self, identity):
        with self.lock:
            token = uid()
            with writing(self.engine) as session:
                doc = owned(session, ResumeDocument, identity)
                if doc.source_kind == "questions":
                    raise ValueError("这是一份题目笔记，请通过上传简历题继续导入")
                if doc.status in ACTIVE:
                    raise HTTPException(409, "这份简历正在分析，请等待当前任务完成")
                doc.updated_at = now()
                if not self.provider.configured:
                    doc.status, doc.error, doc.progress = (
                        "needs_ai_config",
                        "模型未配置，请设置后端 LLM_API_KEY、LLM_BASE_URL 和 LLM_MODEL，再重新分析",
                        0,
                    )
                    return self._document_view(doc)
                doc.status, doc.error, doc.progress, doc.run_token = (
                    "analyzing",
                    None,
                    5,
                    token,
                )
            try:
                self.futures[identity] = self.executor.submit(
                    self._analyze, identity, token
                )
            except RuntimeError:
                self._fail(identity, token, "后台分析未能启动，请重新分析")
        return self.get(identity, status_only=True)

    def _phase(self, identity, token, status, progress):
        with writing(self.engine) as session:
            doc = session.get(ResumeDocument, identity)
            if doc is None or doc.run_token != token:
                raise HTTPException(409, "分析任务已取消")
            doc.status, doc.progress, doc.updated_at = status, progress, now()

    def _fail(self, identity, token, message):
        with writing(self.engine) as session:
            doc = session.get(ResumeDocument, identity)
            if doc is not None and doc.run_token == token:
                doc.status, doc.error, doc.updated_at = "failed", message, now()

    def _analyze(self, identity, token):
        try:
            with Session(self.engine) as session:
                content = owned(session, ResumeDocument, identity).content
            lines, projects, topics = content.splitlines(), {}, []
            limit = getattr(
                getattr(self.provider, "settings", None), "max_input_chars", 24000
            )
            for chunk in chunks_for(content, limit):
                raw = self.provider.generate_json(
                    analysis_messages(chunk, list(projects))
                )
                try:
                    result = Analysis.model_validate_json(raw)
                except ValueError:
                    raise ValueError(
                        "模型分析结果不符合 resume-analysis-v1，主题、枚举或置信度无效"
                    ) from None
                for item in [*result.projects, *result.topics]:
                    validate_evidence(
                        item, lines, chunk["start_line"], chunk["end_line"]
                    )
                for project in result.projects:
                    if project.name not in project.evidence:
                        raise ValueError("模型项目名称没有简历原文依据")
                    projects[project.name] = project
                topics.extend(result.topics)
                if len(topics) > 500 or len(projects) > 100:
                    raise ValueError("模型识别主题过多，请简化简历后重试")
            if any(t.project_name and t.project_name not in projects for t in topics):
                raise ValueError("模型引用了简历中不存在的项目")
            topics = list(
                {(t.name, t.project_name, t.relation): t for t in topics}.values()
            )
            if not topics:
                raise ValueError("模型未识别到有效主题，请检查简历内容后重新分析")
            self._phase(identity, token, "retrieving", 40)
            with Session(self.engine) as session:
                session.connection().exec_driver_sql("BEGIN")
                index = RetrievalIndex(session)
            matches, warnings = {}, []
            for position, topic in enumerate(topics):
                candidates = index.candidates(topic)
                if candidates:
                    selections, warning = rank_candidates(
                        self.provider, topic, candidates
                    )
                    if warning:
                        warnings.append(warning)
                    for candidate, reason, confidence, method in selections:
                        prior = matches.get(candidate["question_id"])
                        if prior is None or confidence > prior["confidence"]:
                            matches[candidate["question_id"]] = {
                                "candidate": candidate,
                                "topic": position,
                                "reason": reason,
                                "confidence": confidence,
                                "method": method,
                            }
                self._phase(
                    identity,
                    token,
                    "retrieving",
                    40 + int((position + 1) / max(1, len(topics)) * 40),
                )
            self._phase(identity, token, "assembling", 90)
            self._publish(identity, token, topics, matches, sorted(set(warnings)))
        except HTTPException:
            return
        except ValueError as error:
            # Only our fixed validation messages, never raw model output/upstream errors.
            self._fail(
                identity,
                token,
                str(error)
                if not isinstance(error, ProviderError)
                else "模型服务不可用，请检查后端配置或稍后重新分析",
            )
        except Exception:  # noqa: BLE001 - background jobs persist a redacted failure
            self._fail(
                identity, token, "简历分析失败，原文及上次成功结果已保留，请重新分析"
            )

    def _publish(self, identity, token, topics, matches, warnings):
        with writing(self.engine) as session:
            doc = owned(session, ResumeDocument, identity)
            if doc.run_token != token:
                return
            directories = list(
                session.scalars(
                    select(ResumeDirectory).where(ResumeDirectory.resume_id == identity)
                )
            )
            keyed = {d.generation_key: d for d in directories if d.generation_key}
            stamp = now()

            def path_directory(path):
                parent = None
                for depth, name in enumerate(path):
                    key = hashlib.sha256(
                        json.dumps(path[: depth + 1], ensure_ascii=False).encode()
                    ).hexdigest()
                    node = keyed.get(key)
                    if node is None:
                        node = ResumeDirectory(
                            id=uid(),
                            resume_id=identity,
                            parent_id=parent,
                            name=name,
                            position=next_position(
                                session, ResumeDirectory, identity, "parent_id", parent
                            ),
                            origin="generated",
                            generation_key=key,
                            created_at=stamp,
                            updated_at=stamp,
                        )
                        session.add(node)
                        session.flush()
                        keyed[key] = node
                    parent = node.id
                return parent

            topic_dirs = {}
            for position, topic in enumerate(topics):
                path = (
                    ["项目问题", topic.project_name, topic.name]
                    if topic.project_name
                    else ["通用基础", topic.name]
                )
                topic_dirs[position] = path_directory(path)
            existing = {
                q.source_question_id: q
                for q in session.scalars(
                    select(ResumeQuestion).where(
                        ResumeQuestion.resume_id == identity,
                        ResumeQuestion.origin == "knowledge_base",
                    )
                )
            }
            retained_unmatched = False
            for source_id, question in existing.items():
                if (
                    source_id not in matches
                    and not question.user_modified
                    and not question.user_organized
                ):
                    if warnings:
                        # A degraded rerank is not evidence that old matches vanished.
                        retained_unmatched = True
                        continue
                    session.delete(question)
            if retained_unmatched:
                warnings = [*warnings, "本次重排降级，已保留上次尚未确认失效的题目"]
            for source_id, match in matches.items():
                if source_id in doc.excluded_source_ids:
                    continue
                question = existing.get(source_id)
                if question is not None and question.user_modified:
                    continue
                candidate = match["candidate"]
                source = session.get(QuestionSource, candidate["source"]["source_id"])
                original = session.get(Question, source_id)
                if (
                    source is None
                    or original is None
                    or not original.active
                    or source.question_id != source_id
                    or source.version_id != original.version_id
                    or source.content_hash != candidate["source"]["content_hash"]
                ):
                    raise ValueError("分析期间题库来源已变化，请重新分析以获取当前原文")
                document = session.get(SourceDocument, source.document_id)
                directory = topic_dirs[match["topic"]]
                if question is None:
                    question = ResumeQuestion(
                        id=uid(),
                        resume_id=identity,
                        directory_id=directory,
                        source_question_id=source_id,
                        origin="knowledge_base",
                        position=next_position(
                            session, ResumeQuestion, identity, "directory_id", directory
                        ),
                        user_modified=False,
                        user_organized=False,
                        created_at=stamp,
                    )
                    session.add(question)
                elif not question.user_organized:
                    question.directory_id = directory
                question.title = question.source_title_snapshot = original.title
                question.answer = question.source_answer_snapshot = source.markdown
                question.source_metadata_snapshot = source_snapshot(
                    original, source, document
                )
                question.match_reason, question.confidence, question.match_method = (
                    match["reason"],
                    match["confidence"],
                    match["method"],
                )
                topic = topics[match["topic"]]
                question.resume_evidence = {
                    "topic": topic.name,
                    "project_name": topic.project_name,
                    "relation": topic.relation,
                    "evidence": topic.evidence,
                    "start_line": topic.start_line,
                    "end_line": topic.end_line,
                }
                question.updated_at = stamp
                session.flush()
            session.execute(
                delete(ResumeTopic).where(ResumeTopic.resume_id == identity)
            )
            for position, topic in enumerate(topics):
                session.add(
                    ResumeTopic(
                        id=uid(),
                        resume_id=identity,
                        topic_name=topic.name,
                        topic_type=topic.type,
                        project_name=topic.project_name,
                        relation=topic.relation,
                        evidence=topic.evidence,
                        start_line=topic.start_line,
                        end_line=topic.end_line,
                        search_terms=topic.search_terms,
                        confidence=topic.confidence,
                        position=position,
                    )
                )
            doc.status, doc.error, doc.progress, doc.updated_at = (
                "completed",
                None,
                100,
                stamp,
            )
            doc.analysis_version += 1
            doc.prompt_version, doc.provider, doc.model = (
                PROMPT_VERSION,
                self.provider.name,
                self.provider.model,
            )
            doc.warnings = warnings

    def _parent(self, session, resume_id, identity):
        if identity is not None:
            return owned(session, ResumeDirectory, identity, resume_id)

    def create_directory(self, resume_id, data):
        with writing(self.engine) as session:
            owned(session, ResumeDocument, resume_id)
            self._parent(session, resume_id, data.parent_id)
            session.add(
                ResumeDirectory(
                    id=uid(),
                    resume_id=resume_id,
                    parent_id=data.parent_id,
                    name=data.name,
                    position=next_position(
                        session, ResumeDirectory, resume_id, "parent_id", data.parent_id
                    ),
                    origin="user",
                    generation_key=None,
                    created_at=now(),
                    updated_at=now(),
                )
            )
        return self.get(resume_id)

    def edit_directory(self, identity, data):
        with writing(self.engine) as session:
            directory = owned(session, ResumeDirectory, identity, data.resume_id)
            if "parent_id" in data.model_fields_set:
                parent, seen = data.parent_id, {identity}
                while parent is not None:
                    if parent in seen:
                        raise ValueError("目录移动会形成循环")
                    seen.add(parent)
                    parent = owned(
                        session, ResumeDirectory, parent, data.resume_id
                    ).parent_id
                directory.parent_id = data.parent_id
                directory.position = next_position(
                    session,
                    ResumeDirectory,
                    data.resume_id,
                    "parent_id",
                    data.parent_id,
                )
            if data.name is not None:
                directory.name = data.name
            directory.origin, directory.updated_at = "user", now()
        return self.get(data.resume_id)

    def delete_directory(self, identity, resume_id, strategy):
        with writing(self.engine) as session:
            directory = owned(session, ResumeDirectory, identity, resume_id)
            children = list(
                session.scalars(
                    select(ResumeDirectory).where(
                        ResumeDirectory.resume_id == resume_id,
                        ResumeDirectory.parent_id == identity,
                    )
                )
            )
            questions = list(
                session.scalars(
                    select(ResumeQuestion).where(
                        ResumeQuestion.resume_id == resume_id,
                        ResumeQuestion.directory_id == identity,
                    )
                )
            )
            if (children or questions) and strategy != "move_to_parent":
                raise HTTPException(
                    409, "目录非空，请显式选择 move_to_parent 将内容移到上级"
                )
            parent = directory.parent_id
            ordinal = next_position(
                session, ResumeDirectory, resume_id, "parent_id", parent
            )
            for offset, child in enumerate(
                sorted(children, key=lambda d: (d.position, d.id))
            ):
                child.parent_id, child.position, child.origin, child.updated_at = (
                    parent,
                    ordinal + offset,
                    "user",
                    now(),
                )
            ordinal = next_position(
                session, ResumeQuestion, resume_id, "directory_id", parent
            )
            for offset, question in enumerate(
                sorted(questions, key=lambda q: (q.position, q.id))
            ):
                (
                    question.directory_id,
                    question.position,
                    question.user_organized,
                    question.updated_at,
                ) = parent, ordinal + offset, True, now()
            session.flush()
            session.delete(directory)
        return self.get(resume_id)

    def create_question(self, resume_id, data):
        with writing(self.engine) as session:
            owned(session, ResumeDocument, resume_id)
            self._parent(session, resume_id, data.directory_id)
            session.add(
                ResumeQuestion(
                    id=uid(),
                    resume_id=resume_id,
                    directory_id=data.directory_id,
                    source_question_id=None,
                    origin="user",
                    source_title_snapshot="",
                    source_answer_snapshot="",
                    source_metadata_snapshot={},
                    title=data.title,
                    answer=data.answer,
                    match_reason="",
                    resume_evidence={},
                    confidence=1.0,
                    match_method="user",
                    position=next_position(
                        session,
                        ResumeQuestion,
                        resume_id,
                        "directory_id",
                        data.directory_id,
                    ),
                    user_modified=True,
                    user_organized=True,
                    created_at=now(),
                    updated_at=now(),
                )
            )
        return self.get(resume_id)

    def edit_question(self, identity, data):
        with writing(self.engine) as session:
            question = owned(session, ResumeQuestion, identity, data.resume_id)
            if "directory_id" in data.model_fields_set:
                self._parent(session, data.resume_id, data.directory_id)
                question.directory_id, question.user_organized = data.directory_id, True
                question.position = next_position(
                    session,
                    ResumeQuestion,
                    data.resume_id,
                    "directory_id",
                    data.directory_id,
                )
            for key in ("title", "answer"):
                if key in data.model_fields_set:
                    setattr(question, key, getattr(data, key))
                    question.user_modified = True
            question.updated_at = now()
        return self.get(data.resume_id)

    def delete_question(self, identity, resume_id):
        with writing(self.engine) as session:
            question = owned(session, ResumeQuestion, identity, resume_id)
            if question.source_question_id:
                doc = owned(session, ResumeDocument, resume_id)
                doc.excluded_source_ids = sorted(
                    set(doc.excluded_source_ids + [question.source_question_id])
                )
            session.delete(question)
        return self.get(resume_id)

    def restore(self, identity, resume_id):
        with writing(self.engine) as session:
            question = owned(session, ResumeQuestion, identity, resume_id)
            if question.origin not in {"knowledge_base", "uploaded"}:
                raise ValueError("自定义题目没有来源快照")
            question.title, question.answer = (
                question.source_title_snapshot,
                question.source_answer_snapshot,
            )
            question.user_modified, question.updated_at = False, now()
        return self.get(resume_id)

    def reorder(self, resume_id, data, directories=False):
        model, field = (
            (ResumeDirectory, "parent_id")
            if directories
            else (ResumeQuestion, "directory_id")
        )
        with writing(self.engine) as session:
            owned(session, ResumeDocument, resume_id)
            self._parent(session, resume_id, data.parent_id)
            rows = list(
                session.scalars(
                    select(model).where(
                        model.resume_id == resume_id,
                        getattr(model, field) == data.parent_id,
                    )
                )
            )
            if len(data.ids) != len(set(data.ids)) or set(data.ids) != {
                r.id for r in rows
            }:
                raise ValueError("排序必须恰好包含当前简历同级的全部资源 ID")
            lookup = {r.id: r for r in rows}
            for position, identity in enumerate(data.ids):
                row = lookup[identity]
                row.position, row.updated_at = position, now()
                if directories:
                    row.origin = "user"
                else:
                    row.user_organized = True
        return self.get(resume_id)
