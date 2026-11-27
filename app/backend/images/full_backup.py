"""Consistent SQLite snapshot + immutable images. Restore only into a NEW directory."""

import hashlib
import json
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db import make_engine
from backend.images.models import ImageResource
from backend.images.storage import LocalImageStorage


def digest(data):
    return hashlib.sha256(data).hexdigest()


def export_full(service, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise ValueError("备份文件已存在，请使用新文件名")
    with tempfile.TemporaryDirectory(
        dir=destination.parent, prefix="full-backup-"
    ) as folder:
        snapshot = Path(folder) / "study.db"
        with (
            closing(sqlite3.connect(str(service.engine.url.database))) as source,
            closing(sqlite3.connect(str(snapshot))) as target,
        ):
            source.backup(target)
            if target.execute("pragma integrity_check").fetchone()[0] != "ok":
                raise ValueError("数据库备份完整性校验失败")
        manifest = {
            "format": "interview-study-full",
            "version": 1,
            "database_sha256": digest(snapshot.read_bytes()),
            "images": [],
        }
        engine = make_engine("sqlite:///" + snapshot.as_posix())
        try:
            staged = Path(folder) / "backup.zip"
            with (
                zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED) as z,
                Session(engine) as session,
            ):
                z.write(snapshot, "study.db")
                for row in session.scalars(select(ImageResource)):
                    data = (
                        row.pending_bytes
                        if row.pending_bytes is not None
                        else service.storage.read(row.storage_key)
                    )
                    if digest(data) != row.sha256:
                        raise ValueError("备份图片校验失败：" + row.id)
                    z.writestr("images/" + row.storage_key, data)
                    manifest["images"].append(
                        {
                            "key": row.storage_key,
                            "sha256": row.sha256,
                            "size": len(data),
                        }
                    )
                z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
            staged.rename(destination)
        finally:
            engine.dispose()
    return destination


def restore_full(archive, destination):
    destination = Path(destination).resolve()
    if destination.exists():
        raise ValueError("恢复目录必须是尚不存在的新目录，避免覆盖现有数据")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(archive) as z:
            entries = z.infolist()
            if len(entries) > 50002 or sum(i.file_size for i in entries) > 2 * 1024**3:
                raise ValueError("完整备份超过文件数量或 2 GB 解压限制")
            if len({i.filename for i in entries}) != len(entries):
                raise ValueError("备份含重复文件")
            if z.getinfo("manifest.json").file_size > 10 * 1024**2:
                raise ValueError("备份清单过大")
            manifest = json.loads(z.read("manifest.json"))
            if manifest["format"] != "interview-study-full" or manifest["version"] != 1:
                raise ValueError("完整备份格式无效")
            expected = {
                "manifest.json",
                "study.db",
                *("images/" + v["key"] for v in manifest["images"]),
            }
            if set(z.namelist()) != expected:
                raise ValueError("备份文件与清单不一致")
            with tempfile.TemporaryDirectory(
                dir=destination.parent, prefix="restore-"
            ) as folder:
                staged = Path(folder) / "data"
                staged.mkdir()
                db = staged / "study.db"
                db_data = z.read("study.db")
                if digest(db_data) != manifest["database_sha256"]:
                    raise ValueError("数据库哈希校验失败")
                db.write_bytes(db_data)
                with closing(sqlite3.connect(str(db))) as connection:
                    if (
                        connection.execute("pragma integrity_check").fetchone()[0]
                        != "ok"
                    ):
                        raise ValueError("恢复数据库完整性校验失败")
                    rows = connection.execute(
                        "select storage_key, sha256, size from image_resources"
                    ).fetchall()
                expected_rows = {
                    (v["key"], v["sha256"], v["size"]) for v in manifest["images"]
                }
                if set(rows) != expected_rows:
                    raise ValueError("数据库图片关联与清单不一致")
                storage = LocalImageStorage(staged / "images")
                for value in manifest["images"]:
                    storage.path(value["key"])
                    data = z.read("images/" + value["key"])
                    if digest(data) != value["sha256"] or len(data) != value["size"]:
                        raise ValueError("图片哈希或大小校验失败")
                    storage.put(value["key"], data)
                # Commit by renaming only after all checks. No existing tree is moved/deleted.
                staged.rename(destination)
    except (
        zipfile.BadZipFile,
        KeyError,
        TypeError,
        sqlite3.DatabaseError,
        OSError,
    ) as e:
        raise ValueError("完整备份无效或恢复失败：" + str(e)) from e
    return destination / "study.db", destination / "images"
