"""Public fictional inputs, deterministic arithmetic (no RNG or personal data)."""
import argparse
from datetime import date, timedelta
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from backend.review.scheduler_profiles import LEGACY_CONFIG, LEGACY_PROFILE_ID, config_hash


def build():
    records={}; facts=[]; ratings=[]
    for i in range(100):
        q=f'q-L{i:03}'
        start=date(2026,10,1)+timedelta(days=i%60)
        records[q]={}
        for j in range(2):
            day=(start+timedelta(days=j)).isoformat()
            records[q][day]=dict(checked=True,forgotten=False,priorStatus='')
            facts.append(dict(event_id=f'public-legacy-{i:03}-{j}',question_id=q,event_type='legacy_checkin',
                              occurred_at=None,recorded_at='2027-01-01T00:00:00Z',local_day=day,timezone=None,time_precision='day',
                              source='legacy-backfill',profile_id=LEGACY_PROFILE_ID,bank_version_id=None,question_version_id=None,
                              request_key=None,retracts_event_id=None,rating=None,prior_status=''))
    for i in range(100):
        for j, offset in enumerate((0,1,3,7,15,30,60,90)):
            day=(date(2026,10,1)+timedelta(days=offset)).isoformat()
            ratings.append(dict(event_id=f'public-rating-{i:03}-{j}',question_uid=f'q-R{i:03}',kind='rating',rating=1+(i+j)%4,
                                occurred_at=day+'T04:00:00Z',local_day=day,timezone='Asia/Singapore',retracts_event_id=None))
    for i in range(40):
        target=ratings[i*8+i%8]
        ratings.append(dict(event_id=f'public-retract-{i:03}',question_uid=target['question_uid'],kind='retract',rating=None,
                            occurred_at='2026-12-31T04:00:00Z',local_day=target['local_day'],timezone='Asia/Singapore',retracts_event_id=target['event_id']))
    backup=dict(format='interview-study-backup',version=2,state=dict(progress={},daily={},checkins=dict(version=1,records=records)),
                learning=dict(profiles=[dict(id=LEGACY_PROFILE_ID,config=LEGACY_CONFIG,config_hash=config_hash(LEGACY_CONFIG))],events=facts,requests=[]))
    return backup,dict(format='fsrs-offline-ratings',version=1,dataset_id='fsrs-public-paired-v1',nature='synthetic',events=ratings)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    for name,data in zip(('public-1a-v2.json','fsrs-public-paired-v1.json'),build()):
        # Existing inputs are never silently replaced.
        with (args.output/name).open('x',encoding='utf-8') as stream:
            stream.write(json.dumps(data,sort_keys=True,ensure_ascii=False,indent=2)+'\n')
    print('public fixtures: 200 UIDs, 200 legacy facts, 800 synthetic ratings, 40 retractions')
