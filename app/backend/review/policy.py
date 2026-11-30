"""Explicit strategy previews and short, optimistic publication transactions."""
from datetime import timedelta
from pathlib import Path
import hashlib
from uuid import uuid4
from sqlalchemy.orm import Session
from backend.db import writing
from backend.learning.models import AppSetting
from backend.review import online
from backend.review.offline_profiles import digest


def envelope(row):
    return dict(preview_id=row.preview_id, schema_version=row.schema_version, input_metadata=row.input_metadata,
        input_hash=row.input_hash, target_profile_id=row.target_profile_id, target_profile_hash=row.target_profile_hash,
        candidate_hash=row.candidate_hash, result=row.result, created_at=row.created_at, expires_at=row.expires_at)


def preview(engine, body):
    from backend.review.registry import initialize, profiles
    from backend.review.models import ReviewPolicyPreview
    from backend.sync.repository import sqlite_backup
    configured = next((p for p in profiles().values() if p['id'] == body['target_profile_id'] and p['config_hash'] == body['target_profile_hash']), None)
    if configured is None: raise online.ReviewError('CONFIG_UNKNOWN')
    with writing(engine) as session:
        initialize(session)
    snapshot = online.read_snapshot(engine)
    if snapshot['policy']['policy_revision'] != body['expected_policy_revision']:
        raise online.ReviewError('POLICY_CHANGED')
    target = dict(profile_id=configured['id'], profile_hash=configured['config_hash'], policy_revision=snapshot['policy']['policy_revision']+1)
    candidate = online.compute(snapshot, target)
    source = online.compute(snapshot)
    fixed = online.compute(snapshot, dict(profile_id=profiles()['fixed']['id'], profile_hash=profiles()['fixed']['config_hash'], policy_revision=target['policy_revision']))
    losses = sorted(q for q,s in candidate.items() if s['_ratings'] and fixed[q]['schedule']['due_day'] is None)
    changes = [dict(question_uid=q, before=source[q]['schedule']['due_day'], after=s['schedule']['due_day'],
        converted=s['schedule']['converted']) for q,s in candidate.items() if source[q]['schedule'] != s['schedule']]
    preview_id = str(uuid4())
    backup = Path(sqlite_backup(engine, 'review-switch-' + preview_id))
    backup_hash = hashlib.sha256(backup.read_bytes()).hexdigest()
    created = snapshot['at']
    expires = (online.utc(created)+timedelta(minutes=10)).isoformat()
    response = dict(preview_token=preview_id, source_policy=snapshot['policy'], target_policy=target,
        losses=losses, loss_digest=digest(losses), changes=changes,
        unconverted=sum(not s['schedule']['converted'] for s in candidate.values()),
        due_distribution={d:sum(s['schedule']['due_day']==d for s in candidate.values()) for d in sorted({
            s['schedule']['due_day'] for s in candidate.values() if s['schedule']['due_day']})},
        generated_at=created, expires_at=expires, local_day=snapshot['local_day'])
    row = ReviewPolicyPreview(preview_id=preview_id, schema_version=1,
        input_metadata=dict(snapshot=snapshot, backup_path=str(backup), backup_sha256=backup_hash),
        input_hash=online.snapshot_hash(snapshot), target_profile_id=target['profile_id'], target_profile_hash=target['profile_hash'],
        candidate_hash=digest(candidate), result=dict(states=candidate, response=response), created_at=created, expires_at=expires)
    row.preview_digest = digest(envelope(row))
    preview_digest = row.preview_digest
    with writing(engine) as session:
        if online.snapshot_hash(online.capture(session)) != row.input_hash:
            raise online.ReviewError('PREVIEW_STALE')
        session.add(row)
    return dict(response, preview_digest=preview_digest)


def confirm(session, body):
    from backend.review.models import ReviewCommand, ReviewPolicyPreview
    payload = dict(action='switch', **body)
    old = session.get(ReviewCommand, body['request_key'])
    if old:
        return online.command_retry(session, body['request_key'], payload, old.receipt)
    online.command_retry(session, body['request_key'], payload)
    row = session.get(ReviewPolicyPreview, body['preview_token'])
    if row is None: raise online.ReviewError('PREVIEW_MISSING')
    if digest(envelope(row)) != row.preview_digest or row.preview_digest != body['preview_digest']:
        raise online.ReviewError('PREVIEW_CHANGED')
    current = online.capture(session)
    response = row.result['response']
    if online.utc(current['at']) >= online.utc(row.expires_at) or current['local_day'] != response['local_day'] or (
        online.snapshot_hash(current) != row.input_hash):
        raise online.ReviewError('PREVIEW_STALE')
    if digest(row.result['states']) != row.candidate_hash or digest(response['losses']) != body['ack_loss_digest']:
        raise online.ReviewError('PREVIEW_CHANGED')
    backup = Path(row.input_metadata['backup_path'])
    if not backup.is_file() or hashlib.sha256(backup.read_bytes()).hexdigest() != row.input_metadata['backup_sha256']:
        raise online.ReviewError('BACKUP_UNAVAILABLE', status=503)
    target = response['target_policy']
    # Candidate was calculated from exactly this immutable fact snapshot.
    from backend.review.fsrs_adapter import FSRSAdapter
    from backend.review.offline_profiles import Profile
    from backend.review.scheduler import ScheduleState
    adapter = FSRSAdapter(Profile.approved())
    for q,state in row.result['states'].items():
        if state['question_uid'] != q or state['policy'] != target or state['question_facts_hash'] != online.facts_hash(
            [e for e in current['events'] if e['question_id']==q]): raise online.ReviewError('PREVIEW_CHANGED')
        if state['_memory'] is not None:
            adapter.validate_state(ScheduleState(**state['_memory']), q, state['_ratings'][-1]['local_day'])
    online.persist_states(session, current, row.result['states'])
    setting = session.get(AppSetting, online.POLICY_KEY)
    if setting: setting.value = target
    else: session.add(AppSetting(key=online.POLICY_KEY, value=target))
    receipt = dict(schema_version=1, source_profile_id=current['policy']['profile_id'], source_profile_hash=current['policy']['profile_hash'],
        target_profile_id=target['profile_id'], target_profile_hash=target['profile_hash'], source_policy_revision=current['policy']['policy_revision'],
        result_policy_revision=target['policy_revision'], confirmed_loss_digest=response['loss_digest'], input_hash=row.input_hash)
    result = dict(changed=True, policy=target)
    session.add(ReviewCommand(request_key=body['request_key'], payload=payload, receipt=receipt,
        payload_hash=digest(dict(payload=payload, receipt=receipt)), event_ids=[], result=result))
    session.flush()
    return result
