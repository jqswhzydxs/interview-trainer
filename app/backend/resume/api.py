from typing import Literal

from fastapi import APIRouter, Query, Request
from starlette.concurrency import run_in_threadpool

from backend.resume.schemas import (
    DirectoryCreate,
    DirectoryEdit,
    ImportConfirm,
    Owner,
    QuestionCreate,
    QuestionEdit,
    QuestionUpload,
    Rename,
    Reorder,
    Upload,
)

router = APIRouter(tags=["resume notebooks"])


async def upload_body(request: Request, schema):
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 13 * 1024 * 1024:
            raise ValueError("上传请求过大；Markdown 文件最大 2 MB")
        chunks.append(chunk)
    try:
        return schema.model_validate_json(b"".join(chunks))
    except ValueError:
        raise ValueError(
            "上传格式或大小无效，仅支持最大 2 MB 的 UTF-8 .md 文件"
        ) from None


@router.post("/api/resumes", status_code=201)
async def upload(request: Request):
    data = await upload_body(request, Upload)
    service = request.app.state.resumes
    identity = await run_in_threadpool(service.create, data)
    await run_in_threadpool(service.start, identity)
    return await run_in_threadpool(service.get, identity)


@router.get("/api/resumes")
def resumes(request: Request):
    return request.app.state.resumes.list()


@router.get("/api/resumes/{resume_id}")
def get(resume_id: str, request: Request):
    return request.app.state.resumes.get(resume_id)


@router.patch("/api/resumes/{resume_id}")
def rename(resume_id: str, data: Rename, request: Request):
    return request.app.state.resumes.rename(resume_id, data.display_name)


@router.delete("/api/resumes/{resume_id}")
def delete(resume_id: str, request: Request):
    return request.app.state.resumes.delete(resume_id)


@router.post("/api/resumes/{resume_id}/analyze", status_code=202)
def analyze(resume_id: str, request: Request):
    return request.app.state.resumes.start(resume_id)


@router.get("/api/resumes/{resume_id}/analysis-status")
def status(resume_id: str, request: Request):
    return request.app.state.resumes.get(resume_id, status_only=True)


@router.post("/api/resumes/{resume_id}/directories", status_code=201)
def directory(resume_id: str, data: DirectoryCreate, request: Request):
    return request.app.state.resumes.create_directory(resume_id, data)


@router.patch("/api/resume-directories/{directory_id}")
def edit_directory(directory_id: str, data: DirectoryEdit, request: Request):
    return request.app.state.resumes.edit_directory(directory_id, data)


@router.delete("/api/resume-directories/{directory_id}")
def delete_directory(
    directory_id: str,
    request: Request,
    resume_id: str = Query(...),
    strategy: Literal["reject", "move_to_parent"] = "reject",
):
    return request.app.state.resumes.delete_directory(directory_id, resume_id, strategy)


@router.post("/api/resumes/{resume_id}/directories/reorder")
def directories_reorder(resume_id: str, data: Reorder, request: Request):
    return request.app.state.resumes.reorder(resume_id, data, directories=True)


@router.post("/api/resumes/{resume_id}/questions", status_code=201)
def question(resume_id: str, data: QuestionCreate, request: Request):
    return request.app.state.resumes.create_question(resume_id, data)


@router.patch("/api/resume-questions/{question_id}")
def edit_question(question_id: str, data: QuestionEdit, request: Request):
    return request.app.state.resumes.edit_question(question_id, data)


@router.delete("/api/resume-questions/{question_id}")
def delete_question(question_id: str, request: Request, resume_id: str = Query(...)):
    return request.app.state.resumes.delete_question(question_id, resume_id)


@router.post("/api/resumes/{resume_id}/questions/reorder")
def questions_reorder(resume_id: str, data: Reorder, request: Request):
    return request.app.state.resumes.reorder(resume_id, data)


@router.post("/api/resume-questions/{question_id}/restore-source")
def restore(question_id: str, data: Owner, request: Request):
    return request.app.state.resumes.restore(question_id, data.resume_id)


@router.post("/api/resume-question-imports", status_code=201)
async def upload_questions(request: Request):
    data = await upload_body(request, QuestionUpload)
    return await run_in_threadpool(
        request.app.state.resumes.question_imports.create, data
    )


@router.get("/api/resume-question-imports")
def question_imports(request: Request, resume_id: str | None = None):
    return request.app.state.resumes.question_imports.list(resume_id)


@router.get("/api/resume-question-imports/{identity}")
def question_import(identity: str, request: Request):
    return request.app.state.resumes.question_imports.get(identity)


@router.post("/api/resume-question-imports/{identity}/retry", status_code=202)
def retry_questions(identity: str, request: Request):
    return request.app.state.resumes.question_imports.start(identity)


@router.post("/api/resume-question-imports/{identity}/confirm")
async def confirm_questions(identity: str, request: Request):
    data = await upload_body(request, ImportConfirm)
    return await run_in_threadpool(
        request.app.state.resumes.question_imports.confirm, identity, data
    )


@router.delete("/api/resume-question-imports/{identity}")
def discard_questions(identity: str, request: Request):
    return request.app.state.resumes.question_imports.delete(identity)
