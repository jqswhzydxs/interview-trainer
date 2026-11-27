import hashlib
import os
import re
import threading
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import writing
from backend.images.markdown import parse_images, reference_key
from backend.images.models import ImageContext, ImageReference, ImageResource
from backend.images.storage import MAX_IMAGE_BYTES, LocalImageStorage, inspect_image


def sha(data):
    return hashlib.sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def now():
    return datetime.now(UTC).isoformat()


def report():
    return {"success": 0, "existing": 0, "missing": 0, "failed": 0, "details": []}


def combine(target, other):
    for key in ("success", "existing", "missing", "failed"):
        target[key] += other[key]
    target["details"].extend(other["details"])


class ImageService:
    def __init__(self, engine, settings, storage=None):
        self.engine, self.settings = engine, settings
        self.package_lock = threading.Lock()
        # Relative IMAGE_ROOT is relative to the DB directory, never frontend/dist.
        root = Path(os.getenv("IMAGE_ROOT", "images"))
        if not root.is_absolute():
            root = Path(engine.url.database).resolve().parent / root
        self.storage = storage or LocalImageStorage(root)

    def _local(self, document, reference):
        value = reference_key(reference)
        root = self.settings.notes_root.resolve()
        source = Path(document)
        source = source if source.is_absolute() else root / source
        if not source.resolve().is_relative_to(root):
            raise ValueError("原文路径越过允许的笔记根目录")
        path = Path(value)
        # Absolute local references from original notes are allowed only within NOTES_ROOT.
        candidate = path if path.is_absolute() else source.parent / path
        if not candidate.resolve().is_relative_to(root):
            raise ValueError("图片路径越过允许的笔记根目录")
        for p in [candidate, *candidate.parents]:
            if p == root.parent:
                break
            if p.is_symlink() or (
                p.exists() and getattr(p.lstat(), "st_file_attributes", 0) & 0x400
            ):
                raise ValueError("图片路径不允许符号链接或目录联接")
            if p == root:
                break
        if not candidate.is_file():
            raise FileNotFoundError("未找到本地图片：" + reference)
        if candidate.suffix.lower() not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
            raise ValueError("不支持的本地图片类型")
        with candidate.open("rb") as f:
            return f.read(MAX_IMAGE_BYTES + 1)

    def _register(
        self,
        session,
        scope,
        content,
        origin_path="",
        reader=None,
        definitions="",
        inherit=None,
        document_id=None,
        question_id=None,
        resume_id=None,
    ):
        refs, defs = parse_images(content, definitions)
        context = session.get(ImageContext, scope)
        if context is None:
            kind, _, identity = scope.partition(":")
            context = ImageContext(
                id=scope,
                owner_key="local",
                owner_type=kind,
                owner_id=identity,
                origin_path=origin_path,
                definitions=defs,
                content_hash=sha(content),
                document_id=document_id,
                question_id=question_id,
                resume_id=resume_id,
                created_at=now(),
            )
            session.add(context)
            session.flush()
        else:
            context.definitions = defs
            context.content_hash = sha(content)
        cache = session.info.setdefault("image_inherited", {})
        if inherit and inherit not in cache:
            cache[inherit] = {
                reference_key(r.reference): r.resource_id
                for r in session.scalars(
                    select(ImageReference).where(
                        ImageReference.context_id == inherit,
                        ImageReference.status == "ready",
                    )
                )
            }
        inherited = cache.get(inherit, {})
        stats = report()
        for ref in refs:
            identity = "ref-" + sha(scope + "\0" + ref)
            link = session.get(ImageReference, identity)
            if (
                link
                and link.status == "ready"
                and self._available(session, link.resource_id)
            ):
                stats["existing"] += 1
                continue
            if link is None:
                link = ImageReference(
                    id=identity,
                    context_id=scope,
                    reference=ref,
                    status="missing",
                    reason="",
                )
                session.add(link)
            try:
                key = reference_key(ref)
                # All schemes except a drive letter path are unsupported. No requests library here.
                if key.startswith("//") or re.match(
                    r"^(?![a-zA-Z]:/)[a-zA-Z][\w+.-]*:", key
                ):
                    raise ValueError("远程或内嵌图片未导入；请将图片放入 ZIP 后上传")
                prior = inherited.get(key)
                if prior and self._available(session, prior):
                    link.resource_id, link.status, link.reason = (
                        prior,
                        "ready",
                        "",
                    )
                    stats["success"] += 1
                    continue
                if reader is None:
                    raise FileNotFoundError(
                        "缺少随文图片；请上传 Markdown 与图片的 ZIP"
                    )
                data = reader(ref)
                digest = sha(data)
                resource_id = "img-" + digest
                resource = session.get(ImageResource, resource_id)
                if resource is None:
                    mime, ext, width, height = inspect_image(data)
                    resource = ImageResource(
                        id=resource_id,
                        owner_key="local",
                        storage_key=f"{digest[:2]}/{digest}.{ext}",
                        sha256=digest,
                        mime=mime,
                        size=len(data),
                        width=width,
                        height=height,
                        created_at=now(),
                        pending_bytes=data,
                    )
                    session.add(resource)
                    session.flush()
                elif not self._available(session, resource.id):
                    resource.pending_bytes = data
                session.info.setdefault("image_integrity", {})[resource.id] = True
                link.resource_id, link.status, link.reason = resource.id, "ready", ""
                stats["success"] += 1
            except FileNotFoundError as e:
                link.status, link.reason = "missing", str(e)
                stats["missing"] += 1
            except (ValueError, OSError) as e:
                link.status, link.reason = (
                    "unsupported" if "远程" in str(e) else "failed",
                    str(e),
                )
                stats["failed"] += 1
            if link.status != "ready":
                link.resource_id = None
                stats["details"].append(
                    {
                        "scope": scope,
                        "reference": ref,
                        "status": link.status,
                        "reason": link.reason,
                    }
                )
        session.flush()
        cache.pop(scope, None)
        return stats

    def _available(self, session, identity):
        cache = session.info.setdefault("image_integrity", {})
        if identity not in cache:
            row = session.get(ImageResource, identity) if identity else None
            try:
                data = (
                    row.pending_bytes
                    if row and row.pending_bytes is not None
                    else self.storage.read(row.storage_key)
                    if row
                    else b""
                )
                cache[identity] = bool(row and sha(data) == row.sha256)
            except (OSError, ValueError):
                cache[identity] = False
        return cache[identity]

    def _package_reader(self, session, identity):
        from backend.images.models import ImagePackage
        from backend.images.packages import read_package

        # Package bytes are retained transactionally, so repair never needs to
        # ask the browser for a path or download an external image.
        for package_id, imports in session.execute(
            select(ImagePackage.id, ImagePackage.imports)
        ):
            key = next((k for k, value in imports.items() if value == identity), None)
            if key:
                row = session.get(ImagePackage, package_id)
                package = read_package(row.original_bytes)
                document = key.split(":", 2)[2]
                return lambda ref: package.image(document, ref)
        return None

    def register_local(self, scope, content, origin_path):
        with writing(self.engine) as session:
            result = self._register(
                session,
                scope,
                content,
                origin_path,
                lambda ref: self._local(origin_path, ref),
            )
        self.flush()
        return result

    def flush(self):
        # A failed disk write remains tracked with its original bytes for retry.
        with writing(self.engine) as session:
            for row in session.scalars(
                select(ImageResource).where(ImageResource.pending_bytes.is_not(None))
            ):
                self.storage.put(row.storage_key, row.pending_bytes)
                row.pending_bytes = None

    def _ensure(self, session, scope, force=False):
        from backend.images.provenance import (
            KINDS,
            matches_owner,
            resume_question_content,
            source_content,
        )

        cached = session.get(ImageContext, scope)
        if (
            cached
            and not force
            and (scope.partition(":")[0] not in KINDS or matches_owner(session, cached))
        ):
            return report()
        kind, _, identity = scope.partition(":")
        from backend.ai.models import ImportRun
        from backend.catalog.models import QuestionSource, SourceDocument
        from backend.resume.models import (
            ResumeDocument,
            ResumeQuestion,
            ResumeQuestionImport,
        )
        from backend.sync.models import NoteDocument

        if kind == "source":
            row = (
                session.get(QuestionSource, int(identity))
                if identity.isdigit()
                else None
            )
            if row is None:
                raise HTTPException(404, "来源不存在")
            doc = session.get(SourceDocument, row.document_id)
            parent_scope = "document:" + doc.id
            self._ensure(session, parent_scope)
            stats = report()
            parent = session.get(ImageContext, parent_scope)
            combine(
                stats,
                self._register(
                    session,
                    scope,
                    source_content(session, row),
                    doc.path,
                    lambda ref: (
                        self._local(doc.path, ref)
                        if parent.owner_type == "document" and parent.origin_path
                        else self._missing(ref)
                    ),
                    definitions=parent.definitions,
                    inherit=parent_scope,
                    document_id=doc.id,
                    question_id=row.question_id,
                ),
            )
            return stats
        if kind == "document":
            doc = session.get(SourceDocument, identity)
            if doc is None:
                raise HTTPException(404, "文档不存在")
            run = session.scalar(
                select(ImportRun)
                .where(
                    ImportRun.document_id == doc.document_uid,
                    ImportRun.sha256 == doc.content_hash,
                    ImportRun.target_version == doc.version_id,
                )
                .order_by(ImportRun.created_at.desc())
            )
            if run is None:
                from backend.catalog.models import BankVersion

                source_version = session.get(BankVersion, doc.version_id)
                run = session.scalar(
                    select(ImportRun)
                    .join(BankVersion, BankVersion.id == ImportRun.target_version)
                    .where(
                        ImportRun.document_id == doc.document_uid,
                        ImportRun.sha256 == doc.content_hash,
                        ImportRun.status == "published",
                        BankVersion.created_at <= source_version.created_at,
                    )
                    .order_by(BankVersion.created_at.desc())
                )
            if run and not run.registered_key:
                self._ensure(session, "import:" + run.id)
                parent = session.get(ImageContext, "import:" + run.id)
                return self._register(
                    session,
                    scope,
                    run.content,
                    "",
                    definitions=parent.definitions,
                    inherit=parent.id,
                    document_id=identity,
                )
            text = ""
            from backend.sync.models import CatalogSnapshot

            snapshot = session.get(CatalogSnapshot, doc.version_id)
            original = (
                next(
                    (
                        f
                        for f in snapshot.manifest
                        if f.get("id") == doc.document_uid or f.get("path") == doc.path
                    ),
                    None,
                )
                if snapshot
                else None
            )
            note = (
                session.get(NoteDocument, doc.document_uid)
                if doc.document_uid
                else None
            )
            if original and original.get("text"):
                text = original["text"]
            elif note and note.sha256 == doc.content_hash:
                text = note.content_snapshot
            else:
                # Path comes exclusively from the persisted source, never from the request.
                try:
                    text = self.settings.safe_path(doc.path).read_text(
                        encoding="utf-8-sig"
                    )
                except (OSError, ValueError):
                    pass
            return self._register(
                session,
                scope,
                text,
                doc.path,
                lambda ref: self._local(doc.path, ref),
                document_id=identity,
            )
        if kind in ("import", "resume-import", "resume"):
            model = {
                "import": ImportRun,
                "resume-import": ResumeQuestionImport,
                "resume": ResumeDocument,
            }[kind]
            row = session.get(model, identity)
            if row is None:
                raise HTTPException(404, "导入来源不存在")
            path = row.filename if kind == "import" and row.registered_key else ""
            parent_scope = None
            parent = None
            if kind == "resume" and row.source_kind == "questions":
                original = session.scalar(
                    select(ResumeQuestionImport)
                    .where(
                        ResumeQuestionImport.resume_id == row.id,
                        ResumeQuestionImport.sha256 == row.sha256,
                    )
                    .order_by(ResumeQuestionImport.created_at.desc())
                )
                if original:
                    parent_scope = "resume-import:" + original.id
                    self._ensure(session, parent_scope)
                    parent = session.get(ImageContext, parent_scope)
            return self._register(
                session,
                scope,
                row.content,
                path,
                (lambda ref: self._local(path, ref))
                if path
                else self._package_reader(session, identity)
                if kind in ("import", "resume-import")
                else None,
                definitions=parent.definitions if parent else "",
                inherit=parent_scope,
                document_id=getattr(row, "document_id", None),
                resume_id=getattr(row, "resume_id", None),
            )
        if kind == "resume-question":
            row = session.get(ResumeQuestion, identity)
            if row is None:
                raise HTTPException(404, "简历题目不存在")
            meta = row.source_metadata_snapshot
            parent_scope = (
                ("resume-import:" + meta["import_id"])
                if meta.get("import_id")
                else ("source:" + str(meta["source_id"]))
                if meta.get("source_id")
                else None
            )
            parent = None
            if parent_scope:
                try:
                    self._ensure(session, parent_scope)
                    parent = session.get(ImageContext, parent_scope)
                except HTTPException:
                    pass
            path = meta.get("file", "") if row.origin == "knowledge_base" else ""
            return self._register(
                session,
                scope,
                resume_question_content(row),
                path,
                (lambda ref: self._local(path, ref)) if path else None,
                definitions=parent.definitions if parent else "",
                inherit=parent_scope,
                document_id=parent.document_id if parent else None,
                question_id=identity,
                resume_id=row.resume_id,
            )
        if session.get(ImageContext, scope):
            return report()
        raise HTTPException(404, "图片来源不存在")

    @staticmethod
    def _missing(ref):
        raise FileNotFoundError("该图片没有随来源文档导入：" + ref)

    def resolve(self, scope):
        with writing(self.engine) as session:
            self._ensure(session, scope)
            context = session.get(ImageContext, scope)
            # The editor can preview another already-imported image from the same
            # document without sending its unsaved Markdown or any disk path.
            scopes = []
            if context.document_id:
                parent = "document:" + context.document_id
                if parent != scope and session.get(ImageContext, parent):
                    scopes.append(parent)
            if context.owner_type == "resume-question":
                from backend.resume.models import ResumeQuestion

                row = session.get(ResumeQuestion, context.owner_id)
                meta = row.source_metadata_snapshot if row else {}
                if meta.get("import_id"):
                    scopes.append("resume-import:" + meta["import_id"])
                elif meta.get("source_id"):
                    scopes.append("source:" + str(meta["source_id"]))
            scopes.append(scope)
            refs = {}
            for owner in scopes:
                for row in session.scalars(
                    select(ImageReference).where(ImageReference.context_id == owner)
                ):
                    resource = (
                        session.get(ImageResource, row.resource_id)
                        if row.resource_id
                        else None
                    )
                    data = {"status": row.status, "reason": row.reason}
                    if resource:
                        data.update(
                            url="/api/images/" + resource.id,
                            width=resource.width,
                            height=resource.height,
                        )
                    refs[row.reference] = data
                    refs[reference_key(row.reference)] = data
            return {"references": refs, "definitions": context.definitions}

    def backfill(self):
        from backend.ai.models import ImportRun
        from backend.catalog.models import QuestionSource
        from backend.resume.models import (
            ResumeDocument,
            ResumeQuestion,
            ResumeQuestionImport,
        )

        stats = report()
        with writing(self.engine) as session:
            from backend.catalog.models import SourceDocument

            scopes = [
                ("import", ImportRun),
                ("document", SourceDocument),
                ("source", QuestionSource),
                ("resume-import", ResumeQuestionImport),
                ("resume", ResumeDocument),
                ("resume-question", ResumeQuestion),
            ]
            for kind, model in scopes:
                for identity in session.scalars(select(model.id)):
                    combine(
                        stats, self._ensure(session, f"{kind}:{identity}", force=True)
                    )
        self.flush()
        return stats

    def resource(self, identity):
        if not re.fullmatch(r"img-[a-f0-9]{64}", identity):
            raise HTTPException(404, "图片不存在")
        with Session(self.engine) as session:
            row = session.get(ImageResource, identity)
            if row is None:
                raise HTTPException(404, "图片不存在")
            try:
                data = (
                    row.pending_bytes
                    if row.pending_bytes is not None
                    else self.storage.read(row.storage_key)
                )
            except (OSError, ValueError):
                raise HTTPException(
                    404, "图片文件缺失，请恢复图片备份或执行补录"
                ) from None
            if sha(data) != row.sha256:
                raise HTTPException(409, "图片校验失败，请恢复图片备份")
            return data, row.mime, row.sha256
