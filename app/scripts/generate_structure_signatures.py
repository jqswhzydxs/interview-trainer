"""Explicit offline release-tool: freeze schema hashes in a new public run folder.

Never called by export, restore or confirmation. Review/copy its result into the
packaged resource only when the corresponding frozen migration is approved.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
from contextlib import closing

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--through', choices=[f'{n:04d}' for n in range(1, 12)], required=True)
    parser.add_argument('--base-resource', type=Path,
                        help='Require every already-frozen head to match before extending the resource')
    args = parser.parse_args()
    folder = args.output_dir.resolve()
    allowed = (APP / 'artifacts/2a-implementation', APP / 'artifacts/2b-implementation')
    if not any(folder.is_relative_to(root) for root in allowed) or folder.exists():
        parser.error('a new directory under app/artifacts/2a-implementation or 2b-implementation is required')
    folder.mkdir(parents=True)
    from alembic import command
    from alembic.config import Config
    from backend.knowledge.structure import describe_structure
    path = folder / 'public-schema.db'
    os.environ['DATABASE_URL'] = 'sqlite:///' + path.as_posix()
    result = dict(format='interview-study-sqlite-structures-v1', heads={})
    for number in range(1, int(args.through) + 1):
        head = f'{number:04d}'
        command.upgrade(Config(str(APP / 'alembic.ini')), head)
        with closing(sqlite3.connect(path)) as connection:
            assert connection.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
            assert connection.execute('PRAGMA foreign_key_check').fetchall() == []
            result['heads'][head] = describe_structure(connection)
    if args.base_resource:
        baseline = json.loads(args.base_resource.read_text(encoding='utf-8'))
        if baseline.get('format') != result['format']:
            raise ValueError('unknown baseline resource format')
        for head, signature in baseline['heads'].items():
            if head not in result['heads'] or result['heads'][head] != signature:
                raise ValueError('frozen historical structure changed: ' + head)
    (folder / 'structure_signatures.json').write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    files = [*sorted((APP / 'backend/migrations/versions').glob('*.py')), APP / 'backend/images/models.py', Path(__file__), APP / 'backend/knowledge/structure.py']
    provenance = dict(created_at=datetime.now(timezone.utc).isoformat(), through=args.through,
        database=str(path), public_empty_database=True, runtime_generation=False,
        base_resource_sha256=hashlib.sha256(args.base_resource.read_bytes()).hexdigest() if args.base_resource else None,
        sources={str(p.relative_to(APP)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
    (folder / 'provenance.json').write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(dict(output=str(folder), heads=list(result['heads'])), ensure_ascii=False))


if __name__ == '__main__':
    main()
