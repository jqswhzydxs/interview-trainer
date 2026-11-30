# ruff: noqa: F811 -- imported pytest fixture names are used as test arguments
import io
import zipfile

import pytest

# Small valid PNG fixtures, generated entirely offline.
from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_sync import sync_app  # noqa: F401 - pytest fixture


def png(color="red"):
    out = io.BytesIO()
    Image.new("RGB", (120, 60), color).save(out, format="PNG")
    return out.getvalue()


PNG = png()


def archive(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return out.getvalue()


def test_local_references_ownership_and_repeat(sync_app):
    from backend.images.models import ImageReference, ImageResource
    from backend.images.service import ImageService

    app = sync_app["app"]
    service = ImageService(sync_app["db"], app.state.sync.settings)
    notes = app.state.sync.settings.notes_root
    (notes / "目录 空格").mkdir()
    (notes / "目录 空格" / "图.png").write_bytes(PNG)
    content = '![中文](<目录%20空格/图.png>)\n\n![引用][图]\n\n<img src="目录 空格/图.png">\n\n[图]: <目录%20空格/图.png>'
    first = service.register_local("test:first", content, "Java.md")
    assert first["success"] == 2, first
    again = service.register_local("test:first", content, "Java.md")
    assert again["existing"] == 2 and again["success"] == 0
    service.register_local("test:second", content, "Java.md")
    with Session(sync_app["db"]) as s:
        assert s.scalar(select(func.count()).select_from(ImageResource)) == 1
        assert s.scalar(select(func.count()).select_from(ImageReference)) == 4
    data = service.resolve("test:first")
    assert data["references"]["目录 空格/图.png"]["url"].startswith("/api/images/img-")
    assert "[图]" in data["definitions"] or "[图".upper() in data["definitions"]


def test_missing_remote_invalid_are_not_loaded(sync_app):
    from backend.images.service import ImageService

    service = ImageService(sync_app["db"], sync_app["app"].state.sync.settings)
    notes = service.settings.notes_root
    (notes / "bad.png").write_text("not an image")
    stats = service.register_local(
        "test:bad",
        "![x](absent.png) ![y](../outside.png) ![z](https://evil.test/t.png) ![b](bad.png)",
        "Java.md",
    )
    assert stats["missing"] == 1 and stats["failed"] == 3
    refs = service.resolve("test:bad")["references"]
    assert all(not r.get("url") and r["reason"] for r in refs.values())


def test_zip_selection_and_security(sync_app):
    from backend.images.packages import read_package

    parsed = read_package(
        archive({"甲/a.md": "![x](图.png)", "甲/图.png": PNG, "乙/a.md": "# B"})
    )
    assert parsed.markdowns == ["乙/a.md", "甲/a.md"] or set(parsed.markdowns) == {
        "甲/a.md",
        "乙/a.md",
    }
    for name in [
        "../escape.png",
        "/absolute.png",
        "C:/bad.png",
        "a/../../bad.png",
        "a\\..\\bad.png",
    ]:
        with pytest.raises(ValueError):
            read_package(archive({name: PNG, "a.md": "# A"}))
    with pytest.raises(ValueError):
        read_package(archive({"a.md": "# A", "bad.exe": b"bad"}))


def test_zip_catalog_preview_publish_repeat_and_snapshot(sync_app):
    from test_ai_import import FakeProvider, accept, get, knowledge, publish

    from backend.catalog.models import QuestionSource

    client, app = sync_app["client"], sync_app["app"]
    text = "# Java\n\n## 什么是锁？\n互斥保护共享资源。\n\n![图][图示]\n\n[图示]: <../图片/同名.png>\n"
    item = knowledge()
    item.update(
        answer="互斥保护共享资源。\n\n![图][图示]",
        source_end_line=6,
        source_excerpt="## 什么是锁？\n互斥保护共享资源。\n\n![图][图示]",
    )
    app.state.imports.provider = FakeProvider([item])
    env = dict(sync_app, imports=app.state.imports)
    uploaded = client.post(
        "/api/images/packages",
        content=archive(
            {"章节/问题.md": text, "图片/同名.png": PNG, "另一个.md": "# B"}
        ),
    )
    assert uploaded.status_code == 201, uploaded.text
    pack = uploaded.json()
    assert len(pack["markdowns"]) == 2
    assert (
        client.post(
            f"/api/images/packages/{pack['id']}/import", json={"markdown": "unknown.md"}
        ).status_code
        == 422
    )
    body = {"markdown": "章节/问题.md"}
    created = client.post(f"/api/images/packages/{pack['id']}/import", json=body)
    assert created.status_code == 201, created.text
    run = created.json()
    assert (
        client.post(f"/api/images/packages/{pack['id']}/import", json=body).json()["id"]
        == run["id"]
    )
    data = client.get("/api/images/resolve", params={"scope": run["scope"]}).json()
    image = next(r["url"] for r in data["references"].values() if r.get("url"))
    assert client.get(image).content == PNG
    assert "self" in client.get(image).headers["content-security-policy"]
    client.post(f"/api/imports/{run['id']}/parse").raise_for_status()
    app.state.imports.futures[run["id"]].result(20)
    run = accept(env, get(env, run))
    result = publish(env, run)
    assert result.status_code == 200, result.text
    with Session(sync_app["db"]) as s:
        source_id = s.scalar(
            select(QuestionSource.id)
            .where(QuestionSource.version_id == result.json()["target_version"])
            .order_by(QuestionSource.id.desc())
        )
    resolved = client.get(
        "/api/images/resolve", params={"scope": f"source:{source_id}"}
    )
    assert resolved.status_code == 200, resolved.text
    assert any(r.get("url") == image for r in resolved.json()["references"].values()), (
        resolved.json()
    )
    before = app.state.images.backfill()
    after = app.state.images.backfill()
    assert after["success"] == 0 and after["existing"] > 0, (before, after)


def test_image_backup_roundtrip_and_validation(sync_app):
    from backend.db import writing
    from backend.images.models import ImageContext, ImageReference, ImageResource

    client, service = sync_app["client"], sync_app["app"].state.images
    (sync_app["notes"] / "图.png").write_bytes(PNG)
    from backend.catalog.models import QuestionSource

    with writing(sync_app["db"]) as s:
        source = s.scalar(select(QuestionSource))
        source.markdown = source.raw_markdown = "![图](图.png)"
        scope = "source:" + str(source.id)
    service.resolve(scope)
    payload = client.get("/api/backup/export").json()
    assert payload["images"]["resources"]
    with writing(sync_app["db"]) as s:
        for model in (ImageReference, ImageContext, ImageResource):
            s.query(model).delete()
    for path in service.storage.root.rglob("*.png"):
        path.unlink()
    preview = client.post("/api/backup/preview", json={"payload": payload})
    assert preview.status_code == 200, preview.text
    restored = client.post(
        "/api/backup/import",
        json={"payload": payload, "digest": preview.json()["digest"], "target_digest": preview.json().get('target_digest')},
    )
    assert restored.status_code == 200, restored.text
    url = service.resolve(scope)["references"]["图.png"]["url"]
    assert client.get(url).content == PNG
    payload["images"]["resources"][0]["data"] = "eA=="
    assert (
        client.post("/api/backup/preview", json={"payload": payload}).status_code == 422
    )


def test_same_name_different_directories_and_full_backup(sync_app, tmp_path):
    from backend.images.full_backup import export_full, restore_full

    service = sync_app["app"].state.images
    for folder, color in [("甲", "red"), ("乙", "blue")]:
        (sync_app["notes"] / folder).mkdir()
        (sync_app["notes"] / folder / "同名.png").write_bytes(png(color))
        service.register_local("test:" + folder, "![图](同名.png)", folder + "/原文.md")
    first = service.resolve("test:甲")["references"]["同名.png"]["url"]
    second = service.resolve("test:乙")["references"]["同名.png"]["url"]
    assert first != second
    backup = tmp_path / "full.zip"
    export_full(service, backup)
    db, images = restore_full(backup, tmp_path / "restored")
    from backend.db import make_engine
    from backend.images.service import ImageService
    from backend.images.storage import LocalImageStorage

    engine = make_engine("sqlite:///" + db.as_posix())
    try:
        restored = ImageService(engine, service.settings, LocalImageStorage(images))
        assert restored.resolve("test:甲")["references"]["同名.png"]["url"] == first
        assert restored.resource(first.split("/")[-1])[0] == png("red")
        with pytest.raises(ValueError):
            restore_full(backup, tmp_path / "restored")
    finally:
        engine.dispose()


def test_zip_resume_preview_confirm_keeps_independent_images(sync_app):
    from test_resume_question_imports import QuestionProvider

    client, app = sync_app["client"], sync_app["app"]
    provider = QuestionProvider()
    text = "# 图片题\n### 什么是事务？\n事务保持一致性。\n\n![图](图.png)\n"
    provider.items_override = [
        {
            "title": "什么是事务？",
            "answer": "事务保持一致性。\n\n![图](图.png)",
            "source_start_line": 2,
            "source_end_line": 5,
            "directory_path": ["Java"],
        }
    ]
    app.state.resumes.provider = provider
    results = []
    for color in ("red", "blue"):
        data = archive({"目录/题.md": text, "目录/图.png": png(color)})
        package = client.post("/api/images/packages", content=data).json()
        selected = client.post(
            f"/api/images/packages/{package['id']}/import",
            json={"markdown": "目录/题.md", "target": "resume"},
        )
        assert selected.status_code == 201, selected.text
        run = selected.json()
        app.state.resumes.futures["import:" + run["id"]].result(15)
        draft = client.get("/api/resume-question-imports/" + run["id"]).json()
        assert draft["status"] == "ready", draft
        urls = client.get("/api/images/resolve", params={"scope": run["scope"]}).json()[
            "references"
        ]
        url = urls["图.png"]["url"]
        result = client.post(
            "/api/resume-question-imports/" + run["id"] + "/confirm",
            json={
                "items": [
                    {"id": i["id"], "title": i["title"], "answer": i["answer"]}
                    for i in draft["items"]
                ]
            },
        )
        assert result.status_code == 200, result.text
        question = result.json()["questions"][0]
        resolved = client.get(
            "/api/images/resolve", params={"scope": "resume-question:" + question["id"]}
        ).json()
        assert resolved["references"]["图.png"]["url"] == url
        assert client.get(url).content == png(color)
        assert question["answer"] == provider.items_override[0]["answer"]
        raw = client.get(
            "/api/images/resolve", params={"scope": "resume:" + result.json()["id"]}
        ).json()
        assert raw["references"]["图.png"]["url"] == url
        results.append((draft["id"], url))
    assert results[0][0] != results[1][0] and results[0][1] != results[1][1]


def test_zip_limits_symlinks_and_invalid_images(monkeypatch):
    import stat

    from backend.images import packages

    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as z:
        info = zipfile.ZipInfo("link.png")
        info.create_system = 3
        info.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(info, "outside.png")
        z.writestr("a.md", "# A")
    with pytest.raises(ValueError, match="符号链接"):
        packages.read_package(data.getvalue())
    with pytest.raises(ValueError):
        packages.read_package(archive({"a.md": "# A", "fake.png": b"not an image"}))
    monkeypatch.setattr(packages, "MAX_FILES", 2)
    with pytest.raises(ValueError, match="500"):
        packages.read_package(archive({"a.md": "# A", "b.md": "# B", "c.md": "# C"}))
    monkeypatch.setattr(packages, "MAX_TOTAL", 2)
    with pytest.raises(ValueError, match="解压总量"):
        packages.read_package(archive({"a.md": "# AA"}))


def test_backfill_repairs_lost_managed_file(sync_app):
    service = sync_app["app"].state.images
    (sync_app["notes"] / "图.png").write_bytes(PNG)
    service.register_local("test:repair", "![图](图.png)", "Java.md")
    url = service.resolve("test:repair")["references"]["图.png"]["url"]
    for p in service.storage.root.rglob("*.png"):
        p.unlink()
    stats = service.register_local("test:repair", "![图](图.png)", "Java.md")
    assert stats["success"] == 1 and service.resource(url.split("/")[-1])[0] == PNG


def test_historical_document_never_uses_a_future_image_import(sync_app):
    from backend.ai.models import ImportRun
    from backend.catalog.models import BankVersion, SourceDocument
    from backend.db import writing

    client = sync_app["client"]
    runs = []
    for color in ("red", "blue"):
        package = client.post(
            "/api/images/packages",
            content=archive({"a.md": "![图](图.png)", "图.png": png(color)}),
        ).json()
        body = {"markdown": "a.md"}
        if runs:
            body["document_id"] = runs[0]["document_id"]
        run = client.post(
            f"/api/images/packages/{package['id']}/import", json=body
        ).json()
        runs.append(client.get("/api/imports/" + run["id"]).json())
    with writing(sync_app["db"]) as s:
        for n in (1, 2, 3):
            s.add(
                BankVersion(
                    id=f"image-v{n}",
                    created_at=f"2026-11-27T0{n}:00:00+00:00",
                    report={},
                )
            )
        s.flush()
        for run, n in zip(runs, (1, 3)):
            row = s.get(ImportRun, run["id"])
            row.status, row.target_version = "published", f"image-v{n}"
        s.add(
            SourceDocument(
                id="historical-images",
                path="a.md",
                content_hash=runs[0]["sha256"],
                version_id="image-v2",
                document_uid=runs[0]["document_id"],
            )
        )
    resolved = sync_app["app"].state.images.resolve("document:historical-images")
    url = resolved["references"]["图.png"]["url"]
    assert client.get(url).content == png("red")


def test_json_restore_rejects_reused_integer_source_ids(sync_app):
    from backend.catalog.models import QuestionSource
    from backend.db import writing
    from backend.images.backup import export_images, restore_images
    from backend.images.models import ImageContext, ImageReference, ImageResource

    service = sync_app["app"].state.images
    (sync_app["notes"] / "图.png").write_bytes(PNG)
    with writing(sync_app["db"]) as s:
        source = s.scalar(select(QuestionSource))
        source.markdown = source.raw_markdown = "![图](图.png)"
        scope = "source:" + str(source.id)
    service.resolve(scope)
    with Session(sync_app["db"]) as s:
        payload = export_images(s, service.storage)
    for c in payload["contexts"]:
        if c["id"] == scope:
            c["document_id"] = "different-library-document"
    with writing(sync_app["db"]) as s:
        for model in (ImageReference, ImageContext, ImageResource):
            s.query(model).delete()
        result = restore_images(s, payload)
        assert result["contextsSkipped"] >= 1
        assert s.get(ImageContext, scope) is None


def test_json_export_is_consistent_during_another_import(sync_app, monkeypatch):
    from backend.images.backup import validate_images

    service = sync_app["app"].state.images
    for filename, color in [("a.png", "red"), ("b.png", "blue")]:
        (sync_app["notes"] / filename).write_bytes(png(color))
    service.register_local("test:one", "![图](a.png)", "Java.md")
    original = service.storage.read
    fired = False

    def concurrent_read(key):
        nonlocal fired
        if not fired:
            fired = True
            service.register_local("test:two", "![图](b.png)", "Java.md")
        return original(key)

    monkeypatch.setattr(service.storage, "read", concurrent_read)
    response = sync_app["client"].get("/api/backup/export")
    assert response.status_code == 200, response.text
    payload = response.json()["images"]
    assert (
        len(payload["resources"])
        == len(payload["contexts"])
        == len(payload["references"])
        == 1
    )
    validate_images(payload)


def test_zip_backfill_recovers_from_retained_archive(sync_app):
    client, service = sync_app["client"], sync_app["app"].state.images
    package = client.post(
        "/api/images/packages",
        content=archive({"a.md": "![图](图.png)", "图.png": PNG}),
    ).json()
    run = client.post(
        f"/api/images/packages/{package['id']}/import", json={"markdown": "a.md"}
    ).json()
    url = service.resolve(run["scope"])["references"]["图.png"]["url"]
    for p in service.storage.root.rglob("*.png"):
        p.unlink()
    stats = service.backfill()
    assert stats["success"] >= 1
    assert service.resolve(run["scope"])["references"]["图.png"]["url"] == url
    assert client.get(url).content == PNG
