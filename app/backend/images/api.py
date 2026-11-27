import uuid
from pathlib import PurePosixPath

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import writing
from backend.images.models import ImagePackage
from backend.images.packages import MAX_ZIP_BYTES, read_package
from backend.images.service import now, sha

router = APIRouter(prefix="/api/images", tags=["managed images"])


@router.get("/resolve")
def resolve(request: Request, scope: str):
    from backend.images.provenance import KINDS

    if scope.partition(":")[0] not in KINDS:
        raise HTTPException(404, "图片来源不存在")
    if len(scope) > 200:
        raise ValueError("图片来源 ID 过长")
    return request.app.state.images.resolve(scope)


@router.post("/backfill")
def backfill(request: Request):
    return request.app.state.images.backfill()


@router.get("/packages")
def packages(request: Request):
    with Session(request.app.state.engine) as session:
        return [
            {
                "id": p.id,
                "filename": p.filename,
                "markdowns": p.markdowns,
                "imports": p.imports,
            }
            for p in session.scalars(
                select(ImagePackage).order_by(ImagePackage.created_at.desc())
            )
        ]


@router.post("/packages", status_code=201)
async def upload(request: Request):
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_ZIP_BYTES:
            raise ValueError("ZIP 超过 50 MB")
        chunks.append(chunk)
    data = b"".join(chunks)
    package = read_package(data)
    digest = sha(data)
    with writing(request.app.state.engine) as session:
        row = session.scalar(select(ImagePackage).where(ImagePackage.sha256 == digest))
        if row is None:
            row = ImagePackage(
                id="package-" + uuid.uuid4().hex,
                owner_key="local",
                filename="Markdown ZIP",
                sha256=digest,
                original_bytes=data,
                markdowns=package.markdowns,
                imports={},
                created_at=now(),
            )
            session.add(row)
        return {"id": row.id, "markdowns": row.markdowns, "imports": row.imports}


class Selection(BaseModel):
    markdown: str = Field(max_length=1000)
    target: str = "catalog"
    document_id: str | None = None
    resume_id: str | None = None
    allow_generation: bool = False


@router.post("/packages/{identity}/import", status_code=201)
def import_document(identity: str, body: Selection, request: Request):
    app = request.app
    # Serial selection avoids concurrent duplicate drafts for the same document.
    with app.state.images.package_lock:
        with Session(app.state.engine) as session:
            row = session.get(ImagePackage, identity)
            if row is None:
                raise HTTPException(404, "ZIP 草稿不存在")
            if body.markdown not in row.markdowns:
                raise ValueError("请选择 ZIP 中的一份 Markdown 文档")
            if body.target not in ("catalog", "resume"):
                raise ValueError("导入目标无效")
            key = (
                body.target
                + ":"
                + (body.resume_id or body.document_id or "new")
                + ":"
                + body.markdown
            )
            previous = row.imports.get(key)
            package = read_package(row.original_bytes)
        if previous:
            from backend.ai.models import ImportRun
            from backend.resume.models import ResumeQuestionImport

            with Session(app.state.engine) as session:
                old = session.get(
                    ImportRun if body.target == "catalog" else ResumeQuestionImport,
                    previous,
                )
                if old and old.status != "cancelled":
                    return {
                        "id": previous,
                        "scope": (
                            "import:" if body.target == "catalog" else "resume-import:"
                        )
                        + previous,
                    }
        filename = PurePosixPath(body.markdown).name
        content = package.files[body.markdown].decode("utf-8-sig")
        if body.target == "catalog":
            from backend.ai.schemas import CreateImport

            run = app.state.imports.create(
                CreateImport(
                    filename=filename,
                    content=content,
                    document_id=body.document_id,
                    allow_generation=body.allow_generation,
                ),
                reuse_content=False,
            )
            scope = "import:" + run["id"]
        else:
            from backend.resume.schemas import QuestionUpload

            # Save images before starting model parsing.
            run = app.state.resumes.question_imports.create(
                QuestionUpload(
                    filename=filename, content=content, resume_id=body.resume_id
                ),
                start=False,
                reuse_content=False,
            )
            scope = "resume-import:" + run["id"]
        with writing(app.state.engine) as session:
            app.state.images._register(
                session,
                scope,
                content,
                reader=lambda ref: package.image(body.markdown, ref),
                document_id=run.get("document_id"),
                resume_id=body.resume_id,
            )
            row = session.get(ImagePackage, identity)
            row.imports = dict(row.imports, **{key: run["id"]})
        app.state.images.flush()
        if body.target == "resume":
            app.state.resumes.question_imports.start(run["id"])
        return {"id": run["id"], "scope": scope}


@router.get("/{identity}")
def image(identity: str, request: Request):
    data, mime, digest = request.app.state.images.resource(identity)
    return Response(
        data,
        media_type=mime,
        headers={
            "ETag": '"' + digest + '"',
            "Cache-Control": "private, max-age=86400",
            "Content-Disposition": "inline",
        },
    )
