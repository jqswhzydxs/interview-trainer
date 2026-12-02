"""Consistent SQLite snapshot + immutable images. Restore only into a NEW directory."""

import hashlib
import json
import sqlite3
import stat
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path
from uuid import uuid4

from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from backend.db import make_engine
from backend.images.models import ImageResource
from backend.images.storage import LocalImageStorage
from backend.knowledge.structure import schema_head as schema_head, validate_structure


def digest(data):
    return hashlib.sha256(data).hexdigest()


MINIMUM_READER = 'interview-study-reader-v4'
OLD_MINIMUM_READER = 'interview-study-reader-v3'
PATH_MINIMUM_READER = 'interview-study-reader-v5'


def reader_context(head):
    from backend.review.event_backup_v3 import CAPABILITIES
    if head == '0009':
        return dict(minimum_reader=OLD_MINIMUM_READER, required_capabilities=list(CAPABILITIES))
    if head == '0010':
        return dict(minimum_reader=MINIMUM_READER,
                    required_capabilities=[*CAPABILITIES, 'knowledge-relations-v1'])
    if head == '0011':
        return dict(minimum_reader=PATH_MINIMUM_READER,
                    required_capabilities=[*CAPABILITIES, 'knowledge-relations-v1', 'learning-path-goals-v2'])
    raise ValueError('ZIP v2 需要明确支持的 schema head')


def manifest_context(engine, head):
    from backend.review.registry import validate_profiles
    from backend.review.models import SchedulerProfile
    from backend.review.online import policy
    with Session(engine) as session:
        session.connection().exec_driver_sql('BEGIN')
        if validate_structure(session.connection()) != head:
            raise ValueError('完整备份声明与实际 schema 不一致')
        schema = inspect(session.connection())
        profiles = [dict(id=p.id, config=p.config, config_hash=p.config_hash) for p in session.scalars(select(SchedulerProfile).order_by(SchedulerProfile.id))] if schema.has_table('scheduler_profiles') else []
        validate_profiles(profiles)
        source_policy = policy(session)
        if schema.has_table('scheduler_profiles') and not any(p['id'] == source_policy['profile_id'] and p['config_hash'] == source_policy['profile_hash'] for p in profiles):
            raise ValueError('来源策略缺少已登记的完整配置')
        if head in ('0009', '0010', '0011'):
            from backend.review.event_backup_v3 import export
            export(session)
        elif schema.has_table('learning_events'):
            from backend.review.event_backup import export, validate
            validate(export(session))
        if head in ('0010', '0011'):
            from backend.knowledge.service import validate_snapshot
            validate_snapshot(session)
        if head == '0011':
            from backend.knowledge.goals import validate_snapshot as validate_goals
            validate_goals(session)
        return dict(schema_head=head, **(reader_context(head) if head in ('0009', '0010', '0011') else {}),
                    profiles=profiles, source_policy=source_policy)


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
            head = validate_structure(target)
            if target.execute('PRAGMA foreign_key_check').fetchone() is not None:
                raise ValueError('数据库备份外键校验失败')
        manifest = {
            "format": "interview-study-full",
            "version": 2 if head in ('0009', '0010', '0011') else 1,
            "database_sha256": digest(snapshot.read_bytes()),
            "images": [],
        }
        engine = make_engine("sqlite:///" + snapshot.as_posix())
        try:
            context = manifest_context(engine, head)
            if manifest['version'] == 2:
                manifest.update(context)
            staged = Path(folder) / "backup.zip"
            with (
                zipfile.ZipFile(staged, "w", compression=zipfile.ZIP_DEFLATED) as z,
                Session(engine) as session,
            ):
                manifest['database_sha256'] = digest(snapshot.read_bytes())
                z.write(snapshot, "study.db")
                rows = session.scalars(select(ImageResource)) if inspect(session.connection()).has_table('image_resources') else []
                for row in rows:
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
            for entry in entries:
                if stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1:
                    raise ValueError('完整备份不允许符号链接或加密文件')
            if z.getinfo("manifest.json").file_size > 10 * 1024**2:
                raise ValueError("备份清单过大")
            manifest = json.loads(z.read("manifest.json"))
            if manifest["format"] != "interview-study-full" or type(manifest['version']) is not int or manifest["version"] not in (1, 2):
                raise ValueError("完整备份格式无效")
            expected_fields = {'format', 'version', 'database_sha256', 'images'}
            if manifest['version'] == 2:
                expected_fields |= {'schema_head', 'minimum_reader', 'required_capabilities', 'profiles', 'source_policy'}
                if manifest.get('schema_head') not in ('0009', '0010', '0011') or any(
                    manifest.get(key) != value for key, value in reader_context(manifest['schema_head']).items()):
                    raise ValueError('完整备份需要未知 schema、能力或读取器')
            if set(manifest) != expected_fields or type(manifest['images']) is not list:
                raise ValueError('完整备份清单字段无效')
            image_keys = set()
            for image in manifest['images']:
                if type(image) is not dict or set(image) != {'key', 'sha256', 'size'} or type(image['key']) is not str or image['key'] in image_keys or type(image['size']) is not int or image['size'] < 0:
                    raise ValueError('完整备份图片清单无效或重复')
                image_keys.add(image['key'])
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
                    head = validate_structure(connection)
                    if connection.execute('PRAGMA foreign_key_check').fetchone() is not None:
                        raise ValueError('恢复数据库外键校验失败')
                    if manifest['version'] == 1 and (head > '0008' or connection.execute("select 1 from sqlite_master where type='table' and name='review_commands'").fetchone()):
                        raise ValueError('ZIP v1 不得携带新 schema 或类型事实')
                    if manifest['version'] == 2 and head != manifest['schema_head']:
                        raise ValueError('完整备份声明与实际 schema 不一致')
                    rows = connection.execute(
                        "select storage_key, sha256, size from image_resources"
                    ).fetchall() if connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='image_resources'").fetchone() else []
                expected_rows = {
                    (v["key"], v["sha256"], v["size"]) for v in manifest["images"]
                }
                if set(rows) != expected_rows:
                    raise ValueError("数据库图片关联与清单不一致")
                staged_engine = make_engine('sqlite:///' + db.as_posix())
                try:
                    context = manifest_context(staged_engine, head)
                    if manifest['version'] == 2 and any(manifest[k] != context[k] for k in context):
                        raise ValueError('完整备份配置或策略声明与数据库不一致')
                finally:
                    staged_engine.dispose()
                storage = LocalImageStorage(staged / "images")
                for value in manifest["images"]:
                    storage.path(value["key"])
                    data = z.read("images/" + value["key"])
                    if digest(data) != value["sha256"] or len(data) != value["size"]:
                        raise ValueError("图片哈希或大小校验失败")
                    storage.put(value["key"], data)
                # The marker belongs to this restoration, never to source authorization.
                position = z.fp.tell()
                z.fp.seek(0)
                archive_hash = hashlib.sha256()
                for chunk in iter(lambda: z.fp.read(1024 * 1024), b''):
                    archive_hash.update(chunk)
                z.fp.seek(position)
                marker = dict(schema_version=1, restore_id=str(uuid4()), archive_sha256=archive_hash.hexdigest(), status='pending', source_policy=context['source_policy'], confirmed_request_key=None)
                with closing(sqlite3.connect(str(db))) as connection:
                    if head == '0011':
                        # The new restore's context and pending marker commit
                        # together; source signatures never authorize new writes.
                        connection.execute('INSERT INTO app_settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                            ('learning-path:incarnation-v1', json.dumps(dict(schema_version=1, id=str(uuid4())))))
                    connection.execute('INSERT INTO app_settings(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value', ('review:restore-v1', json.dumps(marker, ensure_ascii=False)))
                    connection.commit()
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
