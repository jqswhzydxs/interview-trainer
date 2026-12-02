"""Exact SQLite structures frozen from explicitly migrated public databases.

Runtime validation never invokes Alembic or uses mutable ORM metadata as a
historical schema definition. DDL tokens preserve literals and constraints;
PRAGMAs independently cover columns, keys, indexes and foreign keys.
"""
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from sqlalchemy.exc import SQLAlchemyError

KNOWN_HEADS = tuple(f'{n:04d}' for n in range(1, 12))
RESOURCE = Path(__file__).with_name('structure_signatures.json')
_TOKENS = re.compile(r"'(?:(?:'')|[^'])*'|\"(?:(?:\"\")|[^\"])*\"|`[^`]*`|\[[^\]]*\]|[A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+)?|[^\s]", re.DOTALL)


def _rows(connection, sql):
    if hasattr(connection, 'exec_driver_sql'):
        return [list(row) for row in connection.exec_driver_sql(sql).fetchall()]
    return [list(row) for row in connection.execute(sql).fetchall()]


def _quote(name):
    return '"' + name.replace('"', '""') + '"'


def _ddl(value):
    if value is None:
        return None
    # SQLite rewrites identifier quoting on ALTER TABLE. Those spellings have
    # identical meaning; string literals (including trigger messages) stay exact.
    result = []
    for token in _TOKENS.findall(value):
        if token.startswith('"'):
            token = token[1:-1].replace('""', '"').casefold()
        elif token.startswith(('`', '[')):
            token = token[1:-1].casefold()
        elif not token.startswith("'"):
            token = token.casefold()
        result.append(token)
    return result


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def describe_structure(connection):
    """Read actual sqlite_master plus complete key/column/index metadata."""
    objects = {}
    for kind, name, table, sql in _rows(connection,
            "SELECT type,name,tbl_name,sql FROM sqlite_master ORDER BY type,name"):
        item = dict(type=kind, name=name, table=table, ddl=_ddl(sql))
        if kind == 'table':
            item['columns'] = _rows(connection, 'PRAGMA table_xinfo(' + _quote(name) + ')')
            item['foreign_keys'] = sorted(_rows(connection, 'PRAGMA foreign_key_list(' + _quote(name) + ')'))
            indexes = []
            for row in _rows(connection, 'PRAGMA index_list(' + _quote(name) + ')'):
                # seq is enumeration order, not schema meaning.
                indexes.append(dict(name=row[1], unique=row[2], origin=row[3], partial=row[4],
                    columns=_rows(connection, 'PRAGMA index_xinfo(' + _quote(row[1]) + ')')))
            item['indexes'] = sorted(indexes, key=lambda index: index['name'])
        objects[kind + ':' + name] = _hash(item)
    return dict(objects=objects, sha256=_hash(objects))


def schema_head(connection):
    try:
        rows = _rows(connection, 'SELECT version_num FROM alembic_version')
    except (sqlite3.DatabaseError, SQLAlchemyError) as error:
        raise ValueError('完整备份缺少可验证 schema head') from error
    if len(rows) != 1 or rows[0][0] not in KNOWN_HEADS:
        raise ValueError('完整备份 schema head 未受支持')
    return rows[0][0]


def validate_structure(connection):
    """Fail closed on extra/missing/changed objects, even with an old head label."""
    head = schema_head(connection)
    resource = json.loads(RESOURCE.read_text(encoding='utf-8'))
    if resource.get('format') != 'interview-study-sqlite-structures-v1' or head not in resource.get('heads', {}):
        raise ValueError('完整备份 schema 结构签名未受支持')
    expected = resource['heads'][head]
    actual = describe_structure(connection)
    if actual != expected:
        changed = sorted(name for name in set(expected['objects']) | set(actual['objects'])
                         if expected['objects'].get(name) != actual['objects'].get(name))
        raise ValueError('数据库真实 schema 结构与声明版本不一致：' + ', '.join(changed[:12]))
    return head
