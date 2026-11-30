"""Full restore gate uses only explicit temporary databases and archives."""
import pytest


@pytest.mark.parametrize('path', ['/api/images/resolve?scope=question:public',
    '/api/imports/public-draft', '/api/imports/public-draft?preview=1',
    '/api/imports/public-draft/preview', '/api/imports/public-draft/items'])
def test_pending_gate_blocks_get_routes_with_persistent_side_effects(public_engine, path):
    from fastapi.testclient import TestClient
    from backend.main import create_app
    from backend.db import writing
    from backend.learning.models import AppSetting
    # A malformed marker is also fail-closed, including on a fresh process startup.
    with writing(public_engine) as session:
        session.add(AppSetting(key='review:restore-v1', value={'status':'pending'}))
    with TestClient(create_app(public_engine)) as client:
        assert client.get('/api/review/restore').status_code == 200
        response = client.get(path)
        assert response.status_code == 409, response.text
        assert response.json()['code'] == 'RESTORE_PENDING'


def test_restore_gate_survives_new_connection_and_rejects_malformed(public_engine):
    from sqlalchemy.orm import Session
    from backend.db import writing
    from backend.learning.models import AppSetting
    from backend.review.restore import is_pending, status
    assert not is_pending(public_engine)
    with writing(public_engine) as session:
        session.add(AppSetting(key='review:restore-v1', value={'status': 'confirmed'}))
    assert is_pending(public_engine)
    with Session(public_engine) as session:
        assert status(session)['status'] == 'invalid'


def test_full_restore_always_creates_fresh_pending_context(public_engine, tmp_path):
    from types import SimpleNamespace
    from sqlalchemy.orm import Session
    from backend.db import make_engine
    from backend.images.storage import LocalImageStorage
    from backend.images.full_backup import export_full, restore_full
    from backend.review.restore import status, confirm, is_pending
    service = SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path/'images'))
    archive = export_full(service, tmp_path/'study.zip')
    restored_db, _ = restore_full(archive, tmp_path/'restored')
    db = make_engine('sqlite:///' + restored_db.as_posix())
    try:
        assert is_pending(db)
        with Session(db) as session:
            context = status(session)
        assert context['status'] == 'pending'
        from backend.db import writing
        body = dict(request_key='restore-test', restore_id=context['restore_id'], archive_sha256=context['archive_sha256'])
        with writing(db) as session:
            assert confirm(session, body)['status'] == 'confirmed'
        assert not is_pending(db)
        with writing(db) as session:
            assert confirm(session, body)['replayed'] is True
        body['request_key'] = 'other'
        with writing(db) as session:
            with pytest.raises(ValueError):
                confirm(session, body)
    finally:
        db.dispose()


def test_failed_confirm_rolls_back_and_repeat_restore_gets_new_identity(public_engine, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from sqlalchemy.orm import Session
    from backend.db import make_engine, writing
    from backend.images.storage import LocalImageStorage
    from backend.images.full_backup import export_full, restore_full
    from backend.review import online
    from backend.review.restore import status, confirm, is_pending
    archive = export_full(SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path/'images')), tmp_path/'retry.zip')
    first, _ = restore_full(archive, tmp_path/'one')
    second, _ = restore_full(archive, tmp_path/'two')
    db, other = make_engine('sqlite:///' + first.as_posix()), make_engine('sqlite:///' + second.as_posix())
    try:
        with Session(db) as session:
            context = status(session)
        with Session(other) as session:
            assert status(session)['restore_id'] != context['restore_id']
            assert status(session)['archive_sha256'] == context['archive_sha256']
        body = dict(request_key='retry-confirm', restore_id=context['restore_id'], archive_sha256=context['archive_sha256'])
        original = online.rebuild_states
        def fail(session, **kwargs):
            raise RuntimeError('injected rebuild failure')
        monkeypatch.setattr(online, 'rebuild_states', fail)
        with pytest.raises(RuntimeError, match='injected'):
            with writing(db) as session:
                confirm(session, body)
        assert is_pending(db)
        monkeypatch.setattr(online, 'rebuild_states', original)
        with writing(db) as session:
            confirm(session, body)
        archive2 = export_full(SimpleNamespace(engine=db, storage=LocalImageStorage(tmp_path/'one'/'images')), tmp_path/'confirmed.zip')
        third, _ = restore_full(archive2, tmp_path/'three')
        third_db = make_engine('sqlite:///' + third.as_posix())
        try:
            assert is_pending(third_db)
            with Session(third_db) as session:
                assert status(session)['restore_id'] != context['restore_id']
                assert status(session)['confirmed_request_key'] is None
        finally:
            third_db.dispose()
    finally:
        db.dispose()
        other.dispose()


@pytest.mark.parametrize('mutation', ['old-version', 'capability', 'symlink'])
def test_full_zip_rejects_false_capabilities_old_label_and_symlinks(public_engine, tmp_path, mutation):
    import json
    import stat
    import zipfile
    from types import SimpleNamespace
    from backend.images.storage import LocalImageStorage
    from backend.images.full_backup import export_full, restore_full
    archive = export_full(SimpleNamespace(engine=public_engine, storage=LocalImageStorage(tmp_path/'images')), tmp_path/'valid.zip')
    damaged = tmp_path/'damaged.zip'
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(damaged, 'w') as target:
        for name in source.namelist():
            data = source.read(name)
            if name == 'manifest.json':
                manifest = json.loads(data)
                if mutation == 'old-version':
                    manifest = {k: manifest[k] for k in ('format', 'version', 'database_sha256', 'images')}
                    manifest['version'] = 1
                elif mutation == 'capability':
                    manifest['required_capabilities'].append('unrecognized')
                data = json.dumps(manifest).encode()
            info = zipfile.ZipInfo(name)
            if mutation == 'symlink' and name == 'study.db':
                info.create_system = 3
                info.external_attr = (stat.S_IFLNK | 0o777) << 16
            target.writestr(info, data)
    destination = tmp_path/'rejected'
    with pytest.raises(ValueError):
        restore_full(damaged, destination)
    assert not destination.exists()
