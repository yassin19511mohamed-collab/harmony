"""First-run setup, profiles, unlock and account deletion."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import or_
from sqlalchemy.orm import Session as DbSession

from ..config import get_settings
from ..db import get_db
from ..deps import (
    client_address,
    get_couple,
    get_current_profile,
    get_visitor_key,
    require_private_access,
)
from ..models import (
    Couple,
    Memory,
    OnboardingAnswer,
    OnboardingState,
    Profile,
    SafetyCheck,
    Session,
    utcnow,
)
from ..rate_limit import (
    UNLOCK_FAILED,
    LockoutPolicy,
    space_guard,
    space_limiter,
    too_many_attempts,
    unlock_guards,
    unlock_limiter,
)
from ..schemas import (
    BootstrapRequest,
    PinSetupRequest,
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
from ..services.reports import withdraw_consent

router = APIRouter(tags=["profiles"])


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


def _space_out(couple: Couple) -> dict:
    return {
        "id": couple.id,
        "name": couple.name,
        "profiles": [profile_out(profile) for profile in couple.profiles],
    }


@router.get("/bootstrap/status")
def bootstrap_status(
    visitor: str = Depends(get_visitor_key), db: DbSession = Depends(get_db)
):
    """What this browser holds.

    One space is the normal case, but a browser can carry several: the door
    lists them so each couple keeps its own rooms, reports and tokens. Spaces
    made by other browsers are invisible here.
    """
    couples = (
        db.query(Couple)
        .filter(Couple.visitor_key == visitor)
        .order_by(Couple.id)
        .all()
    )
    if not couples:
        return {"initialized": False, "couple": None, "profiles": [], "spaces": []}
    couple = couples[0]
    return {
        "initialized": True,
        "couple": {"id": couple.id, "name": couple.name},
        "profiles": [profile_out(profile) for profile in couple.profiles],
        "spaces": [_space_out(item) for item in couples],
    }


def _spend_space_budget(request: Request) -> None:
    """Throttle unauthenticated space creation.

    ``POST /bootstrap`` and ``POST /spaces`` need no token, so without a budget
    one client could fill the database. The budget is per address, not per
    cookie: a visitor can mint new cookies at will.
    """
    settings = get_settings()
    policy = LockoutPolicy(
        max_failures=settings.space_max_per_window,
        base_lockout_seconds=settings.space_window_seconds / 4,
        max_lockout_seconds=settings.space_window_seconds,
        window_seconds=settings.space_window_seconds,
    )
    guard = space_guard(client_address(request), settings.secret_key, policy)
    if guard is None:
        return
    retry_after = space_limiter.begin((guard,))
    if retry_after:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            too_many_attempts(retry_after),
            headers={"Retry-After": str(retry_after)},
        )
    space_limiter.failed((guard,))


def _create_space(db: DbSession, payload: BootstrapRequest, visitor: str) -> dict:
    couple = Couple(name=payload.couple_name.strip(), visitor_key=visitor)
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

    for profile in profiles:
        db.add(OnboardingState(profile_id=profile.id))

    db.commit()
    return {
        "couple": {"id": couple.id, "name": couple.name},
        "profiles": [profile_out(profile) for profile in profiles],
        "tokens": {str(profile.id): _issue_token(profile, PROFILE_SCOPE) for profile in profiles},
    }


@router.post("/bootstrap", response_model=dict, status_code=status.HTTP_201_CREATED)
def bootstrap(
    payload: BootstrapRequest,
    request: Request,
    visitor: str = Depends(get_visitor_key),
    db: DbSession = Depends(get_db),
):
    existing = db.query(Couple).filter(Couple.visitor_key == visitor).first()
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Harmony is already set up in this browser")
    _spend_space_budget(request)
    return _create_space(db, payload, visitor)


@router.post("/spaces", response_model=dict, status_code=status.HTTP_201_CREATED)
def create_space(
    payload: BootstrapRequest,
    request: Request,
    visitor: str = Depends(get_visitor_key),
    db: DbSession = Depends(get_db),
):
    """Add another couple to this browser without touching the existing one."""
    _spend_space_budget(request)
    return _create_space(db, payload, visitor)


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

    A profile without a PIN gets the ordinary token and nothing else: an absent
    PIN is not a credential, so private content stays closed until the owner
    sets one through ``POST /profiles/{id}/pin`` (audit finding H-1).
    """
    settings = get_settings()
    guards = unlock_guards(
        profile_id,
        client_address(request),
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
        if not profile.pin_hash:
            unlock_limiter.succeeded(guards)
            profile.last_active_at = utcnow()
            db.commit()
            return TokenResponse(
                token=_issue_token(profile, PROFILE_SCOPE),
                pin_required=True,
                profile=profile_out(profile),
            )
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


@router.post("/profiles/{profile_id}/pin")
def set_initial_pin(
    profile_id: int,
    payload: PinSetupRequest,
    request: Request,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    """Set the first PIN for a profile that has none.

    Private content is closed until a PIN exists, so the owner needs one write
    that works before they can unlock anything. It requires this profile's own
    ordinary token, which bootstrap issues to the browser for the profile the
    person is using, and it is throttled like unlock so the endpoint cannot be
    used as a remote shortcut.

    This is deliberately the *only* PIN write that accepts an ordinary token:
    once a PIN exists, changing or clearing it requires private access. Until
    individual accounts exist, the saved ordinary tokens on the device are the
    trust boundary for this first claim, so it is a bootstrap step, not proof of
    identity.
    """
    if profile_id != profile.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You can only protect your own profile")
    if profile.pin_hash:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "pin_already_set",
                "message": "This profile already has a PIN. Unlock it to change the PIN.",
            },
        )

    settings = get_settings()
    guards = unlock_guards(
        profile.id,
        client_address(request),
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
        profile.pin_hash = hash_pin(payload.pin)
        db.commit()
    finally:
        # Release the reservation either way: a failed commit is not a guess.
        unlock_limiter.succeeded(guards)
    db.refresh(profile)
    return {"profile": profile_out(profile)}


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

    Verbatim words in stored reports are withdrawn before the profile goes
    (audit finding M-1): the profile's consent is revoked, the session's
    effective consent is recomputed, and each affected report is rewritten
    through the consent-safe path. Without this a deleted partner's own words
    stayed readable by the other partner.
    """
    sessions = (
        db.query(Session)
        .filter(
            or_(
                Session.first_speaker_id == profile.id,
                Session.second_speaker_id == profile.id,
            )
        )
        .all()
    )
    for session in sessions:
        # Consent cannot outlive the person who gave it. Without this the other
        # partner kept a report quoting the deleted profile (audit finding M-1).
        withdraw_consent(db, session, profile.id)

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
