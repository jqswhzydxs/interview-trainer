from copy import deepcopy
import pytest
from backend.review.offline_profiles import Profile
from backend.review.offline_replay import load_snapshot, replay, incremental


def dataset(events):
    return dict(format='fsrs-offline-ratings',version=1,dataset_id='public-test-v1',nature='synthetic',events=events)


def event(i,day,rating=3,uid='q-public',target=None,at=None):
    return dict(event_id=i,question_uid=uid,kind='retract' if target else 'rating',rating=None if target else rating,
                occurred_at=at or day+'T04:00:00Z',local_day=day,timezone='Asia/Singapore',retracts_event_id=target)


def backup(records=None):
    return dict(format='interview-notebook-backup',version=1,state=dict(checkins=dict(version=1,records=records or {})))


def snap(events,records=None,at='2026-12-31T15:59:59Z'):
    return load_snapshot(backup(records),dataset(events),at)


def test_cold_start_no_legacy_warmup_and_legacy_fallback():
    legacy={'q-public':{'2026-01-01':dict(checked=True,forgotten=False)}}
    p=Profile.approved()
    with_legacy=replay(snap([event('a','2026-11-29')],legacy),p)
    fresh=replay(snap([event('a','2026-11-29')]),p)
    assert with_legacy['states']['q-public']['state']==fresh['states']['q-public']['state']
    fallback=replay(snap([],legacy),p)
    assert fallback['states']['q-public']['due_day']=='2026-01-02'
    assert not fallback['states']['q-public']['converted']


def test_c3_first_again_independent_union_and_retractions():
    p=Profile.approved()
    first=snap([event('a','2026-11-29',1)])
    assert replay(first,None)['states']['q-public']['due_day'] is None
    assert replay(first,p)['states']['q-public']['due_day']=='2026-11-30'
    legacy={'q-public':{'2026-11-28':dict(checked=True,forgotten=False)}}
    events=[event('a','2026-11-29',1),event('r','2026-11-29',target='a',at='2026-11-30T04:00:00Z')]
    restored=replay(snap(events,legacy),p)['states']['q-public']
    assert not restored['converted'] and restored['due_day']=='2026-11-29'
    assert replay(snap(events,legacy),None)['states']['q-public']['legacy']['count']==1


def test_cutoff_before_retractions_and_future_checkins():
    events=[event('a','2026-11-29',4),event('r','2026-11-29',target='a',at='2026-12-01T04:00:00Z')]
    assert replay(snap(events,at='2026-11-30T15:59:59Z'),Profile.approved())['states']['q-public']['converted']
    legacy={'q-public':{'2026-12-20':dict(checked=True,forgotten=False)}}
    assert replay(snap([event('a','2026-11-29',1)],legacy),None)['states']['q-public']['legacy']['forgottenToday'] is False
    assert replay(snap([event('a','2026-11-29',1)],legacy),None)['states']['q-public']['legacy']['kinds']=={'2026-12-20':'first'}


def test_incremental_late_import_middle_first_undo_and_version():
    p=Profile.approved(); es=[event('a','2026-11-20'),event('b','2026-11-25',4),event('c','2026-11-29',2)]
    previous=replay(snap(es[:2]),p)
    assert incremental(previous,snap(es),p)==replay(snap(es),p)
    for target,day in [('a','2026-11-20'),('b','2026-11-25')]:
        changed=es+[event('undo-'+target,day,target=target,at='2026-12-01T04:00:00Z')]
        assert incremental(previous,snap(changed),p)==replay(snap(changed),p)
    assert replay(snap(list(reversed(es))),p)==replay(snap(es),p)
    cfg=p.config; cfg['desired_retention']=.95
    p2=Profile.create(cfg)
    with pytest.raises(ValueError): incremental(previous,snap(es),p2)


def test_incremental_applies_only_new_suffix(monkeypatch):
    from backend.review.fsrs_adapter import FSRSAdapter
    p=Profile.approved(); old=[event('a','2026-11-20'),event('b','2026-11-25')]
    previous=replay(snap(old),p)
    calls=[]; original=FSRSAdapter.review
    def record(self,feedback,state=None):
        calls.append(feedback.local_day)
        return original(self,feedback,state)
    monkeypatch.setattr(FSRSAdapter,'review',record)
    result=incremental(previous,snap(old+[event('c','2026-11-29')]),p)
    assert calls==['2026-11-29']
    assert result==replay(snap(old+[event('c','2026-11-29')]),p)


def test_undo_all_and_same_day_replacement():
    p=Profile.approved()
    replacement=[event('a','2026-11-29',1),event('r','2026-11-29',target='a'),event('b','2026-11-29',4)]
    assert replay(snap(replacement),p)['states']['q-public']['state']==replay(snap([event('b','2026-11-29',4)]),p)['states']['q-public']['state']
    all_undone=replacement+[event('s','2026-11-29',target='b')]
    result=replay(snap(all_undone),p)['states']['q-public']
    assert result['due_day'] is None and result['state'] is None and not result['converted']


def test_cutoff_timezone_uses_pinned_rules_not_constant_offset():
    snapshot=snap([],at='1970-01-01T16:15:00Z')
    assert snapshot.local_day=='1970-01-01'


def test_future_retractions_and_uids_do_not_change_past_snapshot():
    current=[event('a','2026-11-20'),event('r','2026-11-20',target='a',at='2026-11-21T04:00:00Z')]
    future=[event('future','2027-01-02',uid='q-future'),event('s','2026-11-20',target='a',at='2027-01-01T04:00:00Z'),event('missing','2026-11-29',target='absent',at='2027-01-01T04:00:00Z')]
    old=snap(current); extended=snap(current+future)
    assert extended.snapshot_hash==old.snapshot_hash
    assert extended.uids==old.uids
    assert extended.effective_events_hash==old.effective_events_hash
    assert replay(extended,Profile.approved())==replay(old,Profile.approved())
    future_legacy={'q-later':{'2027-01-02':dict(checked=True,forgotten=False)}}
    assert snap(current,future_legacy).snapshot_hash==old.snapshot_hash


@pytest.mark.parametrize('mutate', ['duplicate','same_day','missing_target','cross_question','cross_day','double_retract','bad_time','bool_rating','unknown_field'])
def test_invalid_offline_facts_rejected(mutate):
    events=[event('a','2026-11-29')]
    if mutate=='duplicate': events.append(deepcopy(events[0]))
    if mutate=='same_day': events.append(event('b','2026-11-29',4))
    if mutate=='missing_target': events.append(event('r','2026-11-29',target='missing'))
    if mutate=='cross_question': events.append(event('r','2026-11-29',uid='q-other',target='a'))
    if mutate=='cross_day': events.append(event('r','2026-11-30',target='a'))
    if mutate=='double_retract': events.extend([event('r','2026-11-29',target='a'),event('s','2026-11-29',target='a')])
    if mutate=='bad_time': events[0]['occurred_at']='2026-11-29'
    if mutate=='bool_rating': events[0]['rating']=True
    if mutate=='unknown_field': events[0]['request_key']='not supported'
    with pytest.raises(ValueError): replay(snap(events),Profile.approved())
