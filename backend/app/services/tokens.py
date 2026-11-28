"""Profile tokens, including the account claims that make them revocable."""

from __future__ import annotations

from ..config import get_settings
from ..models import Profile
from ..security import (
    PRIVATE_SCOPE,
    PROFILE_SCOPE,
    create_token,
    private_token_version,
)


def account_claims(profile: Profile) -> tuple[int, int] | None:
    account = profile.account
    if account is None:
        return None
    return account.id, account.session_version


def issue_token(profile: Profile, scope: str) -> str:
    """Sign a token for ``profile`` in ``scope``.

    Every path that hands out a token goes through here, so a token issued by
    unlocking with a PIN is revocable in exactly the same way as one issued at
    sign-in.
    """
    settings = get_settings()
    claims = account_claims(profile)
    if scope == PRIVATE_SCOPE:
        return create_token(
            profile.id,
            settings.secret_key,
            settings.private_token_ttl_minutes,
            scope=PRIVATE_SCOPE,
            private_version=private_token_version(profile.pin_hash, settings.secret_key),
            account=claims,
        )
    return create_token(
        profile.id,
        settings.secret_key,
        settings.token_ttl_minutes,
        scope=PROFILE_SCOPE,
        account=claims,
    )
