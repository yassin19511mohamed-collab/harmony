"""Standalone safety screening (used during onboarding)."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session as DbSession

from ..db import get_db
from ..deps import get_current_profile
from ..models import Profile, SafetyCheck
from ..schemas import SafetyCheckIn
from ..services.safety import QUESTIONS, assess

router = APIRouter(prefix="/safety", tags=["safety"])


@router.get("/questions")
def safety_questions():
    return {"questions": QUESTIONS}


@router.post("/check")
def safety_check(
    payload: SafetyCheckIn,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    result = assess(payload.answers)
    db.add(
        SafetyCheck(
            couple_id=profile.couple_id,
            profile_id=profile.id,
            session_id=None,
            answers=payload.answers,
            risk_level=result["risk_level"],
        )
    )
    db.commit()
    return result
