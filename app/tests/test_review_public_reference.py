"""The same frozen 200 fictional UIDs: online DTO conversion equals accepted 1B replay."""
import json
from pathlib import Path
from backend.review.online import compute
from backend.review.registry import profiles
from backend.review.offline_profiles import Profile
from backend.review.offline_replay import load_snapshot, replay


def test_online_and_offline_same_200_question_states_dates_and_projection(tmp_path):
    folder = Path(__file__).parent / 'fixtures'
    backup = json.loads((folder/'public-1a-v2.json').read_text(encoding='utf-8'))
    ratings = json.loads((folder/'fsrs-public-paired-v1.json').read_text(encoding='utf-8'))
    at = '2026-12-31T15:59:59Z'
    source = load_snapshot(backup, ratings, at)
    expected = replay(source, Profile.approved())
    shadow = replay(source, None)
    events = list(backup['learning']['events'])
    for e in ratings['events']:
        events.append(dict(event_id=e['event_id'],question_id=e['question_uid'],event_type=e['kind'],rating=e['rating'],
            occurred_at=e['occurred_at'],recorded_at=e['occurred_at'],local_day=e['local_day'],timezone=e['timezone'],
            time_precision='instant',source='public-fixture',profile_id=Profile.approved().id,bank_version_id=None,
            question_version_id=None,request_key=None,retracts_event_id=e['retracts_event_id'],prior_status=''))
    config = profiles()['fsrs']
    snapshot = dict(at=at,local_day='2026-12-31',events=events,catalog=[],mastery=[],profiles=list(profiles().values()),
        policy=dict(profile_id=config['id'],profile_hash=config['config_hash'],policy_revision=1))
    actual = compute(snapshot)
    # Preserve the entire public comparison, including all values, before assertions.
    (tmp_path/'reference-200.json').write_text(json.dumps(dict(
        nature='public-synthetic', cutoff=at, sample_size=200, expected=expected,
        fixed_shadow=shadow, actual=actual), ensure_ascii=False, indent=2), encoding='utf-8')
    assert len(actual) == len(expected['states']) == 200
    for uid, state in expected['states'].items():
        assert actual[uid]['_memory'] == state['state']
        assert actual[uid]['schedule']['due_day'] == state['due_day']
        assert actual[uid]['counts']['success_days'] == shadow['states'][uid]['legacy']['count']
