"""Accounts, sign-in, and the invite link that seats a second partner.

An account is the person; a profile is their seat inside one couple space.
Signing in from any device therefore lands on the same space, which is what the
shared-device build could not do. PINs do not go away: a PIN still gates private
content on a device that two people share.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DbSession

from ..config import get_settings
from ..db import get_db
from ..deps import client_address, get_current_profile
from ..models import Account, Couple, Invitation, Profile, Room
from ..rate_limit import (
    LoginPolicy,
    UnlockLimiter,
    auth_guards,
    invite_guard,
    too_many_attempts,
)
from ..schemas import (
    AccountUpdate,
    LoginRequest,
    PasswordChange,
    PasswordConfirm,
    SignupRequest,
    profile_out,
)
from ..security import PROFILE_SCOPE, hash_password, spend_pin_verification, verify_password
from ..services.tokens import issue_token

logger = logging.getLogger("harmony.accounts")
router = APIRouter(tags=["accounts"])

INVITE_TTL_DAYS = 7
MAX_PROFILES_PER_COUPLE = 2

# Unknown email and wrong password answer identically, with the same amount of
# work, so sign-in cannot be used to enumerate who has an account.
LOGIN_FAILED = "Email or password is incorrect."

login_limiter = UnlockLimiter()
signup_limiter = UnlockLimiter()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _hash_invite(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _session_payload(db: DbSession, profile: Profile) -> dict:
    couple = db.get(Couple, profile.couple_id)
    account = db.get(Account, profile.account_id)
    profiles = couple.profiles
    return {
        "token": issue_token(profile, PROFILE_SCOPE),
        "profile": profile_out(profile),
        "account": {
            "id": account.id,
            "email": account.email,
            "display_name": account.display_name,
        },
        "couple": {"id": couple.id, "name": couple.name},
        "profiles": [profile_out(item) for item in profiles],
        "partner_joined": len(profiles) > 1,
        "seats_left": max(0, MAX_PROFILES_PER_COUPLE - len(profiles)),
    }


def _create_profile(
    db: DbSession, couple: Couple, account: Account, payload: SignupRequest
) -> Profile:
    # Append through the relationship so ``couple.profiles`` stays accurate for
    # the response, and so the row is inserted by the cascade.
    profile = Profile(
        display_name=payload.display_name.strip(),
        language=payload.language,
        account_id=account.id,
    )
    couple.profiles.append(profile)
    db.flush()
    return profile


def _claim_invite(db: DbSession, invite: Invitation) -> Couple:
    """Check the invite is usable and return its couple."""
    if invite.accepted_at is not None:
        raise HTTPException(status.HTTP_410_GONE, "This invitation has already been used")
    if _as_utc(invite.expires_at) <= _now():
        raise HTTPException(status.HTTP_410_GONE, "This invitation has expired")
    couple = db.get(Couple, invite.couple_id)
    if couple is None:
        raise HTTPException(status.HTTP_410_GONE, "This invitation is no longer valid")
    if len(couple.profiles) >= MAX_PROFILES_PER_COUPLE:
        raise HTTPException(status.HTTP_409_CONFLICT, "This space already has two partners")
    return couple


@router.post("/auth/signup", status_code=status.HTTP_201_CREATED)
def signup(
    payload: SignupRequest,
    request: Request,
    db: DbSession = Depends(get_db),
):
    settings = get_settings()
    guard = invite_guard(client_address(request), settings.secret_key)
    if guard is not None:
        retry_after = signup_limiter.begin((guard,))
        if retry_after:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, too_many_attempts(retry_after)
            )

    invite: Invitation | None = None
    if payload.invite_token:
        invite = (
            db.query(Invitation)
            .filter(Invitation.token_hash == _hash_invite(payload.invite_token))
            .one_or_none()
        )
        if invite is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "This invitation link is not valid")

    existing = db.query(Account).filter(Account.email == payload.email).one_or_none()
    if existing is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "email_taken", "message": "An account already uses this email. Sign in instead."},
        )

    account = Account(
        email=payload.email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name.strip(),
    )
    db.add(account)
    db.flush()

    if invite is not None:
        couple = _claim_invite(db, invite)
        profile = _create_profile(db, couple, account, payload)
        invite.accepted_at = _now()
        invite.accepted_by_account_id = account.id
    else:
        couple = Couple(
            name=(payload.couple_name or f"{payload.display_name.strip()}'s space").strip()
        )
        db.add(couple)
        db.flush()
        profile = _create_profile(db, couple, account, payload)

    account.last_login_at = _now()
    try:
        db.commit()
    except IntegrityError as exc:  # pragma: no cover - unique constraints
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That name is already taken") from exc

    if guard is not None:
        # Each new account spends one unit of the address budget.
        signup_limiter.failed((guard,))
    db.refresh(profile)
    return _session_payload(db, profile)


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    db: DbSession = Depends(get_db),
):
    settings = get_settings()
    guards = auth_guards(
        payload.email,
        client_address(request),
        settings.secret_key,
        LoginPolicy.email(),
        LoginPolicy.address(),
    )
    retry_after = login_limiter.begin(guards)
    if retry_after:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, too_many_attempts(retry_after))

    account = db.query(Account).filter(Account.email == payload.email).one_or_none()

    def fail() -> HTTPException:
        login_limiter.failed(guards)
        return HTTPException(status.HTTP_401_UNAUTHORIZED, LOGIN_FAILED)

    if account is None:
        spend_pin_verification(payload.password)
        raise fail()
    if not verify_password(payload.password, account.password_hash):
        raise fail()
    if account.profile is None:
        login_limiter.succeeded(guards)
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "no_space", "message": "This account is not in a space yet. Use your invitation link."},
        )

    login_limiter.succeeded(guards)
    account.last_login_at = _now()
    db.commit()
    return _session_payload(db, account.profile)


@router.get("/auth/me")
def me(
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    account = db.get(Account, profile.account_id) if profile.account_id else None
    couple = db.get(Couple, profile.couple_id)
    return {
        "account": (
            {"id": account.id, "email": account.email, "display_name": account.display_name}
            if account
            else None
        ),
        "profile": profile_out(profile),
        "couple": {"id": couple.id, "name": couple.name},
        "profiles": [profile_out(item) for item in couple.profiles],
        "partner_joined": len(couple.profiles) > 1,
        "seats_left": max(0, MAX_PROFILES_PER_COUPLE - len(couple.profiles)),
    }


@router.patch("/auth/me")
def update_account(
    payload: AccountUpdate,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    account = db.get(Account, profile.account_id) if profile.account_id else None
    if account is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This profile has no account")
    if payload.display_name is not None:
        name = payload.display_name.strip()
        account.display_name = name
        profile.display_name = name
    if payload.language is not None:
        profile.language = payload.language
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "That name is already taken") from exc
    db.refresh(profile)
    return me(profile, db)


@router.post("/auth/password")
def change_password(
    payload: PasswordChange,
    request: Request,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    settings = get_settings()
    account = db.get(Account, profile.account_id) if profile.account_id else None
    if account is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This profile has no account")

    guards = auth_guards(
        account.email,
        client_address(request),
        settings.secret_key,
        LoginPolicy.email(),
        LoginPolicy.address(),
    )
    retry_after = login_limiter.begin(guards)
    if retry_after:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, too_many_attempts(retry_after))
    if not verify_password(payload.current_password, account.password_hash):
        login_limiter.failed(guards)
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Current password is incorrect")
    login_limiter.succeeded(guards)

    account.password_hash = hash_password(payload.new_password)
    # Every token signed before this moment stops working, on every device.
    account.session_version += 1
    db.commit()
    logger.info("password changed for account %s; sessions revoked", account.id)
    db.refresh(profile)
    # Hand this device a token signed with the new version so it stays signed in.
    return {"token": issue_token(profile, PROFILE_SCOPE), "sessions_revoked": True}


@router.post("/auth/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_everywhere(
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    account = db.get(Account, profile.account_id) if profile.account_id else None
    if account is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This profile has no account")
    account.session_version += 1
    db.commit()
    return None


@router.delete("/auth/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    payload: PasswordConfirm,
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    """Close the account and everything that belongs only to it.

    The partner's profile, their private rows and the shared history are left
    alone: one person leaving does not delete the other person's records.
    """
    account = db.get(Account, profile.account_id) if profile.account_id else None
    if account is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This profile has no account")
    if not verify_password(payload.password, account.password_hash):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password is incorrect")

    couple = db.get(Couple, profile.couple_id)
    db.delete(account)  # cascades to the profile and its private rows
    db.flush()
    if couple is not None:
        remaining = db.query(Profile).filter(Profile.couple_id == couple.id).count()
        if remaining == 0:
            db.delete(couple)
    db.commit()
    return None


@router.post("/invites", status_code=status.HTTP_201_CREATED)
def create_invite(
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
):
    couple = db.get(Couple, profile.couple_id)
    if len(couple.profiles) >= MAX_PROFILES_PER_COUPLE:
        raise HTTPException(status.HTTP_409_CONFLICT, "This space already has two partners")
    token = secrets.token_urlsafe(32)
    invite = Invitation(
        couple_id=couple.id,
        created_by_profile_id=profile.id,
        token_hash=_hash_invite(token),
        expires_at=_now() + timedelta(days=INVITE_TTL_DAYS),
    )
    db.add(invite)
    db.commit()
    return {
        "token": token,
        "expires_at": _as_utc(invite.expires_at).isoformat(),
        "couple_name": couple.name,
    }


@router.get("/invites/{token}")
def preview_invite(
    token: str,
    request: Request,
    db: DbSession = Depends(get_db),
):
    settings = get_settings()
    guard = invite_guard(client_address(request), settings.secret_key)
    if guard is not None:
        retry_after = signup_limiter.begin((guard,))
        if retry_after:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS, too_many_attempts(retry_after)
            )

    invite = (
        db.query(Invitation).filter(Invitation.token_hash == _hash_invite(token)).one_or_none()
    )
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This invitation link is not valid")
    couple = _claim_invite(db, invite)
    inviter = (
        db.get(Profile, invite.created_by_profile_id) if invite.created_by_profile_id else None
    )
    if guard is not None:
        signup_limiter.failed((guard,))
    return {
        "couple_name": couple.name,
        "invited_by": inviter.display_name if inviter else None,
        "expires_at": _as_utc(invite.expires_at).isoformat(),
        "seats_left": max(0, MAX_PROFILES_PER_COUPLE - len(couple.profiles)),
    }


@router.post("/invites/{token}/accept")
def accept_invite(
    token: str,
    db: DbSession = Depends(get_db),
    profile: Profile = Depends(get_current_profile),
):
    """Move an account into the couple that sent the invitation.

    Only an empty space is abandoned: if the caller already has conversation
    history of their own, they are told to keep it rather than silently losing
    it. The common path is signing up through the invite link, which seats the
    new partner directly.
    """
    if profile.account_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"code": "device_profile", "message": "Sign in with an account to accept an invitation."},
        )
    invite = (
        db.query(Invitation).filter(Invitation.token_hash == _hash_invite(token)).one_or_none()
    )
    if invite is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This invitation link is not valid")
    couple = _claim_invite(db, invite)
    if couple.id == profile.couple_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "You are already in this space")

    old_couple = db.get(Couple, profile.couple_id)
    others = [item for item in old_couple.profiles if item.id != profile.id]
    if others:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Your space already has two partners"
        )
    if db.query(Room).filter(Room.couple_id == old_couple.id).count():
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "code": "space_not_empty",
                "message": "Your space already has conversation history. Keep it, or delete it before joining.",
            },
        )

    if any(item.display_name == profile.display_name for item in couple.profiles):
        profile.display_name = f"{profile.display_name} (2)"
    # Moving through the relationship takes the profile out of the old couple's
    # collection, so deleting that couple cannot cascade into the profile.
    couple.profiles.append(profile)
    db.flush()
    db.delete(old_couple)
    invite.accepted_at = _now()
    invite.accepted_by_account_id = profile.account_id
    db.commit()
    db.refresh(profile)
    return _session_payload(db, profile)
