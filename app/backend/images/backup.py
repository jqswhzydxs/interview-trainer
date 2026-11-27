"""Portable image extension for v1 learning backups (old v1 files remain valid)."""

import base64

from sqlalchemy import select

from backend.images.models import ImageContext, ImageReference, ImageResource
from backend.images.service import sha
from backend.images.storage import inspect_image


def columns(row):
    return {c.name: getattr(row, c.name) for c in row.__table__.columns}


def export_images(session, storage):
    resources = []
    for row in session.scalars(select(ImageResource)):
        value = columns(row)
        value.pop("pending_bytes")
        try:
            data = (
                row.pending_bytes
                if row.pending_bytes is not None
                else storage.read(row.storage_key)
            )
        except OSError:
            raise ValueError("无法备份缺失的图片文件：" + row.id) from None
        if sha(data) != row.sha256:
            raise ValueError("图片校验失败，无法生成完整备份：" + row.id)
        value["data"] = base64.b64encode(data).decode("ascii")
        resources.append(value)
    return {
        "version": 1,
        "resources": resources,
        "contexts": [columns(c) for c in session.scalars(select(ImageContext))],
        "references": [columns(r) for r in session.scalars(select(ImageReference))],
    }


def validate_images(payload):
    if payload is None:
        return None
    try:
        if payload["version"] != 1:
            raise ValueError("图片备份版本不支持")
        resources, contexts, references = (
            payload["resources"],
            payload["contexts"],
            payload["references"],
        )
        if (
            not all(isinstance(v, list) for v in (resources, contexts, references))
            or len(resources) > 10000
            or len(contexts) > 100000
            or len(references) > 200000
        ):
            raise ValueError("图片备份数量超过限制")
        clean, ids, scopes, total = [], set(), set(), 0
        for value in resources:
            data = base64.b64decode(value["data"], validate=True)
            total += len(data)
            if total > 300 * 1024 * 1024:
                raise ValueError("JSON 图片备份超过 300 MB，请使用完整备份包")
            mime, ext, width, height = inspect_image(data)
            digest = sha(data)
            if (
                value["id"] != "img-" + digest
                or value["sha256"] != digest
                or value["size"] != len(data)
                or value["id"] in ids
            ):
                raise ValueError("图片备份哈希、大小或 ID 无效")
            ids.add(value["id"])
            clean.append(
                {
                    "id": value["id"],
                    "owner_key": value.get("owner_key", "local"),
                    "storage_key": f"{digest[:2]}/{digest}.{ext}",
                    "sha256": digest,
                    "size": len(data),
                    "width": width,
                    "height": height,
                    "mime": mime,
                    "created_at": value["created_at"],
                    "pending_bytes": data,
                }
            )
        for value in contexts:
            if (
                value["id"] in scopes
                or len(value["id"]) > 200
                or len(value["definitions"]) > 2_000_000
            ):
                raise ValueError("图片来源重复或格式无效")
            if set(value) != {c.name for c in ImageContext.__table__.columns}:
                raise ValueError("图片来源字段无效")
            if value["owner_type"] + ":" + value["owner_id"] != value["id"]:
                raise ValueError("图片归属 ID 不一致")
            scopes.add(value["id"])
        links = set()
        for value in references:
            if (
                value["context_id"] not in scopes
                or value["resource_id"]
                and value["resource_id"] not in ids
                or value["id"]
                != "ref-" + sha(value["context_id"] + "\0" + value["reference"])
                or value["id"] in links
                or len(value["reference"]) > 16000
                or set(value) != {c.name for c in ImageReference.__table__.columns}
                or value["status"] not in ("ready", "missing", "unsupported", "failed")
                or (value["status"] == "ready" and not value["resource_id"])
            ):
                raise ValueError("图片引用关联无效")
            links.add(value["id"])
        return {"resources": clean, "contexts": contexts, "references": references}
    except (KeyError, TypeError, UnicodeError) as e:
        raise ValueError("图片备份结构无效") from e


def restore_images(session, payload):
    clean = validate_images(payload)
    if clean is None:
        return
    for value in clean["resources"]:
        row = session.get(ImageResource, value["id"])
        if row is None:
            session.add(ImageResource(**value))
        else:
            # Preserve IDs, and repair missing disk files using the committed outbox.
            row.pending_bytes = value["pending_bytes"]
    session.flush()
    accepted = set()
    for value in clean["contexts"]:
        from types import SimpleNamespace

        from backend.images.provenance import matches_owner

        if not matches_owner(session, SimpleNamespace(**value)):
            continue
        row = session.get(ImageContext, value["id"])
        if row is None:
            session.add(ImageContext(**value))
            accepted.add(value["id"])
        elif row.content_hash == value["content_hash"]:
            accepted.add(value["id"])
        # Existing edited contexts win, as with existing learning progress.
    session.flush()
    for value in clean["references"]:
        if value["context_id"] not in accepted:
            continue
        row = session.get(ImageReference, value["id"])
        if row is None:
            session.add(ImageReference(**value))
        elif row.status != "ready":
            row.resource_id, row.status, row.reason = (
                value["resource_id"],
                value["status"],
                value["reason"],
            )
    return {
        "resources": len(clean["resources"]),
        "contextsRestored": len(accepted),
        "contextsSkipped": len(clean["contexts"]) - len(accepted),
    }
