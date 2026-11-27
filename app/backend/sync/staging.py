"""Immutable/computed staging helpers.

The scan staging holds data that never changes for a run (manifest, parsed
candidates). The calculated preview (payload, report) is stored separately and
compressed, so saving a human decision writes a few megabytes instead of
re-serialising the whole staging object every time.
"""

import json
import zlib

CHANGE_FIELDS = (
    "kind",
    "risk",
    "question_uid",
    "title",
    "before",
    "after",
    "diff",
    "details",
)
ANOMALY_FIELDS = ("kind", "blocking", "resolved", "details")


def dumps(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def encode_payload(payload):
    return zlib.compress(dumps(payload), 6)


def decode_payload(blob):
    if not blob:
        return {}
    return json.loads(zlib.decompress(bytes(blob)).decode("utf-8"))


def sync_records(session, model, run_id, rows, fields):
    """Upsert records by their stable key and drop keys that disappeared.

    Returns ``(inserted, updated, deleted)`` for logging and tests. The records
    are addressed by ``key`` rather than deleted wholesale, so SQLite keeps the
    same rows and the frontend keeps the same stable identity.
    """

    from sqlalchemy import delete, select

    existing = {
        row.key: row
        for row in session.scalars(select(model).where(model.run_id == run_id))
    }
    wanted = {row["key"] for row in rows}
    inserted = updated = 0
    for row in rows:
        data = dict(row)
        key = data.pop("key")
        current = existing.get(key)
        if current is None:
            session.add(model(run_id=run_id, key=key, **data))
            inserted += 1
            continue
        changed = False
        for field in fields:
            if getattr(current, field) != data[field]:
                setattr(current, field, data[field])
                changed = True
        updated += 1 if changed else 0
    stale = [key for key in existing if key not in wanted]
    if stale:
        session.execute(
            delete(model).where(model.run_id == run_id, model.key.in_(stale))
        )
    return inserted, updated, len(stale)
