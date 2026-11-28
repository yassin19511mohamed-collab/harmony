"""Shared FastAPI dependencies: authentication and scoping."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session as DbSession

from .config import get_settings
from .db import get_db
from .models import Account, Couple, Profile
from .security import (
    PRIVATE_SCOPE,
    TokenError,
    decode_token,
    private_token_version,
)

PRIVATE_ACCESS_DETAIL = {
    "code": "private_access_required",
    "message": "Unlock this profile to open private content",
}


def _profile_from_token(
    authorization: str | None, db: DbSession, *, required_scope: str | None
) -> tuple[Profile, dict]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing profile token")
    token = authorization.split(" ", 1)[1].strip()
    try:
        payload = decode_token(token, get_settings().secret_key, required_scope=required_scope)
    except TokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc

    profile = db.get(Profile, payload["sub"])
    if profile is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown profile")
    if "acc" in payload:
        # Account-backed profiles are revocable: a password change or "sign out
        # everywhere" bumps session_version and every older token dies with it.
        account = db.get(Account, payload["acc"])
        if account is None or account.id != profile.account_id:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown account")
        if payload.get("ver") != account.session_version:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Session ended")
    return profile, payload


def client_address(request: Request) -> str | None:
    """The caller's address, honouring X-Forwarded-For only when configured.

    ``HARMONY_TRUSTED_PROXY_HOPS`` says how many proxies of our own sit in
    front, and the entry that many places from the right is the one they added.
    With the default of 0 the header is ignored, because a client can send any
    value it likes and would otherwise reset its own rate-limit budget.
    """
    hops = get_settings().trusted_proxy_hops
    if hops > 0:
        forwarded = request.headers.get("x-forwarded-for", "")
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else None


def optional_profile(
    authorization: str | None = Header(default=None),
    db: DbSession = Depends(get_db),
) -> Profile | None:
    """The profile named by a token, or None when the caller has no valid one.

    Used where an anonymous caller is legitimate — the door's status call — but
    a signed-in caller should also see their account's space.
    """
    if not authorization:
        return None
    try:
        profile, _payload = _profile_from_token(authorization, db, required_scope=None)
    except HTTPException:
        return None
    return profile


def get_visitor_key(request: Request) -> str:
    """The browser identity set by the visitor middleware."""
    key = getattr(request.state, "visitor_key", None)
    if not key:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Visitor identity missing")
    return key


def get_current_profile(
    authorization: str | None = Header(default=None),
    db: DbSession = Depends(get_db),
) -> Profile:
    """Ordinary profile access.

    A private-scope token also satisfies this, because it is strictly stronger
    and belongs to the same profile. A private token is only honoured while the
    profile's PIN state still matches the ``pv`` claim.
    """
    profile, payload = _profile_from_token(authorization, db, required_scope=None)
    private_ok = False
    # A profile without a PIN never has private access, whatever a stale token
    # claims: private content stays closed until the owner sets one (H-1).
    if payload.get("scope") == PRIVATE_SCOPE and profile.pin_hash:
        expected = private_token_version(profile.pin_hash, get_settings().secret_key)
        private_ok = payload.get("pv") == expected
    profile._has_private_scope = private_ok  # type: ignore[attr-defined]
    return profile


def get_couple(
    profile: Profile = Depends(get_current_profile),
    db: DbSession = Depends(get_db),
) -> Couple:
    couple = db.get(Couple, profile.couple_id)
    if couple is None:  # pragma: no cover - referential integrity guarantees this
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Couple not found")
    return couple


def has_private_access(profile: Profile) -> bool:
    return bool(getattr(profile, "_has_private_scope", False))


def require_private_access(profile: Profile = Depends(get_current_profile)) -> Profile:
    """Gate for private onboarding notes and private memories.

    Only a private-scope token whose ``pv`` claim still matches the profile's
    PIN state passes, so ordinary access never implies private access.
    """
    if not has_private_access(profile):
        raise HTTPException(status.HTTP_403_FORBIDDEN, PRIVATE_ACCESS_DETAIL)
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

