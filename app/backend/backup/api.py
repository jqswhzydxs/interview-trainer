from pydantic import BaseModel
from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from backend.dependencies import engine
from backend.db import writing
from backend.backup import service
from backend.images.backup import export_images, restore_images

router = APIRouter(prefix="/api/backup", tags=["backup"])


class Backup(BaseModel):
    payload: dict


class ConfirmedBackup(Backup):
    digest: str
    target_digest: str | None = None


@router.get("/export")
def export(request: Request, include_images: bool | None = None, db=Depends(engine)):
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        from backend.images.models import ImageResource
        size = session.scalar(select(func.sum(ImageResource.size))) or 0
        result = service.export(session)
        if include_images is True and size > 300 * 1024 * 1024:
            raise ValueError("图片超过 JSON 备份限制，请下载完整 ZIP 备份")
        if include_images is True or include_images is None and size <= 20 * 1024 * 1024:
            result['images'] = export_images(session, request.app.state.images.storage)
        result['imageBackup'] = dict(included='images' in result, bytes=size,
            message='图片已包含' if 'images' in result else '本文件仅包含学习记录；图片较多，请另行下载完整 ZIP 备份')
        return result


@router.get("/full/export")
def full_export(request: Request):
    import uuid
    from pathlib import Path
    from backend.images.full_backup import export_full
    images = request.app.state.images
    filename = "full-" + uuid.uuid4().hex + ".zip"
    destination = Path(images.engine.url.database).resolve().parent / "backups" / filename
    export_full(images, destination)
    return FileResponse(destination, media_type="application/zip", filename=filename)


@router.post("/preview")
def preview(body: Backup, db=Depends(engine)):
    with Session(db) as session:
        session.connection().exec_driver_sql('BEGIN')
        return service.preview(session, body.payload)


@router.post("/import")
def merge(body: ConfirmedBackup, request: Request, db=Depends(engine)):
    if body.payload.get('version') == 3 and body.target_digest is None:
        raise ValueError('v3 合并需要目标快照摘要，请重新预览后确认')
    with writing(db) as session:
        result = service.merge(session, body.payload, body.digest, expected_target=body.target_digest)
        result['imageRestore'] = restore_images(session, body.payload.get("images"))
    request.app.state.images.flush()
    return result
