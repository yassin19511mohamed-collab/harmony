"""First-run setup, profiles, unlock and account deletion."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session as DbSession

from ..config import get_settings
from ..db import get_db
from ..deps import get_couple, get_current_profile, get_partner, require_private_access
from ..models import (
    Couple,
    Memory,
    OnboardingAnswer,
    OnboardingState,
    Profile,
    Room,
    SafetyCheck,
    utcnow,
)
from ..rate_limit import UNLOCK_FAILED, too_many_attempts, unlock_guards, unlock_limiter
from ..schemas import (
    BootstrapRequest,
    ProfileUpdate,
    TokenResponse,
    UnlockRequest,
    profile_out,
)
from ..security import (
    PRIVATE_SCOPE,
    PROFILE_SCOPE,
    create_token,
    hash_pin,
    private_token_version,
    spend_pin_verification,
    verify_pin,
)

router = APIRouter(tags=["profiles"])

DEFAULT_ROOMS = [
    ("General Relationship", "Everyday life, feelings and how things are going.", "heart"),
    ("Communication Issues", "How you talk, listen and repair after disagreements.", "chat"),
    ("Future Plans", "Marriage, children, money, home and career.", "compass"),
    ("Trust and Understanding", "Trust, honesty, jealousy and feeling understood.", "shield"),
]


def _issue_token(profile: Profile, scope: str) -> str:
    settings = get_settings()
    if scope == PRIVATE_SCOPE:
        return create_token(
            profile.id,
            settings.secret_key,
            settings.private_token_ttl_minutes,
            scope=PRIVATE_SCOPE,
            private_version=private_token_version(profile.pin_hash, settings.secret_key),
        )
    return create_token(
        profile.id, settings.secret_key, settings.token_ttl_minutes, scope=PROFILE_SCOPE
    )


@router.get("/bootstrap/status")
def bootstrap_status(db: DbSession = Depends(get_db)):
    couple = db.query(Couple).order_by(Couple.id).first()
    if couple is None:
        return {"initialized": False, "couple": None, "profiles": []}
    return {
        "initialized": True,
        "couple": {"id": couple.id, "name": couple.name},
        "profiles": [profile_out(profile) for profile in couple.profiles],
    }


@router.post("/bootstrap", response_model=dict, status_code=status.HTTP_201_CREATED)
def bootstrap(payload: BootstrapRequest, db: DbSession = Depends(get_db)):
    if db.query(Couple).first() is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Harmony is already set up on this device")

    couple = Couple(name=payload.couple_name.strip())
    db.add(couple)
    db.flush()

    profiles = [
        Profile(
            couple_id=couple.id,
            display_name=payload.partner_a_name.strip(),
            language=payload.partner_a_language,
            avatar_color="mint",
        ),
        Profile(
            couple_id=couple.id,
            display_name=payload.partner_b_name.strip(),
            language=payload.partner_b_language,
            avatar_color="sage",
        ),
    ]
    db.add_all(profiles)
    db.flush()

    for title, description, icon in DEFAULT_ROOMS:
        db.add(Room(couple_id=couple.id, title=title, description=description, icon=icon))
    for profile in profiles:
        db.add(OnboardingState(profile_id=profile.id))

    db.commit()
    return {
        "couple": {"id": couple.id, "name": couple.name},
        "profiles": [profile_out(profile) for profile in profiles],
        "tokens": {str(profile.id): _issue_token(profile, PROFILE_SCOPE) for profile in profiles},
    }


@router.get("/me")
def me(
    profile: Profile = Depends(get_current_profile),
    couple: Couple = Depends(get_couple),
    db: DbSession = Depends(get_db),
):
    partner = (
        db.query(Profile)
        .filter(Profile.couple_id == profile.couple_id, Profile.id != profile.id)
        .order_by(Profile.id)
        .first()
    )
    onboarding = db.get(OnboardingState, profile.id)
    return {
        "profile": profile_out(profile),
        "couple": {"id": couple.id, "name": couple.name},
        "partner": profile_out(partner) if partner else None,
        "onboarding_completed": bool(onboarding and onboarding.completed),
    }


@router.get("/profiles")
def list_profiles(
    profile: Profile = Depends(get_current_profile), db: DbSession = Depends(get_db)
):
    profiles = (
        db.query(Profile).filter(Profile.couple_id == profile.couple_id).order_by(Profile.id).all()
    )
    return {"profiles": [profile_out(item) for item in profiles]}


@router.post("/profiles/{profile_id}/unlock", response_model=TokenResponse)
def unlock(
    profile_id: int,
    payload: UnlockRequest,
    request: Request,
    db: DbSession = Depends(get_db),
):
    """Exchange a PIN for an ordinary token plus a short-lived private token.

    The private token is the only way to read private notes or private memories.
    Repeated failures lock the profile and the caller's address out, and the
    check runs *before* the PIN is verified, so a correct PIN does not bypass an
    active lockout.
    """
    settings = get_settings()
    guards = unlock_guards(
        profile_id,
        request.client.host if request.client else None,
        settings.secret_key,
        settings.unlock_profile_policy,
        settings.unlock_ip_policy,
    )
    retry_after = unlock_limiter.begin(guards)
    if retry_after:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            too_many_attempts(retry_after),
            headers={"Retry-After": str(retry_after)},
        )

    try:
        profile = db.get(Profile, profile_id)
        if profile is None:
            # Same work and same answer as a wrong PIN: existence must not leak.
            spend_pin_verification(payload.pin)
            raise HTTPException(status.HTTP_403_FORBIDDEN, UNLOCK_FAILED)
        if not verify_pin(payload.pin, profile.pin_hash):
            raise HTTPException(status.HTTP_403_FORBIDDEN, UNLOCK_FAILED)
    except Exception:
        unlock_limiter.failed(guards)
        raise
    unlock_limiter.succeeded(guards)
    profile.last_active_at = utcnow()
    db.commit()
    return TokenResponse(
        token=_issue_token(profile, PROFILE_SCOPE),
        private_token=_issue_token(profile, PRIVATE_SCOPE),
        profile=profile_out(profile),
    )


@router.patch("/profiles/{profile_id}")
def update_profile(
    profile_id: int,
    payload: ProfileUpdate,
    profile: Profile = Depends(require_private_access),
    db: DbSession = Depends(get_db),
):
    if profile_id != profile.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only edit your own profile")
    if payload.display_name is not None:
        profile.display_name = payload.display_name.strip()
    if payload.language is not None:
        profile.language = payload.language
    if payload.clear_pin:
        profile.pin_hash = None
    elif payload.pin:
        profile.pin_hash = hash_pin(payload.pin)
    if payload.clear_pin or payload.pin:
        # Reaching this point already required private access, so a PIN change
        # legitimately clears the failures earned against the old PIN.
        unlock_limiter.forget_profile(profile.id)
    db.commit()
    db.refresh(profile)
    return {"profile": profile_out(profile)}


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_my_data(
    profile: Profile = Depends(require_private_access), db: DbSession = Depends(get_db)
):
    """Delete this profile and everything it privately owns.

    Joint-session rows remain for the other partner but no longer reference this
    profile. Deleting the last profile removes the couple and all its rooms.
    """
    db.query(OnboardingAnswer).filter(OnboardingAnswer.profile_id == profile.id).delete()
    db.query(OnboardingState).filter(OnboardingState.profile_id == profile.id).delete()
    db.query(SafetyCheck).filter(SafetyCheck.profile_id == profile.id).delete()
    db.query(Memory).filter(
        Memory.owner_profile_id == profile.id, Memory.scope == "private"
    ).delete()

    couple_id = profile.couple_id
    db.delete(profile)
    db.flush()

    remaining = db.query(Profile).filter(Profile.couple_id == couple_id).count()
    if remaining == 0:
        couple = db.get(Couple, couple_id)
        if couple:
            db.delete(couple)
    db.commit()
