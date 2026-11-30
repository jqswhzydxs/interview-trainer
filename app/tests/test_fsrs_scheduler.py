from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import math
import pytest

from backend.review.scheduler import Feedback
from backend.review.offline_profiles import Profile, ProfileRegistry
from backend.review.fsrs_adapter import FSRSAdapter


def feedback(rating=3, day='2026-11-29', hour=4):
    return Feedback('q-public', rating, day + f'T{hour:02}:00:00+00:00', day, 'Asia/Singapore')


def test_frozen_config_and_registry_are_immutable():
    p = Profile.approved()
    assert p.config_hash == '2d73a6e1f5c61109c5b44c6ac43d0bb770682240498fdbfa29b7e626fac8a8e0'
    assert len(p.config['parameters']) == 21
    assert p.id == 'fsrs6-py633-sg-day-r090-v1-2d73a6e1f5c6'
    copy = p.config
    copy['parameters'][0] = 999
    assert p.config['parameters'][0] == 0.212
    other = p.config
    other['desired_retention'] = .95
    p2 = Profile.create(other)
    registry = ProfileRegistry([p, p2])
    assert registry.get(p.id).config_hash != registry.get(p2.id).config_hash
    with pytest.raises(ValueError):
        registry.get('unknown')


@pytest.mark.parametrize('rating,days', [(1,1),(2,1),(3,2),(4,8)])
def test_first_rating_reference_and_independent_interval(rating, days):
    from fsrs import Scheduler, Card, Rating, State
    p = Profile.approved()
    f = feedback(rating)
    actual = FSRSAdapter(p).review(f)
    anchor = datetime(2026,11,28,16,tzinfo=timezone.utc)
    reference = Scheduler(parameters=tuple(p.config['parameters']), desired_retention=.9,
                          learning_steps=(),relearning_steps=(),maximum_interval=36500,enable_fuzzing=False)
    card,_ = reference.review_card(Card(card_id=1,state=State.Learning,step=0,stability=None,difficulty=None,due=anchor,last_review=None),Rating(rating),anchor)
    assert actual.due_day == (datetime(2026,11,29) + timedelta(days=days)).date().isoformat()
    assert actual.phase == 'review'
    assert actual.stability == pytest.approx(card.stability,rel=1e-12,abs=1e-12)
    assert actual.difficulty == pytest.approx(card.difficulty,rel=1e-12,abs=1e-12)
    assert actual.due_at_utc == card.due.isoformat()


@pytest.mark.parametrize('rating', [True,False,0,5,1.0,'3',None])
def test_invalid_rating_rejected(rating):
    with pytest.raises(ValueError):
        FSRSAdapter(Profile.approved()).review(feedback(rating))


@pytest.mark.parametrize('day,next_day', [('2026-12-31','2027-01-01'),('2028-02-28','2028-02-29'),('2028-02-29','2028-03-01')])
def test_midnight_leap_and_year(day,next_day):
    adapter = FSRSAdapter(Profile.approved())
    first = adapter.review(Feedback('q-public',1,day+'T15:59:00Z',day,'Asia/Singapore'))
    f = Feedback('q-public',3,day+'T16:01:00Z',next_day,'Asia/Singapore')
    second = adapter.review(f, first)
    assert datetime.fromisoformat(second.last_effective_review_at)-datetime.fromisoformat(first.last_effective_review_at)==timedelta(days=1)
    assert second.due_day > next_day


@pytest.mark.parametrize('offset', [1,2,90,3000])
@pytest.mark.parametrize('rating', [1,2,3,4])
def test_early_due_overdue_and_again_reference(offset,rating):
    from fsrs import Scheduler, Card, Rating, State
    p=Profile.approved(); adapter=FSRSAdapter(p)
    first=adapter.review(feedback(4))
    day=(datetime(2026,11,29)+timedelta(days=offset)).date().isoformat()
    f=feedback(rating,day)
    actual=adapter.review(f,first)
    card=Card(card_id=1,state=State.Review,step=None,stability=first.stability,difficulty=first.difficulty,
              due=datetime.fromisoformat(first.due_at_utc),last_review=datetime.fromisoformat(first.last_effective_review_at))
    ref=Scheduler(parameters=tuple(p.config['parameters']),learning_steps=(),relearning_steps=(),enable_fuzzing=False)
    card,_=ref.review_card(card,Rating(rating),datetime.fromisoformat(actual.last_effective_review_at))
    assert actual.due_at_utc==card.due.isoformat()
    assert actual.stability==pytest.approx(card.stability,rel=1e-12,abs=1e-12)
    assert math.isfinite(actual.difficulty)


def test_time_state_and_version_rejection():
    p=Profile.approved(); adapter=FSRSAdapter(p); f=feedback()
    state=adapter.review(f)
    bad=[replace(f,occurred_at='2026-11-29T04:00:00'), replace(f,timezone='UTC'),replace(f,local_day='2026-11-28')]
    for item in bad:
        with pytest.raises(ValueError): adapter.review(item)
    with pytest.raises(ValueError): adapter.review(f,state)
    for invalid in [replace(state,profile_hash='wrong'),replace(state,stability=float('nan')),replace(state,question_uid='q-other')]:
        with pytest.raises(ValueError): adapter.review(feedback(3,'2026-12-01'),invalid)
    assert asdict(state)==asdict(adapter.review(f))


def test_runtime_python_mismatch_rejected(monkeypatch):
    import sys
    monkeypatch.setattr(sys,'version_info',(3,14,7))
    with pytest.raises(ValueError,match='Python'):
        FSRSAdapter(Profile.approved())


def test_interval_cap_and_rounding():
    p=Profile.approved(); adapter=FSRSAdapter(p)
    state=replace(adapter.review(feedback(4)),stability=1e8)
    result=adapter.review(feedback(4,'2026-11-30'),state)
    assert (datetime.fromisoformat(result.due_at_utc)-datetime.fromisoformat(result.last_effective_review_at)).days==36500
    cfg=p.config; cfg['maximum_interval_days']=1
    assert FSRSAdapter(Profile.create(cfg)).review(feedback(4)).due_day=='2026-11-30'


@pytest.mark.parametrize('field,value',[('parameters',[.1]*19),('parameters',[float('nan')]*21),('desired_retention',True),('enable_fuzzing',True),('learning_steps_seconds',[60]),('state_schema_version',2),('maximum_interval_days',0)])
def test_profile_invalid_or_unsupported(field,value):
    cfg=Profile.approved().config; cfg[field]=value
    with pytest.raises(ValueError): Profile.create(cfg)
