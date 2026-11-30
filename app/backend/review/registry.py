"""Business whitelist for immutable scheduler configurations; registration is not activation."""
from sqlalchemy import inspect, select

from backend.review.models import SchedulerProfile
from backend.review.offline_profiles import Profile, canonical, digest
from backend.review.scheduler_profiles import LEGACY_CONFIG, LEGACY_PROFILE_ID

FSRS_PROFILE_ID = Profile.approved().id


def profiles():
    """Return fresh complete descriptors so callers cannot mutate the whitelist."""
    approved = Profile.approved()
    # canonical round-trip also detaches the nested legacy intervals list.
    import json
    fixed = json.loads(canonical(LEGACY_CONFIG))
    return {
        "fixed": dict(id=LEGACY_PROFILE_ID, config=fixed, config_hash=digest(fixed)),
        "fsrs": dict(id=approved.id, config=approved.config, config_hash=approved.config_hash),
    }


def validate_profiles(rows):
    """Accept only exact, approved full configurations, never arbitrary self-consistent hashes."""
    if type(rows) is not list:
        raise ValueError("Profiles must be a list")
    allowed = {row["id"]: row for row in profiles().values()}
    seen, result = set(), []
    for row in rows:
        if type(row) is not dict or set(row) != {"id", "config", "config_hash"}:
            raise ValueError("Unknown profile fields")
        identity, config, config_hash = row["id"], row["config"], row["config_hash"]
        if type(identity) is not str or identity in seen or identity not in allowed:
            raise ValueError("Unknown or duplicate profile identity")
        expected = allowed[identity]
        if type(config) is not dict or type(config_hash) is not str:
            raise ValueError("Invalid profile types")
        try:
            valid = (len(config_hash) == 64 and config_hash == digest(config)
                     and config_hash == expected["config_hash"]
                     and canonical(config) == canonical(expected["config"]))
        except (TypeError, ValueError) as error:
            raise ValueError("Invalid profile configuration") from error
        if not valid:
            raise ValueError("Profile configuration/hash is not approved")
        seen.add(identity)
        result.append(dict(id=identity, config=expected["config"], config_hash=config_hash))
    return result


def initialize(session):
    """Validate existing rows and register C4 only after all 1C tables exist.

    This remains safe for the historical 0008 migration/restore drills: the
    legacy reader cannot export C4, so it must never acquire that profile.
    The caller owns the write transaction and readiness gate.
    """
    schema = inspect(session.connection())
    required = ("review_commands", "scheduler_states", "review_policy_previews",
                "review_mastery_owners", "review_mastery_guards")
    ready = all(schema.has_table(table) for table in required)
    existing = list(session.scalars(select(SchedulerProfile)))
    validate_profiles([dict(id=row.id, config=row.config, config_hash=row.config_hash) for row in existing])
    present = {row.id for row in existing}
    wanted = profiles()
    for kind in (("fixed", "fsrs") if ready else ("fixed",)):
        row = wanted[kind]
        if row["id"] not in present:
            session.add(SchedulerProfile(**row))
    session.flush()
