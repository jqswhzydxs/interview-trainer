"""File-only replay. Legacy facts never warm up FSRS; shadow flags implement C3."""
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from copy import deepcopy
import re
from backend.review.offline_profiles import Profile, digest
from backend.review.scheduler import Feedback, FixedScheduler, ScheduleState
from backend.review.offline_calendar import utc, singapore_zone

SHADOW_MAPPING = {'id':'fixed-rating-shadow-v1','ratings':{'1':'forget-only-if-success-exists','2':'checkin','3':'checkin','4':'checkin'},
                  'independent_legacy':'union-after-retractions','mastery':'never-written'}
SHADOW_HASH = digest(SHADOW_MAPPING)


@dataclass(frozen=True)
class Snapshot:
    legacy_json: str
    events_json: str
    raw_events_json: str
    uids: tuple[str,...]
    as_of: str
    local_day: str
    snapshot_hash: str
    effective_events_hash: str
    dataset_id: str
    nature: str


def active_ratings(events, as_of):
    selected = [e for e in events if utc(e['occurred_at']) <= utc(as_of)]
    removed = {e['retracts_event_id'] for e in selected if e['kind']=='retract'}
    active = sorted((e for e in selected if e['kind']=='rating' and e['event_id'] not in removed), key=lambda e:(e['local_day'],e['event_id']))
    seen = set()
    for e in active:
        key = (e['question_uid'],e['local_day'])
        if key in seen:
            raise ValueError('Multiple effective ratings on one local day')
        seen.add(key)
    return active


def load_snapshot(backup, ratings, as_of):
    from backend.backup.service import normalize
    from backend.review.offline_profiles import canonical
    at = utc(as_of)
    zone=singapore_zone()
    day = at.astimezone(zone).date().isoformat()
    clean = normalize(backup)
    if clean['anomalies']:
        raise ValueError('Invalid legacy input')
    legacy = clean['records']
    legacy_known={q for q,days in legacy.items() if any(d<=day for d in days)}
    if backup['version']==2:
        from backend.review.event_backup import transport_records
        selected = [e for e in backup['learning']['events'] if e['local_day'] <= day and (e['time_precision']=='day' or utc(e['occurred_at']) <= at)]
        legacy = transport_records({'events':selected})
        legacy_known={e['question_id'] for e in selected}
    legacy = {q:{d:dict(checked=r['checked'],forgotten=r['forgotten'],priorStatus=r['prior_status']) for d,r in days.items() if d<=day} for q,days in legacy.items()}
    legacy = {q:days for q,days in legacy.items() if days}
    required = {'format','version','dataset_id','nature','events'}
    if type(ratings) is not dict or set(ratings)!=required or ratings['format']!='fsrs-offline-ratings' or type(ratings['version']) is not int or ratings['version']!=1 or ratings['nature'] not in ('synthetic','explicit-real') or not isinstance(ratings['dataset_id'],str) or not ratings['dataset_id'] or type(ratings['events']) is not list:
        raise ValueError('Invalid offline dataset envelope')
    events = deepcopy(ratings['events'])
    fields={'event_id','question_uid','kind','rating','occurred_at','local_day','timezone','retracts_event_id'}
    seen={}; removed=set()
    for e in events:
        if type(e) is not dict or set(e)!=fields or not isinstance(e['event_id'],str) or not 1<=len(e['event_id'])<=160 or not isinstance(e['question_uid'],str) or not re.fullmatch(r'q-[a-zA-Z0-9-]{1,80}',e['question_uid']):
            raise ValueError('Invalid offline fact')
        if e['event_id'] in seen:
            raise ValueError('Duplicate event ID / conflicting immutable fact')
        utc(e['occurred_at'])
        try: parsed=date.fromisoformat(e['local_day'])
        except (TypeError,ValueError) as error: raise ValueError('Invalid local day') from error
        if parsed.isoformat()!=e['local_day'] or e['timezone']!='Asia/Singapore':
            raise ValueError('Unsupported date/timezone')
        if e['kind']=='rating':
            if type(e['rating']) is not int or not 1<=e['rating']<=4 or e['retracts_event_id'] is not None or utc(e['occurred_at']).astimezone(zone).date()!=parsed:
                raise ValueError('Invalid explicit rating')
        elif e['kind']=='retract':
            if e['rating'] is not None or not isinstance(e['retracts_event_id'],str):
                raise ValueError('Invalid retraction')
        else:
            raise ValueError('Unknown event type')
        seen[e['event_id']]=e
    legacy_ids={e['event_id'] for e in backup.get('learning',{}).get('events',[])}
    if legacy_ids & set(seen):
        raise ValueError('Offline and legacy event identities overlap')
    raw_events=deepcopy(events)
    # Structural identity checks above stay strict. Reference semantics belong to the cutoff snapshot.
    events=[e for e in events if utc(e['occurred_at'])<=at]
    seen={e['event_id']:e for e in events}
    for e in events:
        if e['kind']!='retract': continue
        target=seen.get(e['retracts_event_id'])
        if not target or target['kind']!='rating' or (target['question_uid'],target['local_day'])!=(e['question_uid'],e['local_day']) or target['event_id'] in removed or utc(e['occurred_at'])<utc(target['occurred_at']):
            raise ValueError('Missing/cross-question/cross-day/duplicate retraction target')
        removed.add(target['event_id'])
    active=active_ratings(events,as_of)
    # Snapshot identity is independent of transport order. File hashes are retained separately.
    events=sorted(events,key=lambda e:e['event_id'])
    uids=tuple(sorted(legacy_known|{e['question_uid'] for e in events}))
    body=dict(legacy=legacy,events=events,uids=uids,as_of=at.isoformat(),dataset_id=ratings['dataset_id'],nature=ratings['nature'])
    effective_hash=digest(dict(legacy=legacy,ratings=active,uids=uids))
    return Snapshot(canonical(legacy),canonical(events),canonical(raw_events),uids,at.isoformat(),day,digest(body),effective_hash,ratings['dataset_id'],ratings['nature'])


def validate_previous(previous, snapshot, profile, adapter):
    """All replay callers share this gate, even when there is no new feedback."""
    import json
    expected_hash=profile.config_hash if profile else SHADOW_HASH
    expected_id=profile.id if profile else SHADOW_MAPPING['id']
    fields={'format','version','profile_hash','profile_id','snapshot_hash','as_of','states'}
    if type(previous) is not dict or set(previous)!=fields or previous['format']!='learning-offline-states' or type(previous['version']) is not int or previous['version']!=1 or previous['profile_hash']!=expected_hash or previous['profile_id']!=expected_id or type(previous['states']) is not dict:
        raise ValueError('Previous state/config version mismatch')
    if not isinstance(previous['snapshot_hash'],str) or not re.fullmatch(r'[0-9a-f]{64}',previous['snapshot_hash']) or utc(previous['as_of'])>utc(snapshot.as_of):
        raise ValueError('Invalid previous snapshot/cutoff')
    current_facts={e['event_id']:e for e in json.loads(snapshot.events_json) if e['kind']=='rating'}
    for uid,old in previous['states'].items():
        if not isinstance(uid,str) or not re.fullmatch(r'q-[a-zA-Z0-9-]{1,80}',uid) or type(old) is not dict or set(old)!={'converted','due_day','state','legacy','ratings','legacy_hash'} or type(old['converted']) is not bool or type(old['legacy']) is not dict or type(old['ratings']) is not list or not isinstance(old['legacy_hash'],str) or not re.fullmatch(r'[0-9a-f]{64}',old['legacy_hash']):
            raise ValueError('Invalid cached question state')
        prefix=load_snapshot(dict(format='interview-notebook-backup',version=1,state=dict(checkins=dict(version=1,records={}))),
            dict(format='fsrs-offline-ratings',version=1,dataset_id='cached-prefix-validation',nature='synthetic',events=old['ratings']),previous['as_of'])
        valid=active_ratings(json.loads(prefix.events_json),previous['as_of'])
        if valid!=old['ratings'] or any(e['question_uid']!=uid or e['kind']!='rating' for e in old['ratings']):
            raise ValueError('Invalid effective rating prefix')
        if any(e['event_id'] in current_facts and current_facts[e['event_id']]!=e for e in valid):
            raise ValueError('Immutable rating payload differs from previous facts')
        if old['state'] is None:
            if old['converted'] or profile is not None and valid:
                raise ValueError('Missing memory for effective prefix')
            if old['due_day'] is not None:
                try:
                    if date.fromisoformat(old['due_day']).isoformat()!=old['due_day']: raise ValueError('Noncanonical day')
                except (TypeError,ValueError) as error: raise ValueError('Invalid cached due day') from error
        else:
            if profile is None or not old['converted'] or not valid:
                raise ValueError('Memory has no matching profile/prefix')
            try: memory=ScheduleState(**old['state'])
            except TypeError as error: raise ValueError('Unknown memory schema') from error
            adapter.validate_state(memory,uid,last_day=valid[-1]['local_day'])
            if old['due_day']!=memory.due_day:
                raise ValueError('Outer and inner due dates disagree')


def replay(snapshot: Snapshot, profile: Profile | None, previous=None, adapter=None):
    import json
    legacy = json.loads(snapshot.legacy_json)
    active = active_ratings(json.loads(snapshot.events_json), snapshot.as_of)
    grouped = {q:[] for q in snapshot.uids}
    for e in active: grouped[e['question_uid']].append(e)
    if profile is None and adapter is not None:
        raise ValueError('Fixed replay cannot use an FSRS adapter')
    if profile is not None:
        from backend.review.fsrs_adapter import FSRSAdapter
        if adapter is None: adapter=FSRSAdapter(profile)
        if not isinstance(adapter,FSRSAdapter): raise ValueError('Unsupported scheduling adapter')
        adapter.validate_profile(profile)
    if previous is not None:
        validate_previous(previous,snapshot,profile,adapter)
    states={}
    for q in snapshot.uids:
        ratings=grouped[q]
        original=legacy.get(q,{})
        records=deepcopy(original)
        if profile is None:
            for e in ratings:
                day=e['local_day']
                if e['rating']!=1:
                    records.setdefault(day,dict(checked=False,forgotten=False,priorStatus=''))['checked']=True
                elif any(d<=day and r['checked'] for d,r in records.items()):
                    records.setdefault(day,dict(checked=False,forgotten=False,priorStatus=''))['forgotten']=True
        summary=FixedScheduler().summarize(records,snapshot.local_day)
        memory=None
        if adapter and ratings:
            start=0
            old=previous['states'].get(q) if previous else None
            if old and old['state'] and old['legacy_hash']==digest(original) and ratings[:len(old['ratings'])]==old['ratings']:
                memory=ScheduleState(**old['state'])
                start=len(old['ratings'])
            for e in ratings[start:]:
                memory=adapter.review(Feedback(q,e['rating'],e['occurred_at'],e['local_day'],e['timezone']),memory)
        states[q]=dict(converted=memory is not None,due_day=memory.due_day if memory else summary['nextDate'],
                       state=asdict(memory) if memory else None,legacy=summary,ratings=ratings,legacy_hash=digest(original))
    return dict(format='learning-offline-states',version=1,profile_hash=profile.config_hash if profile else SHADOW_HASH,
                profile_id=profile.id if profile else SHADOW_MAPPING['id'],snapshot_hash=snapshot.snapshot_hash,
                as_of=snapshot.as_of,states=states)


def incremental(previous, snapshot, profile):
    return replay(snapshot,profile,previous=previous)
