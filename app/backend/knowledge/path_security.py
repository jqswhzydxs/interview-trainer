"""HMAC context and global durable key guard. No secret is persisted or logged."""
import base64
from hashlib import sha256
import hmac
import json
import os
import re
from uuid import UUID
from sqlalchemy import inspect
from backend.learning.models import AppSetting
from .path_errors import PathError, require_path
from .path_models import CommandKey

INCARNATION_KEY = 'learning-path:incarnation-v1'


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def key_digest(key):
    require_path(type(key) is str and 1 <= len(key) <= 200, 'INVALID_REQUEST_KEY')
    return sha256(key.encode('utf-8')).hexdigest()


def new_key_valid(key):
    try:
        parsed = UUID(key)
        return parsed.version == 4 and str(parsed) == key
    except (ValueError, AttributeError, TypeError):
        return False


def available(session):
    schema = inspect(session.connection())
    present = schema.has_table('learning_path_command_keys')
    if not present and schema.has_table('alembic_version'):
        head = session.connection().exec_driver_sql('SELECT version_num FROM alembic_version').scalar()
        require_path(head is None or head < '0011', 'REQUEST_GUARD_UNAVAILABLE', 503)
    return present


def lookup(session, key):
    if not available(session):
        return None
    row = session.get(CommandKey, key_digest(key))
    if row is not None:
        require_path(row.guard_schema == 1 and row.state in ('live', 'retired'), 'REQUEST_GUARD_INVALID', 503)
    return row


def reject_reserved(session, key):
    """Existing command domains call this before idempotent result lookup."""
    if key is None:
        return
    row = lookup(session, key)
    if row:
        raise PathError('REQUEST_KEY_RETIRED' if row.state == 'retired' else 'REQUEST_CONFLICT', 409)


def incarnation(session):
    row = session.get(AppSetting, INCARNATION_KEY)
    value = row.value if row else None
    require_path(type(value) is dict and set(value) == {'schema_version', 'id'}
                 and type(value['schema_version']) is int and value['schema_version'] == 1
                 and new_key_valid(value['id']), 'CONTEXT_UNAVAILABLE', 409)
    return value['id']


def signing_config():
    secret, identity = os.getenv('LEARNING_PATH_CURSOR_SECRET', ''), os.getenv('LEARNING_PATH_KEY_ID', '')
    require_path(bool(re.fullmatch(r'[0-9a-fA-F]{64,256}', secret)) and len(secret) % 2 == 0
                 and bool(re.fullmatch(r'[A-Za-z0-9._-]{1,80}', identity)), 'SIGNING_NOT_CONFIGURED', 409)
    return identity, bytes.fromhex(secret)


def _encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def _decode(text):
    require_path(type(text) is str and bool(re.fullmatch(r'[A-Za-z0-9_-]+', text)), 'CURSOR_INVALID', 400)
    try:
        raw = base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
    except (ValueError, TypeError) as error:
        raise PathError('CURSOR_INVALID', 400) from error
    require_path(_encode(raw) == text, 'CURSOR_INVALID', 400)
    return raw


def _pairs(pairs):
    value = {}
    for name, item in pairs:
        require_path(name not in value, 'CURSOR_INVALID', 400)
        value[name] = item
    return value


def unsigned_payload(token):
    """Structural decoding for archived receipts; grants no execution authority."""
    require_path(type(token) is str and len(token) <= 131072 and token.count('.') == 1, 'CURSOR_INVALID', 400)
    body, signature = token.split('.')
    raw = _decode(body)
    require_path(len(_decode(signature)) == 32, 'CURSOR_INVALID', 400)
    try:
        value = json.loads(raw, object_pairs_hook=_pairs,
            parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite')))
        require_path(type(value) is dict and canonical_bytes(value) == raw, 'CURSOR_INVALID', 400)
    except (ValueError, UnicodeError, RecursionError) as error:
        raise PathError('CURSOR_INVALID', 400) from error
    return value


def sign(value):
    identity, secret = signing_config()
    require_path(value.get('key_id') == identity, 'CONTEXT_CHANGED', 409)
    raw = canonical_bytes(value)
    return _encode(raw) + '.' + _encode(hmac.digest(secret, raw, 'sha256'))


def verify(token, session, purpose, fields):
    value = unsigned_payload(token)
    require_path(set(value) == fields and value.get('purpose') == purpose
                 and type(value.get('signing_schema')) is int and value['signing_schema'] == 1, 'CURSOR_INVALID', 400)
    identity, secret = signing_config()
    require_path(value.get('key_id') == identity and value.get('db_incarnation') == incarnation(session), 'CONTEXT_CHANGED', 409)
    require_path(hmac.compare_digest(_decode(token.split('.')[1]), hmac.digest(secret, canonical_bytes(value), 'sha256')),
                 'CURSOR_INVALID', 400)
    return value
