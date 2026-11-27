from fastapi import APIRouter, Request

from backend.ai.schemas import Batch, CreateImport, EditItem, Publish, Resolution

router = APIRouter(tags=["AI imports"])


@router.get("/api/ai/status")
def status(request: Request):
    return dict(configured=request.app.state.imports.provider.configured)


@router.post("/api/ai/test")
def test(request: Request):
    request.app.state.imports.provider.test_connection()
    return dict(ok=True, message="连接成功")


@router.get("/api/imports/documents")
def documents(request: Request):
    return request.app.state.imports.documents()


@router.get("/api/imports")
def history(request: Request):
    return request.app.state.imports.history()


@router.post("/api/imports", status_code=201)
async def create(request: Request):
    # Enforce body size before JSON decoding, including chunked uploads.
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > 3_000_000:
            raise ValueError("上传请求超过 3 MB；Markdown 限制为 2 MB")
        chunks.append(chunk)
    try:
        data = CreateImport.model_validate_json(b"".join(chunks))
    except ValueError:
        raise ValueError("上传格式无效，仅接受登记 ID 或 Markdown 文件内容") from None
    return request.app.state.imports.create(data)


@router.post("/api/imports/{identity}/parse", status_code=202)
def parse(identity: str, request: Request):
    return request.app.state.imports.start_parse(identity)


@router.get("/api/imports/{identity}")
def get(identity: str, request: Request, preview: bool = False):
    # ``preview=1`` additionally runs the full catalog plan; the default stays
    # light so opening a draft and saving a decision do not pay for it.
    return request.app.state.imports.get(identity, preview=preview)


@router.get("/api/imports/{identity}/preview")
def preview(identity: str, request: Request):
    return request.app.state.imports.preview(identity)


@router.get("/api/imports/{identity}/items")
def items(identity: str, request: Request):
    return dict(items=request.app.state.imports.get(identity)["items"])


@router.patch("/api/imports/{identity}/items/{item_id}")
def edit(identity: str, item_id: str, body: EditItem, request: Request):
    return request.app.state.imports.edit(identity, item_id, body)


@router.post("/api/imports/{identity}/items/batch")
def batch(identity: str, body: Batch, request: Request):
    return request.app.state.imports.batch(identity, body)


@router.post("/api/imports/{identity}/resolve")
def resolve(identity: str, body: Resolution, request: Request):
    return request.app.state.imports.resolve(identity, body)


@router.post("/api/imports/{identity}/publish")
def publish(identity: str, body: Publish, request: Request):
    return request.app.state.imports.publish(identity, body)


@router.post("/api/imports/{identity}/cancel")
def cancel(identity: str, request: Request):
    return request.app.state.imports.cancel(identity)
