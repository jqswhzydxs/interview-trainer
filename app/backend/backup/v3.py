"""Version-three business transport and target snapshot confirmation."""
from datetime import datetime, timezone
from sqlalchemy import inspect, select, text
from backend.catalog.models import Question
from backend.learning.models import LearningProgress, AnswerView, AppSetting
from backend.review.models import Checkin
from backend.review.offline_profiles import digest
from backend.review import event_backup_v3 as typed
from backend.importer.models import ImportRun, ImportAnomaly


def supported(session):
    return inspect(session.connection()).has_table('review_commands')


def target_digest(session):
    """Bind every durable input that can change merge results, including image ownership."""
    connection = session.connection()
    tables = inspect(connection).get_table_names()
    inputs = {}
    for name in sorted(tables):
        if name == 'sqlite_sequence':
            continue
        # Table names originate from SQLite's schema, never uploaded strings.
        quoted = connection.dialect.identifier_preparer.quote(name)
        rows = [dict(r) for r in connection.execute(text('SELECT * FROM ' + quoted)).mappings()]
        # Blobs are hashed; no private bytes appear in preview or logs.
        for row in rows:
            for key, value in row.items():
                if isinstance(value, bytes):
                    import hashlib
                    row[key] = {'bytes_sha256': hashlib.sha256(value).hexdigest()}
        inputs[name] = sorted(rows, key=lambda r: digest(r))
    return digest(inputs)


def _normalize(payload):
    from backend.backup.service import normalize as old_normalize
    if payload.get('version') != 3:
        return old_normalize(payload)
    required = {'format', 'version', 'exportedAt', 'state', 'learning', 'scheduling_context'}
    if not required <= set(payload) or not set(payload) <= required | {'images', 'imageBackup'} or type(payload['version']) is not int or payload.get('format') != 'interview-study-backup':
        raise ValueError('v3 备份格式无效')
    from backend.review.event_backup import utc_time
    utc_time(payload['exportedAt'])
    typed.validate(payload.get('learning'))
    state = payload.get('state')
    typed.exact(state, 'progress checkins daily preferences', 'v3 学习状态')
    typed.exact(state['checkins'], 'version records', '每日投影')
    if type(state['checkins']['version']) is not int or state['checkins']['version'] != 1 or type(state['progress']) is not dict or type(state['daily']) is not dict or type(state['preferences']) is not dict:
        raise ValueError('v3 学习状态结构无效')
    records = typed.transport_records(payload['learning'])
    transported = {q: {d: dict(checked=r['checked'], forgotten=r['forgotten'], priorStatus=r['prior_status'] if r['forgotten'] else '') for d, r in days.items()} for q, days in records.items() if days}
    if state['checkins']['records'] != transported:
        raise ValueError('v3 每日投影与事件事实不一致')
    guards = {g['event_id']: g for g in payload['learning']['mastery_guards']}
    events = {e['event_id']: e for e in payload['learning']['events']}
    for identity, progress in state['progress'].items():
        typed.exact(progress, 'viewed status status_revision status_owner', '学习进度')
        if type(identity) is not str or not typed.UID.fullmatch(identity) or type(progress['viewed']) is not bool or progress['status'] not in ('', 'weak', 'mastered') or not typed.integer(progress['status_revision']) or type(progress['status_owner']) is not str:
            raise ValueError('v3 学习进度无效')
        owner = progress['status_owner']
        if owner:
            if owner not in guards or guards[owner]['status_revision'] != progress['status_revision'] or events[owner]['question_id'] != identity or progress['status'] != 'weak':
                raise ValueError('掌握归属与保护版本不一致')
    for day, identities in state['daily'].items():
        from backend.review.calendar import valid_day
        if not valid_day(day) or type(identities) is not list or len(set(identities)) != len(identities) or any(type(i) is not str or not typed.UID.fullmatch(i) for i in identities):
            raise ValueError('每日查看记录无效')
    context = payload.get('scheduling_context')
    typed.exact(context, 'active_profile_id active_profile_hash', '来源调度上下文')
    profiles = {p['id']: p for p in payload['learning']['profiles']}
    if context['active_profile_id'] not in profiles or profiles[context['active_profile_id']]['config_hash'] != context['active_profile_hash']:
        raise ValueError('来源策略缺少完整配置')
    return dict(progress=state['progress'], records=records, daily=state['daily'], preferences=state['preferences'], anomalies=[])


def normalize(payload):
    try:
        digest(payload)
        return _normalize(payload)
    except (KeyError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError('备份状态字段或关联无效') from error


def learning_for(payload):
    if payload['version'] == 3:
        return payload['learning']
    if payload['version'] == 2:
        result = typed.empty_learning()
        result.update(payload['learning'])
        return result
    return None


def fillable_status(session, prior):
    """An unmarked empty row may come from viewing; explicit edits have a revision."""
    from backend.review.models import MasteryOwner
    if prior.status:
        return False
    owner = session.get(MasteryOwner, prior.question_id)
    return owner is None or owner.status_revision == 0 and not owner.status_owner


def preview(session, payload):
    from backend.images.backup import validate_images
    from backend.backup.service import fingerprint
    validate_images(payload.get('images'))
    clean = normalize(payload)
    learning = learning_for(payload)
    if learning is not None:
        clean['records'] = typed.preview_records(session, learning)
    known = set(session.scalars(select(Question.id).where(Question.active)))
    ids = set(clean['progress']) | set(clean['records']) | {i for ids in clean['daily'].values() for i in ids}
    if learning:
        ids |= {e['question_id'] for e in learning['events']}
    new_checkins = duplicate = new_progress = duplicate_events = 0
    for identity, p in clean['progress'].items():
        prior = session.get(LearningProgress, identity)
        if not prior or p['viewed'] and not prior.viewed or p['status'] and fillable_status(session, prior):
            new_progress += 1
    for identity, days in clean['records'].items():
        for day, record in days.items():
            prior = session.get(Checkin, (identity, day))
            if record['checked']:
                if prior and prior.checked:
                    duplicate += 1
                else:
                    new_checkins += 1
            if prior and (not record['forgotten'] or prior.forgotten):
                duplicate_events += 1
    return dict(digest=fingerprint(payload), target_digest=target_digest(session), matched=sorted(ids & known), unmatched=sorted(ids-known), newLearning=new_progress, newCheckins=new_checkins, duplicates=duplicate, duplicateEvents=duplicate_events, anomalies=clean['anomalies'], dailyViews=sum(len(ids) for ids in clean['daily'].values()))


def merge(session, payload, source_digest, expected_target=None):
    from backend.backup.service import fingerprint
    from backend.review.events import require_ready, append
    from backend.review.models import MasteryOwner, LearningEvent
    from backend.review.facts import read_events, active, rebuild
    from backend.review.online import rebuild_states
    require_ready(session)
    if fingerprint(payload) != source_digest:
        raise ValueError('备份已变化，请重新预览后确认')
    prior_run = session.get(ImportRun, 'backup:' + source_digest)
    if prior_run:
        return dict(preview(session, payload), repeated=True, message='同一份备份已导入，没有新增记录')
    if expected_target is not None and target_digest(session) != expected_target:
        raise ValueError('目标学习记录已变化，请重新预览后确认')
    report = preview(session, payload)
    run_id = 'backup:' + source_digest
    if session.get(ImportRun, run_id):
        return dict(report, repeated=True, message='同一份备份已导入，没有新增记录')
    clean = normalize(payload)
    for identity, progress in clean['progress'].items():
        prior = session.get(LearningProgress, identity)
        if prior:
            prior.viewed = prior.viewed or progress['viewed']
            if progress['status'] and fillable_status(session, prior):
                prior.status = progress['status']
        else:
            session.add(LearningProgress(question_id=identity, viewed=progress['viewed'], status=progress['status']))
            if not session.get(MasteryOwner, identity):
                session.add(MasteryOwner(question_id=identity, status_revision=progress.get('status_revision', 0), status_owner=''))
    for day, identities in clean['daily'].items():
        for identity in identities:
            if not session.get(AnswerView, (identity, day)):
                session.add(AnswerView(question_id=identity, day=day))
    learning = learning_for(payload)
    if learning is not None:
        typed.merge(session, learning)
    else:
        # v1 is a union of independent old facts, never satisfied by a rating shadow.
        effective = active(read_events(session))
        flags = {(e['question_id'], e['local_day'], e['event_type']) for e in effective if e['event_type'].startswith('legacy_')}
        for identity, days in clean['records'].items():
            for day, record in days.items():
                for flag, kind in (('checked', 'legacy_checkin'), ('forgotten', 'legacy_forget')):
                    identity_key = identity, day, kind
                    if record[flag] and identity_key not in flags:
                        append(session, identity, kind, day, source='legacy-import', prior_status=record['prior_status'] if flag == 'forgotten' else '', historical_key=f'legacy-import-v3:{source_digest}:{identity}:{day}:{kind}')
                        flags.add(identity_key)
    session.flush()
    rebuild(session)
    rebuild_states(session)
    preferences = clean['preferences'] if type(clean['preferences']) is dict else {}
    if payload['format'] == 'interview-study-backup':
        for key, value in preferences.items():
            if key in ('ui:all', 'ui:resume', 'ui:review', 'ui:app') and isinstance(value, dict) and not session.get(AppSetting, key):
                session.add(AppSetting(key=key, value=value))
    if preferences and not session.get(AppSetting, 'migration-positions'):
        session.add(AppSetting(key='migration-positions', value=preferences))
    session.add(ImportRun(id=run_id, kind='backup', content_hash=source_digest, created_at=datetime.now(timezone.utc).isoformat(), report=report))
    session.flush()
    session.add_all(ImportAnomaly(run_id=run_id, details=dict(kind='unmatched_history', id=i)) for i in report['unmatched'])
    session.add_all(ImportAnomaly(run_id=run_id, details=a) for a in report['anomalies'])
    return dict(report, repeated=False, message='学习记录已合并，未匹配的历史记录已保留')


def export(session):
    from backend.review.events import require_ready
    from backend.review.models import MasteryOwner
    from backend.review.online import policy
    require_ready(session)
    learning = typed.export(session)
    records = typed.transport_records(learning)
    owners = {r.question_id: r for r in session.scalars(select(MasteryOwner))}
    daily = {}
    for row in session.scalars(select(AnswerView).order_by(AnswerView.day, AnswerView.question_id)):
        daily.setdefault(row.day, []).append(row.question_id)
    current = policy(session)
    result = dict(format='interview-study-backup', version=3, learning=learning,
                  scheduling_context=dict(active_profile_id=current['profile_id'], active_profile_hash=current['profile_hash']),
                  exportedAt=datetime.now(timezone.utc).isoformat(), state=dict(
                      progress={p.question_id: dict(viewed=p.viewed, status=p.status, status_revision=owners[p.question_id].status_revision if p.question_id in owners else 0, status_owner=owners[p.question_id].status_owner if p.question_id in owners else '') for p in session.scalars(select(LearningProgress))},
                      checkins=dict(version=1, records={q: {d: dict(checked=r['checked'], forgotten=r['forgotten'], priorStatus=r['prior_status'] if r['forgotten'] else '') for d, r in days.items()} for q, days in records.items() if days}),
                      daily=daily, preferences={s.key: s.value for s in session.scalars(select(AppSetting)) if s.key.startswith('ui:')}))
    normalize(result)
    return result
