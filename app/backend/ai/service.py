"""Persistent review drafts; publication delegates to the existing catalog transaction."""

import base64
import os
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from difflib import SequenceMatcher, unified_diff
from functools import lru_cache

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.ai.markdown import (
    GENERATABLE,
    LINK,
    ROOTS,
    MarkdownDocument,
    normalized_url,
    verify,
)
from backend.ai.models import ImportDecision, ImportDocument, ImportItem, ImportRun
from backend.ai.provider import OpenAICompatibleProvider, ProviderError
from backend.ai.schemas import PROMPT_VERSION, Item
from backend.db import writing
from backend.sync.config import sha
from backend.sync.identity import canonical, document_uid, enrich_question
from backend.sync.models import (
    CatalogSnapshot,
    NoteDocument,
    QuestionAlias,
    SyncChange,
    SyncRun,
)
from backend.sync.payload import rebuild, statistics, validate
from backend.sync.repository import (
    apply_catalog,
    current_version,
    ensure_baseline,
    export_catalog,
    now,
    sqlite_backup,
    with_aliases,
)
from backend.sync.service import SyncConflict, alive

MAX_BYTES = 2_000_000
EDITABLE = set(Item.model_fields) - {
    "local_id",
    "confidence",
    "warnings",
    "field_sources",
    "needs_review",
}
LOCKED = {"parsing", "publishing", "published", "cancelled"}


class AlgorithmIdentityConflict(ValueError):
    """Attach an identity conflict to its draft, rather than every accepted item."""

    def __init__(self, item_id, title, selected_uid, current_uid):
        self.item_id = item_id
        super().__init__(
            f"算法 URL 与稳定身份冲突：「{title}」选择了 {selected_uid}，"
            f"原题 URL 当前绑定 {current_uid}；请重新选择重复题身份"
        )


def preferred_url_candidates(candidates):
    exact = [candidate for candidate in candidates if candidate["exact_url"]]
    active = [candidate for candidate in exact if candidate.get("active", True)]
    return active or exact


@lru_cache(maxsize=200_000)
def title_ratio(left, right):
    """Memoised title similarity.

    Scoring 174 drafts against 1250 questions costs ~435 000 SequenceMatcher
    calls per request; the draft titles rarely change, so caching the pairwise
    ratios keeps repeat reviews in the millisecond range.
    """

    return SequenceMatcher(None, left, right).ratio()


def bigrams(text):
    return {text[index : index + 2] for index in range(max(0, len(text) - 1))}


def leading_number(title):
    """Return the ``1234`` of ``1234. 标题`` so batch review can match problems."""
    match = re.match(r"(\d+)", title.strip())
    return match.group(1) if match else ""


def unbeaded(title):
    """Drop the leading problem number so ``987. X`` matches a legacy ``X``."""
    return re.sub(r"^\s*\d+[.、:：]?\s*", "", title)


class CatalogIndex:
    """Inverted index over the catalog, used to pre-filter duplicate candidates.

    ``_candidates`` used to compare every draft against every question. With a
    real bank (1250 questions) that is the dominant cost of the review screen.
    Character bigrams narrow the pool to the questions that can plausibly reach
    the 0.72 similarity threshold; the exact rules still decide the outcome.
    """

    # A draft title shares at least this fraction of its bigrams with a match.
    OVERLAP = 0.34

    def __init__(self, questions):
        self.size = len(questions)
        self.names = []
        self.urls, self.titles, self.grams = {}, {}, {}
        self.locations, self.projects = {}, {}
        for position, question in enumerate(questions):
            names = []
            for name in [
                question["q"],
                *[a["text"] for a in question.get("aliases", [])],
            ]:
                text = canonical(name)
                if not text:
                    continue
                names.append((text, bigrams(text)))
                self.titles.setdefault(text, set()).add(position)
                for gram in bigrams(text):
                    self.grams.setdefault(gram, set()).add(position)
            self.names.append(names)
            url = question_url(question)
            if url:
                self.urls.setdefault(url, set()).add(position)
            for source in question.get("sources", []):
                self.locations.setdefault(
                    (source.get("document_uid", ""), source.get("line")), set()
                ).add(position)
            project = question.get("details", {}).get("project_name", "")
            if project:
                self.projects.setdefault(project, set()).add(position)

    def pool(self, title, url, document_id, line, project):
        """Positions that may match ``title``; tiny catalogs stay exhaustive."""
        text = canonical(title)
        if self.size <= 200 or len(text) <= 3:
            return range(self.size)
        hits = set()
        if url:
            hits |= self.urls.get(url, set())
        hits |= self.titles.get(text, set())
        hits |= self.locations.get((document_id, line), set())
        if project:
            hits |= self.projects.get(project, set())
        grams = bigrams(text)
        nearby = set()
        for gram in grams:
            nearby |= self.grams.get(gram, set())
        needed = max(2, int(len(grams) * self.OVERLAP))
        for position in nearby:
            for name, name_grams in self.names[position]:
                if len(grams & name_grams) >= needed:
                    hits.add(position)
                    break
        return sorted(hits)


def question_url(question):
    value = normalized_url(question.get("details", {}).get("problem_url", ""))
    if value:
        return value
    # Existing algorithm questions predate the structured fields migration.
    if question.get("c") == "algo":
        for source in question["sources"]:
            for title, url in LINK.findall(source["raw"]):
                if canonical(title) == canonical(question["q"]) and "/problems/" in url:
                    return normalized_url(url)
    return ""


class ImportService:
    def __init__(self, engine, sync, provider=None):
        self.engine, self.sync = engine, sync
        self.provider = provider or OpenAICompatibleProvider()
        self.executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="ai-import"
        )
        self.futures, self.fault = {}, None
        self._catalog_key, self._catalog = None, None
        self._index = None

    def close(self):
        self.executor.shutdown(wait=True, cancel_futures=False)

    def _run(self, session, identity, editable=False, revision=None):
        run = session.get(ImportRun, identity)
        if not run:
            raise ValueError("导入任务不存在")
        if run.status == "parsing" and not alive(run.owner_pid):
            run.status, run.error = "failed", "解析进程已退出，可重试解析"
        if editable and run.status in LOCKED:
            raise SyncConflict("当前任务不接受修改")
        if revision is not None and run.revision != revision:
            raise SyncConflict("草稿已更新，请刷新后重新操作")
        return run

    def _items(self, session, identity):
        return list(
            session.scalars(
                select(ImportItem)
                .where(ImportItem.run_id == identity)
                .order_by(ImportItem.position)
            )
        )

    def documents(self):
        entries = self.sync.settings.entries()
        with Session(self.engine) as session:
            return dict(
                registered=[dict(key=e["key"], name=e["path"]) for e in entries],
                uploaded=[
                    dict(id=d.id, name=d.name)
                    for d in session.scalars(select(ImportDocument))
                ],
            )

    def _registered(self, key):
        entry = next((e for e in self.sync.settings.entries() if e["key"] == key), None)
        if not entry:
            raise ValueError("Markdown 未登记，请从文档列表选择")
        path = self.sync.settings.safe_path(entry["path"])
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            raise ValueError("文档不存在或超过 2 MB")
        content = path.read_bytes()
        if len(content) > MAX_BYTES:
            raise ValueError("文档超过 2 MB")
        self.sync.settings.safe_path(entry["path"])
        return entry, content

    def create(self, request, reuse_content=True):
        if request.registered_key:
            if (
                request.content is not None
                or request.content_base64 is not None
                or request.filename
            ):
                raise ValueError("登记文档与上传内容不能同时指定")
            entry, content = self._registered(request.registered_key)
            filename, key = entry["path"], entry["key"]
        else:
            filename, key = request.filename or "", None
            if (
                not filename.lower().endswith(".md")
                or any(c in filename for c in ("/", "\\", ":", "\x00"))
                or filename in (".", "..")
                or len(filename) > 240
            ):
                raise ValueError("只接受不含路径的 .md 文件名")
            if (request.content is None) == (request.content_base64 is None):
                raise ValueError("请提交一份 Markdown 内容")
            try:
                content = (
                    base64.b64decode(request.content_base64, validate=True)
                    if request.content_base64 is not None
                    else request.content.encode("utf-8")
                )
            except ValueError:
                raise ValueError("上传内容编码无效") from None
        if not 0 < len(content) <= MAX_BYTES:
            raise ValueError("Markdown 必须为非空文件且不超过 2 MB")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("Markdown 必须使用 UTF-8 编码") from None
        if "\x00" in text:
            raise ValueError("Markdown 不允许包含 NUL 字节")
        digest = sha(content)
        with writing(self.engine) as session:
            base = current_version(session)
            if not session.get(CatalogSnapshot, base):
                ensure_baseline(
                    session, self.sync.settings, self.sync.settings.read_manifest()
                )
            document = (
                session.get(ImportDocument, request.document_id)
                if request.document_id
                else None
            )
            if request.document_id and not document:
                raise ValueError("稳定文档 ID 不存在")
            if document and document.registered_key != key:
                raise ValueError("文档来源类型与稳定 ID 不符")
            if not document and key:
                document = session.scalar(
                    select(ImportDocument).where(ImportDocument.registered_key == key)
                )
            if not document and reuse_content:
                old = session.scalar(
                    select(ImportRun)
                    .where(ImportRun.sha256 == digest)
                    .order_by(ImportRun.created_at.desc())
                )
                if old and old.registered_key == key:
                    document = session.get(ImportDocument, old.document_id)
            if not document:
                registered = (
                    session.scalar(
                        select(NoteDocument).where(NoteDocument.config_key == key)
                    )
                    if key
                    else None
                )
                document = ImportDocument(
                    id=registered.id
                    if registered
                    else document_uid(filename)
                    if key
                    else "doc-" + uuid.uuid4().hex,
                    name=filename,
                    registered_key=key,
                    created_at=now(),
                )
                session.add(document)
                session.flush()
            run = ImportRun(
                id="import-" + uuid.uuid4().hex,
                document_id=document.id,
                status="parsed",
                revision=0,
                base_version=base,
                sha256=digest,
                filename=filename,
                registered_key=key,
                content=text,
                original_bytes=content,
                allow_generation=request.allow_generation,
                provider=self.provider.name,
                model=self.provider.model,
                prompt_version=PROMPT_VERSION,
                created_at=now(),
                summary={"message": "来源已保存，等待解析"},
                progress=0,
            )
            session.add(run)
            session.flush()
            return self._data(session, run)

    def start_parse(self, identity):
        if not self.provider.configured:
            raise ProviderError("模型未配置，请先配置后端环境变量")
        with writing(self.engine) as session:
            run = self._run(session, identity)
            if run.status == "parsing":
                return dict(id=run.id, status=run.status)
            if run.status not in ("parsed", "failed") or self._items(session, identity):
                raise SyncConflict("草稿已有审核内容，不能覆盖；请新建导入任务")
            run.status, run.error, run.owner_pid = "parsing", None, os.getpid()
            run.revision += 1
        self.futures[identity] = self.executor.submit(self._parse, identity)
        return dict(id=identity, status="parsing")

    def _parse(self, identity):
        try:
            with Session(self.engine) as session:
                run = self._run(session, identity)
                document = MarkdownDocument(run.content)
                generation = run.allow_generation
            limit = getattr(
                getattr(self.provider, "settings", None), "max_input_chars", 24000
            )
            chunks = document.chunks(limit)
            raw = []
            for n, chunk in enumerate(chunks):
                with writing(self.engine) as session:
                    run = self._run(session, identity)
                    if run.status == "cancelled":
                        return
                    run.progress = int(n / len(chunks) * 90)
                values = self.provider.analyze_chunks([chunk], generation)
                # Fake providers pass through the same strict schema as network responses.
                for value in values:
                    value = Item.model_validate(value).model_dump()
                    if (
                        not chunk["start"]
                        <= value["source_start_line"]
                        <= value["source_end_line"]
                        <= chunk["end"]
                    ):
                        value["warnings"].append("模型来源超出当前块边界")
                    raw.append(value)
            # Structured table extraction is authoritative. Only classification suggestions can override it.
            seeds = {s["local_id"]: deepcopy(s) for s in document.seeds}
            non_table = []
            table_lines = {s["source_start_line"] for s in document.seeds}
            for value in raw:
                seed = seeds.get(value["local_id"])
                if seed:
                    for field in ("directory_paths", "module"):
                        if value[field]:
                            seed[field] = value[field]
                elif not any(
                    value["source_start_line"] <= line <= value["source_end_line"]
                    for line in table_lines
                ):
                    non_table.append(value)
            values = sorted(
                [*seeds.values(), *non_table], key=lambda v: v["source_start_line"]
            )
            seen = set()
            with writing(self.engine) as session:
                run = self._run(session, identity)
                if run.status == "cancelled":
                    return
                for n, value in enumerate(values):
                    stable = (value["local_id"], value["source_start_line"])
                    if stable in seen:
                        continue
                    seen.add(stable)
                    # Reject model assertions of user edits.
                    value["field_sources"] = {}
                    for code in value["codes"]:
                        if code["source"] == "user_edited":
                            code["source"] = "ai_generated"
                    data = verify(value, document, generation)
                    session.add(
                        ImportItem(
                            id="item-" + sha(identity + str(n))[:24],
                            run_id=identity,
                            position=n,
                            data=data,
                            status="pending",
                            resolution={},
                        )
                    )
                run.status, run.progress, run.parsed_at = "reviewing", 100, now()
                run.revision += 1
                session.flush()
                self._refresh(session, run)
        except Exception:
            # Never persist arbitrary exceptions, model output, HTTP bodies or credentials.
            with writing(self.engine) as session:
                run = session.get(ImportRun, identity)
                if run and run.status != "cancelled":
                    run.status, run.error = (
                        "failed",
                        "解析失败：模型连接、JSON Schema 或输入边界校验失败；可检查配置后重试",
                    )
                    run.progress, run.revision = 100, run.revision + 1

    def _candidates(self, item, questions, run, index=None):
        data, result = item.data, []
        index = index or CatalogIndex(questions)
        url = normalized_url(data["problem_url"]) if data["type"] == "algorithm" else ""
        title = canonical(data["title"])
        body = (data["scenario"] + data["answer"] + data["approach"])[:1500]
        for position in index.pool(
            data["title"],
            url,
            run.document_id,
            data["source_start_line"],
            data["project_name"],
        ):
            q = questions[position]
            other = q.get("details", {})
            exact_url = bool(url and url == question_url(q))
            names = [text for text, _ in index.names[position] if text] or [
                canonical(q["q"])
            ]
            score = max(
                (title_ratio(title, name) for name in names),
                default=0,
            )
            location = any(
                s["document_uid"] == run.document_id
                and s["line"] == data["source_start_line"]
                for s in q["sources"]
            )
            project_match = bool(
                data["project_name"]
                and data["project_name"] == other.get("project_name")
            )
            prior_body = (
                other.get("scenario", "")
                + other.get("answer", "")
                + other.get("approach", "")
            )[:1500]
            # Body similarity only feeds ``project_match``; a 1500 character
            # SequenceMatcher per pair would dominate the request.
            content_score = (
                SequenceMatcher(None, body, prior_body).ratio()
                if project_match and body and prior_body
                else 0
            )
            if (
                exact_url
                or score >= 0.72
                or location
                or project_match
                and content_score >= 0.55
            ):
                result.append(
                    dict(
                        question_uid=q["id"],
                        title=q["q"],
                        score=round(score, 3),
                        exact_url=exact_url,
                        same_document_location=location,
                        project_name=other.get("project_name", ""),
                        project_match=project_match,
                        content_similarity=round(content_score, 3),
                        active=q.get("active", True),
                    )
                )
        return sorted(
            result,
            key=lambda c: (
                not c["exact_url"],
                not c["same_document_location"],
                -c["score"],
            ),
        )[:20]

    def _all_candidates(self, session, item, questions, run, index=None):
        result = self._candidates(item, questions, run, index)
        if item.data["type"] != "algorithm":
            for other in self._items(session, run.id):
                if (
                    other.position < item.position
                    and other.status != "excluded"
                    and canonical(other.data["title"]) == canonical(item.data["title"])
                ):
                    result.append(
                        dict(
                            question_uid="draft:" + other.id,
                            title=other.data["title"] + "（当前草稿）",
                            score=1.0,
                            exact_url=False,
                            same_document_location=False,
                        )
                    )
        return result

    def _catalog_for(self, session):
        """Catalog questions plus the duplicate-candidate index, cached by version."""
        key = (
            current_version(session),
            session.scalar(select(func.max(QuestionAlias.id))),
        )
        if self._catalog_key != key:
            self._catalog = export_catalog(session)["questions"]
            self._catalog_key = key
            self._index = None
        if self._index is None:
            self._index = CatalogIndex(self._catalog)
        return self._catalog, self._index

    def warm(self):
        """Build the candidate index once so the first review request is fast."""
        try:
            with Session(self.engine) as session:
                self._catalog_for(session)
        except Exception:
            # Warming is an optimisation; a failed warm must not affect startup.
            pass

    def _view_items(self, session, run):
        questions, index = self._catalog_for(session)
        items, result = self._items(session, run.id), []
        normalized = {
            item.id: (
                canonical(item.data["title"]),
                normalized_url(item.data["problem_url"]),
            )
            for item in items
        }
        for item in items:
            candidates = self._all_candidates(session, item, questions, run, index)
            data = item.data
            blockers = list(data.get("issues", []))
            if item.status == "pending":
                blockers.append("尚未接受或排除")
            if item.status != "excluded":
                if not data["title"].strip():
                    blockers.append("题干为空")
                if (
                    candidates
                    and not item.resolution
                    and len(preferred_url_candidates(candidates)) != 1
                ):
                    blockers.append("重复候选需要人工决定")
                if item.resolution.get("question_uid", "") and item.resolution[
                    "question_uid"
                ].startswith("draft:"):
                    target = session.get(
                        ImportItem, item.resolution["question_uid"][6:]
                    )
                    if (
                        not target
                        or target.run_id != run.id
                        or target.status != "accepted"
                    ):
                        blockers.append("合并目标草稿必须先接受")
                generated = any(
                    data["field_sources"].get(f) == "ai_generated" for f in GENERATABLE
                ) or any(c["source"] == "ai_generated" for c in data["codes"])
                if generated and not item.generated_confirmed:
                    blockers.append("AI 生成内容未经确认")
                if data["warnings"] and not item.warnings_confirmed:
                    blockers.append("警告未经核对")
                if "模型来源超出当前块边界" in data["warnings"]:
                    blockers.append("模型跨块来源需要重新定位")
            else:
                blockers = []
            duplicates = [
                other.id
                for other in items
                if other.id != item.id
                and (
                    (
                        data["type"] == "algorithm"
                        and normalized[item.id][1]
                        and normalized[item.id][1] == normalized[other.id][1]
                    )
                    or normalized[item.id][0] == normalized[other.id][0]
                )
            ]
            result.append(
                dict(
                    id=item.id,
                    data=data,
                    status=item.status,
                    resolution=item.resolution,
                    generated_confirmed=item.generated_confirmed,
                    warnings_confirmed=item.warnings_confirmed,
                    candidates=candidates,
                    draft_duplicates=duplicates,
                    blockers=list(dict.fromkeys(blockers)),
                )
            )
        return result

    def _refresh(self, session, run, deep=False):
        """Recompute blockers and summary for the draft.

        ``deep`` runs the full catalog plan to prove the draft can be published.
        Regular editing skips it: the plan costs seconds and only publication
        needs it, so saving a decision stays fast. ``plan_checked`` in the
        summary tells the client whether the flag was proven.
        """
        items = self._view_items(session, run)
        accepted = [i for i in items if i["status"] == "accepted"]
        can = bool(accepted) and not any(i["blockers"] for i in items)
        plan_error = ""
        if deep and can and run.status in ("parsed", "reviewing", "ready"):
            try:
                payload, manifest, _, _ = self._preview(session, run, items)
                validate(payload, manifest)
            except ValueError as error:
                plan_error = str(error)
                can = False
                affected_item = getattr(error, "item_id", None)
                for item in accepted:
                    if affected_item is None or item["id"] == affected_item:
                        item["blockers"].append(plan_error)
        run.summary = dict(
            total=len(items),
            accepted=len(accepted),
            excluded=sum(i["status"] == "excluded" for i in items),
            blocking=sum(bool(i["blockers"]) for i in items),
            can_publish=can,
            plan_checked=deep,
            plan_error=plan_error,
            # Last batch outcome, so the client can explain partial success.
            batch=(run.summary or {}).get("batch"),
            message="解析完成，未识别出可导入题目"
            if not items and run.progress == 100
            else "",
        )
        if run.status in ("parsed", "reviewing", "ready") and items:
            run.status = "ready" if can else "reviewing"
        return items

    def _data(self, session, run):
        return {
            k: getattr(run, k)
            for k in (
                "id",
                "document_id",
                "status",
                "revision",
                "base_version",
                "target_version",
                "sha256",
                "filename",
                "registered_key",
                "allow_generation",
                "provider",
                "model",
                "prompt_version",
                "created_at",
                "parsed_at",
                "error",
                "progress",
                "summary",
            )
        }

    def _preview_report(self, session, run, items):
        try:
            payload, _, _, changes = self._preview(session, run, items)
        except ValueError:
            return None
        old = session.get(CatalogSnapshot, run.base_version).payload
        before = {q["id"]: q for q in old["questions"]}
        return dict(
            new_questions=sum(q["id"] not in before for q in payload["questions"]),
            questions=len([q for q in payload["questions"] if q["active"]]),
            modified_questions=len({c["uid"] for c in changes if c["before"]}),
            question_changes=[
                dict(
                    question_uid=c["uid"],
                    title=c["after"]["q"],
                    action="更新" if c["before"] else "新增",
                    before=c["before"].get("details", {}),
                    after=c["after"].get("details", {}),
                )
                for c in changes
            ],
            directories_renamed=[
                dict(id=n["id"], before=prior["name"], after=n["name"])
                for n in payload["nodes"]
                for prior in old["nodes"]
                if n["id"] == prior["id"] and n["name"] != prior["name"]
            ],
            directories_added=[
                n
                for n in payload["nodes"]
                if n["id"] not in {n["id"] for n in old["nodes"]}
            ],
            directories_removed=[
                n
                for n in old["nodes"]
                if n["id"] not in {n["id"] for n in payload["nodes"]}
            ],
        )

    def preview(self, identity):
        """Full plan + directory preview, on demand only."""
        with writing(self.engine) as session:
            run = self._run(session, identity)
            items = self._refresh(session, run, deep=True)
            return dict(
                self._data(session, run),
                summary=run.summary,
                preview=self._preview_report(session, run, items) if items else None,
            )

    def _response(self, session, run, items, content=False, decisions=False):
        data = dict(self._data(session, run), items=items)
        if content:
            data["content"] = run.content
        if decisions:
            data["decisions"] = [
                dict(item_id=d.item_id, created_at=d.created_at, payload=d.payload)
                for d in session.scalars(
                    select(ImportDecision).where(ImportDecision.run_id == run.id)
                )
            ]
        return data

    def get(self, identity, preview=False):
        with writing(self.engine) as session:
            run = self._run(session, identity)
            items = self._refresh(session, run, deep=preview)
            data = self._response(session, run, items, content=True, decisions=True)
            if preview:
                data["preview"] = (
                    self._preview_report(session, run, items) if items else None
                )
            return data

    def history(self):
        with Session(self.engine) as session:
            return [
                self._data(session, run)
                for run in session.scalars(
                    select(ImportRun).order_by(ImportRun.created_at.desc()).limit(100)
                )
            ]

    def _audit(self, session, run, identity, payload):
        session.add(
            ImportDecision(
                run_id=run.id, item_id=identity, created_at=now(), payload=payload
            )
        )

    def _auto_identity(self, item, candidates):
        """Settle an obvious duplicate automatically, otherwise import as new.

        Batch review must be one click, so only genuinely ambiguous drafts stay
        behind: two drafts of the same run claiming the same identity.
        """
        pool = [c for c in candidates if not c["question_uid"].startswith("draft:")]
        if not pool:
            return None if candidates else ("new", None)
        exact = preferred_url_candidates(pool)
        if exact:
            # A retired alias must not outrank the one live identity. Several
            # live (or only historical) identities still need a human choice.
            return ("same", exact[0]["question_uid"]) if len(exact) == 1 else None
        title = canonical(item.data.get("title") or "")
        for candidate in pool:
            if canonical(candidate["title"]) == title:
                return ("same", candidate["question_uid"])
        base = unbeaded(title)
        for candidate in pool:
            if (
                unbeaded(canonical(candidate["title"])) == base
                and candidate["score"] >= 0.8
            ):
                return ("same", candidate["question_uid"])
        number = leading_number(item.data.get("title") or "")
        if number:
            for candidate in pool:
                if (
                    leading_number(candidate["title"]) == number
                    and candidate["score"] >= 0.8
                ):
                    return ("same", candidate["question_uid"])
        return ("new", None)

    def _apply_resolution(self, session, run, item, action, question_uid):
        """Validate and store a duplicate-identity decision on one draft item."""
        questions, index = self._catalog_for(session)
        candidates = self._all_candidates(session, item, questions, run, index)
        if action in ("same", "keep_old") and question_uid not in {
            c["question_uid"] for c in candidates
        }:
            raise ValueError("请选择有效重复候选")
        if action == "new" and any(c["exact_url"] for c in candidates):
            raise ValueError("相同原题 URL 必须共用题目身份")
        exact = preferred_url_candidates(candidates)
        if (
            action in ("same", "keep_old")
            and exact
            and any(c.get("active", True) for c in exact)
        ):
            archived = next(
                (
                    c
                    for c in candidates
                    if c["question_uid"] == question_uid
                    and c["exact_url"]
                    and not c.get("active", True)
                ),
                None,
            )
            if archived:
                raise ValueError(
                    "该原题 URL 已有当前题目，请选择当前题目身份；归档身份与学习记录保持不变"
                )
        item.resolution = dict(action=action, question_uid=question_uid)
        if action == "ignore":
            item.status = "excluded"
        return item.resolution

    def edit(self, identity, item_id, request):
        with writing(self.engine) as session:
            run = self._run(session, identity, True, request.revision)
            item = session.get(ImportItem, item_id)
            if not item or item.run_id != identity:
                raise ValueError("草稿题目不存在")
            if not set(request.fields).issubset(EDITABLE):
                raise ValueError("草稿包含不可修改字段")
            before = deepcopy(item.data)
            candidate = dict(before, **request.fields)
            candidate["field_sources"] = dict(before["field_sources"])
            for field in request.fields:
                candidate["field_sources"][field] = "user_edited"
            if "codes" in request.fields:
                candidate["codes"] = [
                    dict(c, source="user_edited") for c in candidate["codes"]
                ]
            if {"source_start_line", "source_end_line", "source_excerpt"} & set(
                request.fields
            ):
                candidate["warnings"] = [
                    w for w in candidate["warnings"] if w != "模型来源超出当前块边界"
                ]
            item.data = verify(
                candidate,
                MarkdownDocument(run.content),
                run.allow_generation,
                request.fields,
            )
            if request.fields:
                item.generated_confirmed = False
                item.warnings_confirmed = False
                if {"title", "problem_url", "type", "source_start_line"} & set(
                    request.fields
                ):
                    item.resolution = {}
            item.generated_confirmed = (
                item.generated_confirmed or request.confirm_generated
            )
            item.warnings_confirmed = (
                item.warnings_confirmed or request.acknowledge_warnings
            )
            if request.status:
                item.status = request.status
            if request.resolution:
                # One click: accept the draft and settle its identity together.
                self._apply_resolution(
                    session,
                    run,
                    item,
                    request.resolution.action,
                    request.resolution.question_uid,
                )
            run.revision += 1
            self._audit(
                session,
                run,
                item_id,
                dict(
                    action="edit",
                    before=before,
                    after=item.data,
                    status=item.status,
                    confirm_generated=request.confirm_generated,
                    acknowledge_warnings=request.acknowledge_warnings,
                    resolution=item.resolution if request.resolution else None,
                ),
            )
            session.flush()
            return self._response(session, run, self._refresh(session, run))

    def batch(self, identity, request):
        with writing(self.engine) as session:
            run = self._run(session, identity, True)
            views = {i["id"]: i for i in self._view_items(session, run)}
            if not set(request.item_ids).issubset(views):
                raise ValueError("批量题目不属于当前草稿")
            soft = {
                "尚未接受或排除",
                "AI 生成内容未经确认",
                "警告未经核对",
                "重复候选需要人工决定",
            }
            accepted = excluded = 0
            blocked: dict[str, int] = {}
            for item in self._items(session, identity):
                if item.id not in request.item_ids:
                    continue
                if request.status == "excluded":
                    item.status = "excluded"
                    excluded += 1
                    self._audit(session, run, item.id, dict(action="batch_exclude"))
                    continue
                view = views[item.id]
                hard = [b for b in view["blockers"] if b not in soft]
                if hard:
                    blocked[hard[0]] = blocked.get(hard[0], 0) + 1
                    continue
                if item.data["confidence"] < request.min_confidence:
                    blocked["置信度不足"] = blocked.get("置信度不足", 0) + 1
                    continue
                if not item.resolution and view["candidates"]:
                    settled = self._auto_identity(item, view["candidates"])
                    if settled is None:
                        blocked["重复候选需要人工决定"] = (
                            blocked.get("重复候选需要人工决定", 0) + 1
                        )
                        continue
                    try:
                        self._apply_resolution(session, run, item, *settled)
                    except ValueError as error:
                        blocked[str(error)] = blocked.get(str(error), 0) + 1
                        continue
                # Clicking "批量确认" is the acknowledgement itself.
                item.generated_confirmed = True
                item.warnings_confirmed = True
                item.status = "accepted"
                accepted += 1
                self._audit(
                    session,
                    run,
                    item.id,
                    dict(action="batch_accept", resolution=item.resolution or None),
                )
            run.summary = dict(
                (run.summary or {}),
                batch=dict(
                    requested=len(request.item_ids),
                    accepted=accepted,
                    excluded=excluded,
                    blocked=blocked,
                ),
            )
            run.revision += 1
            session.flush()
            return self._response(session, run, self._refresh(session, run))

    def resolve(self, identity, request):
        with writing(self.engine) as session:
            run = self._run(session, identity, True, request.revision)
            item = session.get(ImportItem, request.item_id)
            if not item or item.run_id != identity:
                raise ValueError("草稿题目不存在")
            self._apply_resolution(
                session, run, item, request.action, request.question_uid
            )
            self._audit(
                session, run, item.id, dict(action="resolve", decision=item.resolution)
            )
            run.revision += 1
            session.flush()
            return self._response(session, run, self._refresh(session, run))

    def cancel(self, identity):
        with writing(self.engine) as session:
            run = self._run(session, identity)
            if run.status in ("publishing", "published"):
                raise SyncConflict("发布任务不能取消")
            run.status, run.revision = "cancelled", run.revision + 1
            self._audit(session, run, "", dict(action="cancel"))
            return self._response(session, run, self._refresh(session, run))

    def _preview(self, session, run, views):
        snapshot = session.get(CatalogSnapshot, run.base_version)
        payload = with_aliases(session, snapshot.payload)
        manifest = deepcopy(snapshot.manifest)
        entry = (
            next(
                (
                    e
                    for e in self.sync.settings.entries()
                    if e["key"] == run.registered_key
                ),
                None,
            )
            if run.registered_key
            else None
        )
        doc = dict(
            id=run.document_id,
            key=run.registered_key or "ai-upload:" + run.document_id,
            path=run.filename,
            aliases=[],
            role="questions",
            module=entry["module"] if entry else "ai",
            size=len(run.original_bytes),
            mtime_ns="0",
            sha256=run.sha256,
            content_version=1,
            last_parsed_at=run.parsed_at,
            exists=True,
            text=run.content,
            configured=bool(run.registered_key),
            ai_managed=not bool(run.registered_key),
        )
        prior = next((f for f in manifest if f["id"] == run.document_id), None)
        if prior:
            doc["content_version"] = prior.get("content_version", 1) + int(
                prior["sha256"] != doc["sha256"]
            )
            doc["aliases"] = list(
                dict.fromkeys(
                    [
                        *prior.get("aliases", []),
                        *([prior["path"]] if prior["path"] != doc["path"] else []),
                    ]
                )
            )
        manifest = [f for f in manifest if f["id"] != doc["id"]] + [doc]
        questions = {q["id"]: q for q in payload["questions"]}
        # with_aliases also includes retired identities. Insert those first so
        # an archived row can never overwrite the current owner of the URL.
        urls = {
            question_url(q): q["id"]
            for q in sorted(questions.values(), key=lambda q: q.get("active", True))
            if question_url(q)
        }
        draft_uids = {}
        reviewed_uids = set()
        changes = []
        for view in views:
            if view["status"] != "accepted":
                continue
            d, resolution = view["data"], view["resolution"]
            url = normalized_url(d["problem_url"]) if d["type"] == "algorithm" else ""
            uid = (
                resolution.get("question_uid")
                if resolution.get("action") in ("same", "keep_old")
                else None
            )
            if uid and uid.startswith("draft:"):
                uid = draft_uids.get(uid[6:])
                if not uid:
                    raise ValueError("合并目标草稿尚未接受")
            if url:
                if uid and url in urls and urls[url] != uid:
                    raise AlgorithmIdentityConflict(
                        view["id"], d["title"], uid, urls[url]
                    )
                uid = uid or urls.get(url)
            uid = uid or "q-" + sha(run.id + view["id"])[:24]
            draft_uids[view["id"]] = uid
            if url:
                urls[url] = uid
            old = deepcopy(questions.get(uid))
            q = questions.get(uid) or enrich_question(
                dict(
                    id=uid,
                    q=d["title"],
                    c="ai",
                    f="unrated",
                    sources=[],
                    topics=[],
                    primary=0,
                )
            )
            paths = q.get("details", {}).get("directory_paths", [])
            bindings = deepcopy(q.get("details", {}).get("directory_bindings", {}))
            if not bindings and paths:
                bindings[q.get("details", {}).get("document_id", "legacy")] = paths
            if uid not in reviewed_uids and resolution.get("action") != "keep_old":
                bindings.pop(run.document_id, None)
            reviewed_uids.add(uid)
            if resolution.get("action") != "keep_old":
                previous_details = q.get("details", {})
                q["q"], q["kind"], q["active"] = d["title"], d["type"], True
                q["details"] = dict(
                    deepcopy(d), managed_by="ai-import", document_id=run.document_id
                )
                q["details"]["generated_reviewed"] = view[
                    "generated_confirmed"
                ] or previous_details.get("generated_reviewed", False)
                if old and url:
                    for field in ("answer", "approach", "complexity", "codes"):
                        if not q["details"].get(field) and previous_details.get(field):
                            q["details"][field] = previous_details[field]
                            q["details"]["field_sources"][field] = previous_details.get(
                                "field_sources", {}
                            ).get(field, "user_edited")
                body = d["answer"] if d["type"] != "algorithm" else d["approach"]
                if (
                    body
                    and d["field_sources"].get(
                        "answer" if d["type"] != "algorithm" else "approach"
                    )
                    != "source"
                ):
                    body = (
                        "> 用户审核内容（含 AI 生成或用户修改，非原文摘录）\n\n" + body
                    )
                source = dict(
                    file=run.filename,
                    document_uid=run.document_id,
                    line=d["source_start_line"],
                    end=d["source_end_line"],
                    section=" / ".join(d["source_section_path"]),
                    markdown=body,
                    brief="",
                    raw=d["source_excerpt"],
                    missing="" if body else "原文未提供",
                    kind="link" if url else "text",
                    verification="current_source",
                    source_content_hash=sha(d["source_excerpt"]),
                    parser_version=PROMPT_VERSION,
                    context_fingerprint=sha(d["source_excerpt"]),
                    chunk_content_hash=sha(body),
                )
                q["sources"] = [
                    s
                    for s in q["sources"]
                    if not (
                        s["document_uid"] == run.document_id
                        and s["line"] == source["line"]
                    )
                ] + [source]
            bindings[run.document_id] = [
                list(p)
                for p in dict.fromkeys(
                    tuple(p)
                    for p in [*bindings.get(run.document_id, []), *d["directory_paths"]]
                )
            ]
            q.setdefault("details", {})["directory_bindings"] = bindings
            q["details"]["directory_paths"] = [
                list(p)
                for p in dict.fromkeys(tuple(p) for ps in bindings.values() for p in ps)
            ]
            q["c"] = {
                "knowledge": "ai-knowledge",
                "project_scenario": "ai-project",
                "algorithm": "algo",
            }[q.get("kind", d["type"])]
            questions[uid] = enrich_question(q)
            changes.append(
                dict(item_id=view["id"], uid=uid, before=old or {}, after=deepcopy(q))
            )
        # Sources from another import revision remain immutable history until revalidated.
        lines = run.content.splitlines()
        for q in questions.values():
            for source in q["sources"]:
                if source["document_uid"] == run.document_id and source[
                    "raw"
                ] != "\n".join(lines[source["line"] - 1 : source["end"]]):
                    source["verification"] = "snapshot_only"
        payload["questions"] = list(questions.values())
        mods = {m[0] for m in payload["modules"]}
        for name, label in (
            ("ai-knowledge", ROOTS["knowledge"]),
            ("ai-project", ROOTS["project_scenario"]),
            ("algo", "算法"),
        ):
            if name not in mods:
                payload["modules"].append([name, label, "#446b61"])
        payload["_previous_nodes"], payload["_previous_edges"] = (
            deepcopy(payload["nodes"]),
            deepcopy(payload["edges"]),
        )
        payload = rebuild(payload)
        return payload, manifest, statistics(payload), changes

    def publish(self, identity, request):
        if not request.confirmed:
            raise SyncConflict("请明确确认发布")
        # SQLite backup happens before reserving a write lock (backup API would wait on it).
        backup = sqlite_backup(self.engine, identity)
        with writing(self.engine) as session:
            run = self._run(session, identity)
            if run.status == "published":
                return self._data(session, run)
            self._run(session, identity, True, request.revision)
            views = self._refresh(session, run)
            if run.status != "ready" or not run.summary.get("can_publish"):
                raise SyncConflict("草稿存在未处理阻断问题")
            if current_version(session) != run.base_version:
                raise SyncConflict("正式题库版本已变化，请基于新版本重新导入")
            if (
                sha(run.original_bytes) != run.sha256
                or run.original_bytes.decode("utf-8-sig") != run.content
            ):
                raise SyncConflict("来源快照哈希已变化")
            if run.registered_key:
                entry, content = self._registered(run.registered_key)
                if sha(content) != run.sha256 or entry["path"] != run.filename:
                    raise SyncConflict("原文或登记路径在预览后变化，请重新导入")
            # Validate persistent draft evidence again, independently of preview flags.
            document = MarkdownDocument(run.content)
            for view in views:
                if view["status"] == "accepted":
                    checked = verify(view["data"], document, run.allow_generation)
                    if checked["issues"] or any(
                        checked[k] != view["data"][k]
                        for k in ("source_excerpt", "problem_url", "codes")
                    ):
                        raise SyncConflict("草稿来源或 URL 校验失败")
            self.sync._mutex(session, identity, "ai-publish")
            payload, manifest, report, changes = self._preview(session, run, views)
            try:
                validate(payload, manifest)
            except ValueError as error:
                raise SyncConflict("发布校验未通过：" + str(error)) from error
            version = "ai-" + sha(identity + str(run.revision))[:24]
            report.update(
                version=version,
                ai_import=dict(
                    document_sha256=run.sha256,
                    provider=run.provider,
                    model=run.model,
                    prompt_version=run.prompt_version,
                    parsed_at=run.parsed_at,
                    import_id=run.id,
                ),
            )
            run.status = "publishing"
            session.add(
                SyncRun(
                    id=identity,
                    operation="ai-import",
                    status="publishing",
                    phase="publishing",
                    progress=0,
                    message="AI 草稿审核发布",
                    created_at=now(),
                    base_version=run.base_version,
                    target_version=version,
                    config_hash="",
                    files=[dict(id=run.document_id, sha256=run.sha256)],
                    summary=run.summary,
                    staged={},
                    backup_path=backup,
                )
            )
            session.flush()
            apply_catalog(
                session,
                payload,
                manifest,
                version,
                report,
                operation="ai-import",
                fault=self.fault,
            )
            if run.registered_key:
                entry, content = self._registered(run.registered_key)
                if sha(content) != run.sha256 or entry["path"] != run.filename:
                    raise SyncConflict("原文在发布期间变化，已撤销本次题库写入")
            for change in changes:
                session.add(
                    SyncChange(
                        run_id=identity,
                        key=change["item_id"],
                        kind="ai_import",
                        risk="confirmed",
                        question_uid=change["uid"],
                        title=change["after"]["q"],
                        before=change["before"],
                        after=change["after"],
                        diff="\n".join(
                            unified_diff(
                                str(change["before"]).splitlines(),
                                str(change["after"]).splitlines(),
                            )
                        ),
                        details=dict(document_sha256=run.sha256),
                    )
                )
            published = session.get(SyncRun, identity)
            (
                published.status,
                published.phase,
                published.progress,
                published.completed_at,
            ) = "published", "complete", 100, now()
            run.status, run.target_version, run.revision = (
                "published",
                version,
                run.revision + 1,
            )
            session.get(ImportDocument, run.document_id).name = run.filename
            self._audit(
                session,
                run,
                "",
                dict(action="publish", version=version, sha256=run.sha256),
            )
            self.sync._release(session, identity)
            return self._data(session, run)
