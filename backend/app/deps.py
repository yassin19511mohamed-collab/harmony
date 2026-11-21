"""Shared FastAPI dependencies: authentication and scoping."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session as DbSession

from .config import get_settings
from .db import get_db
from .models import Couple, Profile
from .security import TokenError, decode_token


def get_current_profile(
    authorization: str | None = Header(default=None),
    db: DbSession = Depends(get_db),
) -> Profile:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing profile token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token, get_settings().secret_key)
    except TokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc

    profile = db.get(Profile, int(payload.get("sub", 0)))
    if profile is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown profile")
    profile._token_pin_verified = bool(payload.get("pin"))  # type: ignore[attr-defined]
    return profile


def get_couple(
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
) -> Couple:
    couple = db.get(Couple, profile.couple_id)
    if couple is None:  # pragma: no cover - referential integrity guarantees this
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Couple not found")
    return couple


def require_private_access(profile: Profile = Depends(get_current_profile)) -> Profile:
    """Gate for private notes when a PIN is configured.

    If the profile has a PIN, the token must have been issued by an unlock that
    verified it. Without a PIN we cannot honestly pretend to verify identity.
    """
    if profile.pin_enabled and not getattr(profile, "_token_pin_verified", False):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Unlock this profile with its PIN to open private content",
        )
    return profile


def get_partner(profile: Profile, db: DbSession) -> Profile:
    partner = (
        db.query(Profile)
        .filter(Profile.couple_id == profile.couple_id, Profile.id != profile.id)
        .order_by(Profile.id)
        .first()
    )
    if partner is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This couple has only one profile")
    return partner
