"""Public 1C migration/backup/rollback drill, exclusively in a new explicit directory."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str)+'\n', encoding='utf-8')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(path):
    with closing(sqlite3.connect(path)) as conn:
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' AND name!='alembic_version'")]
        result = {}
        for table in sorted(tables):
            rows = conn.execute('SELECT * FROM "'+table.replace('"','""')+'"').fetchall()
            encoded = sorted(json.dumps(row, ensure_ascii=False, default=lambda v:v.hex() if isinstance(v,bytes) else str(v)) for row in rows)
            result[table] = dict(rows=len(rows), sha256=hashlib.sha256(json.dumps(encoded,ensure_ascii=False).encode()).hexdigest())
        return dict(tables=result, integrity=conn.execute('PRAGMA integrity_check').fetchone()[0], foreign_keys=conn.execute('PRAGMA foreign_key_check').fetchall())


def configure(folder):
    os.environ.update(DATABASE_URL='sqlite:///'+(folder/'study.db').as_posix(),
        NOTES_ROOT=(APP.parent/'examples/notes').as_posix(), NOTES_SYNC_CONFIG=(APP/'importer/notes.json').as_posix(),
        BANK_SNAPSHOT=(APP.parent/'examples/bank.json').as_posix(), IMAGE_ROOT=(folder/'images').as_posix())
    os.environ.pop('PROJECT_LINKS_FILE', None)


def prepare(folder, revision='head'):
    configure(folder)
    from alembic import command
    from alembic.config import Config
    from backend.db import make_engine, writing
    from importer.build import publish
    command.upgrade(Config(str(APP/'alembic.ini')), revision)
    engine = make_engine(os.environ['DATABASE_URL'])
    with writing(engine) as session: publish(session)
    with writing(engine) as session: assert publish(session)['reused']
    return engine


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--target-revision', choices=('0009', '0010', 'head'), default='head',
                        help='Keep the original 0009 branch explicit; head records its actual schema')
    args = parser.parse_args()
    folder = args.output_dir.resolve()
    if not any(folder.is_relative_to(APP / root) for root in ('artifacts/1c', 'artifacts/2a-implementation')) or folder.exists():
        parser.error('a NEW directory under app/artifacts/1c or app/artifacts/2a-implementation is required')
    folder.mkdir(parents=True)
    report = dict(started_at=datetime.now(timezone.utc).isoformat(), database=str(folder/'study.db'), nature='public-synthetic',
                  target_revision_requested=args.target_revision, checks=[])
    try:
        engine = prepare(folder, args.target_revision if args.prepare_only else '0008')
        if args.prepare_only:
            with engine.connect() as connection:
                report['schema_head'] = connection.exec_driver_sql('SELECT version_num FROM alembic_version').scalar()
            engine.dispose()
            save(folder/'prepared.json', report)
            print('PUBLIC_REVIEW_DB_READY', folder/'study.db')
            return
        from alembic import command
        from alembic.config import Config
        from sqlalchemy import select
        from sqlalchemy.orm import Session
        from fastapi.testclient import TestClient
        from backend.db import make_engine, writing
        from backend.main import create_app
        from backend.catalog.models import Question
        from backend.review import service
        from backend.review.facts import read_events, rebuild
        from backend.review.restore import is_pending
        from backend.images.full_backup import export_full, restore_full
        from backend.images.service import ImageService
        from backend.sync.config import SyncSettings
        cfg = Config(str(APP/'alembic.ini'))
        with writing(engine) as session:
            identity = session.scalar(select(Question.id).where(Question.active))
            service.act(session, identity, 'checkin')
        before = audit(folder/'study.db'); save(folder/'before-0008.json', before)
        command.upgrade(cfg, args.target_revision)
        with engine.connect() as connection:
            actual_head = connection.exec_driver_sql('SELECT version_num FROM alembic_version').scalar()
        report.update(schema_before='0008', schema_after=actual_head)
        after = audit(folder/'study.db'); save(folder/('after-' + actual_head + '.json'), after)
        assert all(after['tables'][t] == value for t,value in before['tables'].items())
        report['checks'].append('0008-to-' + actual_head + ' preserves every old table row/hash')
        command.downgrade(cfg, '0008'); command.upgrade(cfg, args.target_revision)
        report['checks'].append('empty additive tables downgrade and re-upgrade')
        with TestClient(create_app(engine)) as client:
            caps = client.get('/api/review/capabilities').json()
            def switch(kind):
                caps = client.get('/api/review/capabilities').json(); profile=caps['profiles'][kind]
                p=client.post('/api/review/policy/preview',json=dict(target_profile_id=profile['id'],target_profile_hash=profile['config_hash'],expected_policy_revision=caps['policy']['policy_revision']))
                p.raise_for_status(); p=p.json()
                response=client.post('/api/review/policy/confirm',json=dict(request_key=str(uuid4()),preview_token=p['preview_token'],preview_digest=p['preview_digest'],ack_loss_digest=p['loss_digest']))
                response.raise_for_status()
                return p
            switch('fsrs')
            state = client.get('/api/review/'+identity+'/state').json()
            response = client.post('/api/review/'+identity+'/ratings', json=dict(request_key=str(uuid4()),rating=3,
                observed_local_day=state['local_day'],expected_question_facts_hash=state['question_facts_hash'],expected_policy_revision=state['policy']['policy_revision']))
            response.raise_for_status()
            payload=client.get('/api/backup/export').json(); assert payload['version']==3
            save(folder/'source-v3.json',payload)
            with Session(engine) as session: original_events=read_events(session)
            second=folder/'merged'; second.mkdir(); target=prepare(second, args.target_revision)
            with TestClient(create_app(target)) as target_client:
                preview=target_client.post('/api/backup/preview',json=dict(payload=payload)).json()
                response=target_client.post('/api/backup/import',json=dict(payload=payload,digest=preview['digest'],target_digest=preview['target_digest']))
                response.raise_for_status()
                assert target_client.get('/api/review/policy').json()['profile_id']=='legacy-fixed-v1'
                saved=target_client.get('/api/backup/export').json()
                assert saved['learning']==payload['learning']
                save(folder/'merged-v3.json',saved)
            target.dispose(); configure(folder)
            report['checks'].append('JSON v3 command/config/event closure preserved; no source activation')
            before_rebuild = client.get('/api/review/'+identity+'/state').json()
            with writing(engine) as session: rebuild(session)
            assert client.get('/api/review/'+identity+'/state').json() == before_rebuild
            report['checks'].append('explicit C3 reconstruction preserves exact per-question state')
            archive=folder/'source.zip'
            export_full(client.app.state.images, archive)
            restored_db, restored_images=restore_full(archive,folder/'restored')
            restored=make_engine('sqlite:///'+restored_db.as_posix())
            os.environ['IMAGE_ROOT'] = str(restored_images)
            for attempt in range(2):
                with TestClient(create_app(restored)) as restored_client:
                    assert restored_client.post('/api/learning/navigate',json={'filters':{},'mode':'sequential'}).status_code==409
                    context=restored_client.get('/api/review/restore').json(); assert context['status']=='pending'
            with TestClient(create_app(restored)) as restored_client:
                response=restored_client.post('/api/review/restore/confirm',json=dict(request_key=str(uuid4()),restore_id=context['restore_id'],archive_sha256=context['archive_sha256']))
                response.raise_for_status(); assert not is_pending(restored)
                assert restored_client.get('/api/backup/export').json()['learning']==payload['learning']
            restored.dispose()
            configure(folder)
            report['checks'].append('ZIP v2 restores new directory; pending survives restarts; explicit confirmation rebuilds')
            try: command.downgrade(cfg,'0008')
            except RuntimeError as error:
                report['expected_downgrade_rejection']=str(error)
            else: raise AssertionError('new facts downgrade was accepted')
            switch('fixed')
            with Session(engine) as session: assert read_events(session)==original_events
            report['checks'].append('new facts schema downgrade refused; compatible fixed rollback retains all events')
        engine.dispose()
        report['backups']={p.relative_to(folder).as_posix():sha(p) for p in folder.rglob('before-*.db')}
        assert report['backups']
        report['final_audit']=audit(folder/'study.db')
        assert report['final_audit']['integrity']=='ok' and not report['final_audit']['foreign_keys']
        report.update(status='passed', archive_sha256=sha(archive), completed_at=datetime.now(timezone.utc).isoformat())
        save(folder/'report.json',report)
        print(json.dumps(report,ensure_ascii=False,default=str))
    except BaseException as error:
        report.update(status='failed',error_type=type(error).__name__,error=str(error))
        save(folder/'failure.json',report)
        raise


if __name__=='__main__': main()
