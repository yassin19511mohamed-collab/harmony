"""Individual onboarding and answer-sharing controls."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_current_profile, get_partner, require_private_access
from ..models import Couple, OnboardingAnswer, OnboardingState, Profile
from ..schemas import OnboardingIn
from ..services.privacy import own_answers, partner_shared_topics, shared_answers, shared_topic_keys
from ..topics import TOPIC_INDEX, topic_catalog

router = APIRouter(prefix="/onboarding", tags=["onboarding"])


def _serialize_answer(answer: OnboardingAnswer) -> dict:
    meta = TOPIC_INDEX.get(answer.topic_key, {})
    return {
        "topic_key": answer.topic_key,
        "topic_group": answer.topic_group,
        "label": meta.get("label", answer.topic_key),
        "label_ar": meta.get("label_ar"),
        "note": answer.note,
        "share_with_partner": answer.share_with_partner,
    }


@router.get("/topics")
def topics():
    return {"groups": topic_catalog()}


@router.get("")
def get_onboarding(
    profile: Profile = Depends(require_private_access), db: DbSession = Depends(get_db)
):
    partner = get_partner(profile, db)
    state = db.get(OnboardingState, profile.id)
    return {
        "completed": bool(state and state.completed),
        "not_sure": bool(state and state.not_sure),
        "answers": [_serialize_answer(answer) for answer in own_answers(db, profile)],
        "shared_topics": shared_topic_keys(db, profile, partner),
        "partner_shared_topics": partner_shared_topics(db, partner),
        "partner": {"id": partner.id, "display_name": partner.display_name},
    }


@router.put("")
def save_onboarding(
    payload: OnboardingIn,
    profile: Profile = Depends(require_private_access),
    db: DbSession = Depends(get_db),
):
    if not payload.answers and not payload.not_sure:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Choose at least one topic or 'I'm not sure yet'",
        )

    seen: set[str] = set()
    for item in payload.answers:
        if item.topic_key in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Duplicate topic")
        seen.add(item.topic_key)

    existing = {answer.topic_key: answer for answer in own_answers(db, profile)}
    for item in payload.answers:
        answer = existing.pop(item.topic_key, None)
        if answer is None:
            answer = OnboardingAnswer(
                profile_id=profile.id,
                topic_key=item.topic_key,
                topic_group=TOPIC_INDEX[item.topic_key]["group"],
            )
            db.add(answer)
        answer.note = item.note.strip()
        answer.share_with_partner = item.share_with_partner
    for stale in existing.values():
        db.delete(stale)

    state = db.get(OnboardingState, profile.id)
    if state is None:
        state = OnboardingState(profile_id=profile.id)
        db.add(state)
    state.completed = payload.completed
    state.not_sure = payload.not_sure

    db.commit()
    return {"saved": True, "completed": state.completed}


@router.get("/partner")
def partner_shared_onboarding(
    profile: Profile = Depends(get_current_profile), db: DbSession = Depends(get_db)
):
    """Only what the partner explicitly chose to share."""
    partner = get_partner(profile, db)
    return {
        "partner": {"id": partner.id, "display_name": partner.display_name},
        "answers": [_serialize_answer(answer) for answer in shared_answers(db, partner)],
    }
