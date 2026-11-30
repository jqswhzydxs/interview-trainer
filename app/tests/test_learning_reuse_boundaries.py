"""ACC-1B-001: all reuse inputs, including a zero-length suffix, are checked."""
from copy import deepcopy
import pytest
from backend.review.offline_profiles import Profile
from backend.review.offline_replay import replay, incremental
from backend.review.fsrs_adapter import FSRSAdapter
from test_learning_replay import snap, event


def profiles():
    p=Profile.approved(); config=p.config; config['desired_retention']=.95
    return p,Profile.create(config)


@pytest.mark.parametrize('append', [False,True])
@pytest.mark.parametrize('entry', [replay,incremental])
def test_cross_configuration_previous_is_rejected(entry,append):
    p,p2=profiles(); events=[event('a','2026-11-29')]
    previous=replay(snap(events),p)
    current=snap(events+[event('b','2026-12-02')] if append else events)
    with pytest.raises(ValueError):
        if entry is replay: entry(current,p2,previous=previous)
        else: entry(previous,current,p2)


@pytest.mark.parametrize('append', [False,True])
def test_injected_adapter_configuration_is_rejected(append):
    p,p2=profiles(); events=[event('a','2026-11-29')]
    if append: events.append(event('b','2026-12-02'))
    with pytest.raises(ValueError): replay(snap(events),p2,adapter=FSRSAdapter(p))


@pytest.mark.parametrize('append',[False,True])
@pytest.mark.parametrize('entry',[replay,incremental])
@pytest.mark.parametrize('change',[
    'uid','profile','phase','step','stability_nan','stability_bool','difficulty','due_day','due_time',
    'due_before_review','last_review','empty_prefix','foreign_prefix','unordered_prefix','future_prefix',
    'outer_version','outer_profile_id',
])
def test_corrupt_previous_is_rejected_even_without_new_ratings(entry,append,change):
    p,p2=profiles(); events=[event('a','2026-11-20'),event('b','2026-11-29')]
    previous=deepcopy(replay(snap(events),p)); old=previous['states']['q-public']; state=old['state']
    if change=='uid': state['question_uid']='q-other'
    if change=='profile': state['profile_hash']=p2.config_hash
    if change=='phase': state['phase']='learning'
    if change=='step': state['step']=1
    if change=='stability_nan': state['stability']=float('nan')
    if change=='stability_bool': state['stability']=True
    if change=='difficulty': state['difficulty']=11
    if change=='due_day': state['due_day']='2026-11-20'
    if change=='due_time': state['due_at_utc']='2026-12-01T17:00:00Z'
    if change=='due_before_review':
        state['due_at_utc']='2026-11-19T16:00:00Z'; state['due_day']='2026-11-20'
    if change=='last_review': state['last_effective_review_at']='2026-11-19T16:00:00Z'
    if change=='empty_prefix': old['ratings']=[]
    if change=='foreign_prefix': old['ratings'][0]['question_uid']='q-other'
    if change=='unordered_prefix': old['ratings'].reverse()
    if change=='future_prefix': old['ratings'][-1]['occurred_at']='2027-01-01T04:00:00Z'
    if change=='outer_version': previous['version']=True
    if change=='outer_profile_id': previous['profile_id']=p2.id
    current=snap(events+[event('c','2026-12-02')] if append else events)
    with pytest.raises(ValueError):
        if entry is replay: entry(current,p,previous=previous)
        else: entry(previous,current,p)


def test_fixed_replay_rejects_injected_fsrs_adapter():
    p=Profile.approved()
    with pytest.raises(ValueError): replay(snap([event('a','2026-11-29')]),None,adapter=FSRSAdapter(p))


def test_legal_zero_suffix_and_append_and_late_undo():
    p=Profile.approved(); events=[event('a','2026-11-20'),event('b','2026-11-29')]
    previous=replay(snap(events),p)
    assert incremental(previous,snap(events),p)==previous
    for more in [[event('c','2026-12-02')],[event('late','2026-11-25')],
                 [event('undo','2026-11-20',target='a',at='2026-12-01T04:00:00Z')]]:
        assert incremental(previous,snap(events+more),p)==replay(snap(events+more),p)
