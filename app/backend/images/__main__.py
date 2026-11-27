"""python -m backend.images backfill | backup FILE | restore FILE NEW_DIRECTORY | audit"""

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from backend.db import make_engine
from backend.images.service import ImageService
from backend.sync.config import SyncSettings


def audit(engine):
    """Logical per-table hashes prove all pre-existing data is preserved."""
    result = {}
    with closing(sqlite3.connect(str(engine.url.database))) as connection:
        for (name,) in connection.execute(
            "select name from sqlite_master where type='table' order by name"
        ):
            if name.startswith(("image_", "sqlite_")) or name == "alembic_version":
                continue
            rows = connection.execute(
                'select * from "' + name.replace('"', '""') + '"'
            ).fetchall()
            normalized = sorted(
                json.dumps(
                    row,
                    ensure_ascii=True,
                    default=lambda v: {"bytes_sha256": hashlib.sha256(v).hexdigest()},
                )
                for row in rows
            )
            result[name] = {
                "count": len(rows),
                "sha256": hashlib.sha256("\n".join(normalized).encode()).hexdigest(),
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["backfill", "backup", "restore", "audit"])
    parser.add_argument("paths", nargs="*")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if args.command == "restore":
        if len(args.paths) != 2:
            parser.error(
                "restore requires FILE NEW_DIRECTORY; stop the server before using restored data"
            )
        from backend.images.full_backup import restore_full

        database, images = restore_full(*args.paths)
        result = {"database": str(database), "images": str(images)}
    else:
        engine = make_engine()
        try:
            service = ImageService(engine, SyncSettings.default())
            if args.command == "backfill":
                result = service.backfill()
            elif args.command == "audit":
                result = audit(engine)
            else:
                if len(args.paths) != 1:
                    parser.error("backup requires a NEW archive path")
                from backend.images.full_backup import export_full

                result = {"backup": str(export_full(service, args.paths[0]))}
        finally:
            engine.dispose()
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    summary = {k: v for k, v in result.items() if k != "details"}
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
