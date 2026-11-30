"""The current interpreter version, not an inferred historical client version."""
import hashlib
import json

LEGACY_PROFILE_ID = "legacy-fixed-v1"
LEGACY_CONFIG = dict(algorithm="legacy-fixed", interpreter_version=1, intervals=[1, 2, 4, 7, 15, 30], historical_order="daily-flags-forget-before-checkin", historical_rating=None)


def config_hash(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
