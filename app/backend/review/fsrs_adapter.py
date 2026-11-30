"""The only production module importing py-fsrs. No database or API writes."""
from datetime import date, datetime, time, timedelta, timezone
import hashlib
from importlib import metadata
import math
import re
import sys
from fsrs import Card, Rating, Scheduler, State
from backend.review.scheduler import Feedback, ScheduleState
from backend.review.offline_profiles import Profile
from backend.review.offline_calendar import utc, singapore_zone


class FSRSAdapter:
    def __init__(self, profile: Profile):
        if tuple(sys.version_info[:3])!=(3,14,8):
            raise ValueError('Python runtime does not match frozen profile 3.14.8')
        config = profile.config
        for package, expected in [('fsrs','6.3.3'),('typing_extensions','4.16.0'),('tzdata','2026.6')]:
            if metadata.version(package) != expected:
                raise ValueError('Runtime package version mismatch: ' + package)
        self.profile = profile
        self.zone = singapore_zone()
        self.scheduler = Scheduler(parameters=tuple(config['parameters']),desired_retention=config['desired_retention'],
                                   learning_steps=(),relearning_steps=(),maximum_interval=config['maximum_interval_days'],enable_fuzzing=False)

    def validate_profile(self, profile: Profile):
        config=profile.config
        scheduler=self.scheduler
        if self.profile.config_hash!=profile.config_hash or self.profile.id!=profile.id or (
            tuple(scheduler.parameters)!=tuple(config['parameters']) or scheduler.desired_retention!=config['desired_retention']
            or scheduler.learning_steps!=() or scheduler.relearning_steps!=() or scheduler.enable_fuzzing is not False
            or scheduler.maximum_interval!=config['maximum_interval_days'] or self.zone.key!=config['time_policy']['timezone']
        ):
            raise ValueError('Adapter configuration does not match requested profile')

    def validate_state(self, state: ScheduleState, question_uid: str, last_day=None):
        """Validate cached memory independently of applying another rating."""
        if not isinstance(state,ScheduleState) or state.question_uid!=question_uid or state.profile_hash!=self.profile.config_hash or state.phase!='review' or state.step is not None:
            raise ValueError('State identity/version mismatch')
        if any(type(v) not in (int,float) or not math.isfinite(v) for v in (state.stability,state.difficulty)) or state.stability<=0 or not 1<=state.difficulty<=10:
            raise ValueError('Invalid memory state')
        previous=utc(state.last_effective_review_at); due=utc(state.due_at_utc)
        interval=(due-previous).total_seconds()/86400
        if previous.astimezone(self.zone).time()!=time.min or due.astimezone(self.zone).time()!=time.min or due.astimezone(self.zone).date().isoformat()!=state.due_day or not interval.is_integer() or not 1<=interval<=self.profile.config['maximum_interval_days']:
            raise ValueError('Invalid daily state dates/interval')
        if last_day is not None and previous.astimezone(self.zone).date().isoformat()!=last_day:
            raise ValueError('Memory date does not match effective rating prefix')

    def review(self, feedback: Feedback, state: ScheduleState | None = None) -> ScheduleState:
        f = feedback
        if not re.fullmatch(r'q-[a-zA-Z0-9-]{1,80}', f.question_uid) or type(f.rating) is not int or f.rating not in (1,2,3,4):
            raise ValueError('Invalid global question UID or rating')
        occurred = utc(f.occurred_at)
        try:
            day = date.fromisoformat(f.local_day)
        except (ValueError,TypeError) as error:
            raise ValueError('Invalid local day') from error
        if f.timezone != 'Asia/Singapore' or occurred.astimezone(self.zone).date() != day:
            raise ValueError('Local day/timezone mismatch')
        anchor = datetime.combine(day,time.min,self.zone).astimezone(timezone.utc)
        kwargs = dict(card_id=int(hashlib.sha256(f.question_uid.encode()).hexdigest(),16),
                      state=State.Learning,step=0,stability=None,difficulty=None,due=anchor,last_review=None)
        if state:
            self.validate_state(state,f.question_uid)
            previous = utc(state.last_effective_review_at)
            due = utc(state.due_at_utc)
            if previous >= anchor:
                raise ValueError('Non-monotonic or non-daily state')
            kwargs.update(state=State.Review,step=None,stability=state.stability,difficulty=state.difficulty,due=due,last_review=previous)
        card,_ = self.scheduler.review_card(Card(**kwargs), Rating(f.rating), anchor)
        local_due = card.due.astimezone(self.zone)
        interval = (card.due-anchor).total_seconds()/86400
        if card.state != State.Review or local_due.time() != time.min or not interval.is_integer() or not 1 <= interval <= self.profile.config['maximum_interval_days']:
            raise ValueError('Library output violates frozen daily policy')
        return ScheduleState(f.question_uid,self.profile.config_hash,'review',None,card.stability,card.difficulty,
                             card.due.isoformat(),local_due.date().isoformat(),anchor.isoformat())
