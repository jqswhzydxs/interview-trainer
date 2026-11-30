import hashlib
import json
import random
from uuid import uuid4
from sqlalchemy import select
from backend.learning.models import (
    LearningProgress,
    AnswerView,
    AppSetting,
    RandomRound,
    RandomRoundItem,
)
from backend.catalog.service import filtered
from backend.catalog.schemas import Filters
from backend.review.calendar import today


def progress_action(session, identity, action):
    progress = session.get(LearningProgress, identity)
    if not progress:
        progress = LearningProgress(question_id=identity, viewed=False, status="")
        session.add(progress)
    if action == "view":
        progress.viewed = True
        if not session.get(AnswerView, (identity, today())):
            session.add(AnswerView(question_id=identity, day=today()))
    else:
        progress.status = {"weak": "weak", "mastered": "mastered", "clear": ""}[action]
        from backend.review.mastery import manual_change
        manual_change(session, identity)
    return dict(viewed=progress.viewed, status=progress.status)


def save_setting(session, key, value):
    entry = session.get(AppSetting, key)
    if entry:
        entry.value = value
    else:
        session.add(AppSetting(key=key, value=value))


def navigate(session, filters: Filters, mode: str, current: str | None, delta: int, pool_override=None):
    pool = [q["id"] for q in filtered(session, filters)] if pool_override is None else pool_override
    if not pool:
        return dict(id=None, index=0, total=0, round=0)
    if mode == "sequential":
        cursor = pool.index(current) if current in pool else 0
        cursor = max(0, min(len(pool) - 1, cursor + (delta if current in pool else 0)))
        return dict(id=pool[cursor], index=cursor, total=len(pool), round=0)
    signature = hashlib.sha256(
        json.dumps([filters.model_dump(), pool], sort_keys=True).encode()
    ).hexdigest()
    active = session.get(AppSetting, "round:" + filters.view)
    round = session.get(RandomRound, active.value["id"]) if active else None
    new = not round or round.pool_hash != signature
    if round and not new:
        order = list(
            session.scalars(
                select(RandomRoundItem.question_id)
                .where(RandomRoundItem.round_id == round.id)
                .order_by(RandomRoundItem.position)
            )
        )
        if delta > 0 and round.cursor + delta >= len(order):
            new = True
        else:
            round.cursor = max(0, round.cursor + delta)
    if new:
        number = round.number + 1 if round and round.pool_hash == signature else 1
        order = list(pool)
        random.SystemRandom().shuffle(order)
        if current in order and len(order) > 1 and order[0] == current:
            order[0], order[1] = order[1], order[0]
        round = RandomRound(
            id=str(uuid4()),
            view=filters.view,
            pool_hash=signature,
            cursor=0,
            number=number,
        )
        session.add(round)
        session.flush()
        session.add_all(
            RandomRoundItem(round_id=round.id, position=i, question_id=q)
            for i, q in enumerate(order)
        )
        save_setting(session, "round:" + filters.view, dict(id=round.id))
    return dict(
        id=order[round.cursor], index=round.cursor, total=len(order), round=round.number
    )
