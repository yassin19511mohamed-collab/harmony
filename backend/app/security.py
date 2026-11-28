"""Password (PIN) hashing and signed tokens.

Threat model note (deliberately honest): a local PIN is a *convenience* lock.
Anyone with full access to the device and its storage can bypass it. The API
therefore never claims PINs provide strong security; real authentication is a
later phase. What the tokens do guarantee is that the server, not the browser,
decides whether private content may be returned.

Two scopes exist:

``profile``
    Issued by bootstrap or unlock. Grants ordinary app access only. It can never
    read private onboarding notes or private memories.

``private``
    Issued only by ``POST /profiles/{id}/unlock``, is short lived, and carries a
    ``pv`` claim derived from the profile's current PIN hash. Changing or
    clearing the PIN changes ``pv``, so every older private token stops working.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time

PBKDF2_ITERATIONS = 210_000

PROFILE_SCOPE = "profile"
PRIVATE_SCOPE = "private"
SCOPES = {PROFILE_SCOPE, PRIVATE_SCOPE}


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def hash_secret(pin: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${_b64encode(salt)}${_b64encode(digest)}"


def verify_secret(pin: str, stored: str | None) -> bool:
    """Check a PIN against its stored hash.

    A profile without a hash has no PIN to verify, so this returns ``False``: an
    absent PIN is never accepted as proof of anything (audit finding H-1).
    """
    if not stored:
        return False
    try:
        algorithm, iterations, salt_b64, digest_b64 = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        expected = _b64decode(digest_b64)
        candidate = hashlib.pbkdf2_hmac(
            "sha256", pin.encode("utf-8"), _b64decode(salt_b64), int(iterations)
        )
        return hmac.compare_digest(candidate, expected)
    except (ValueError, TypeError):
        return False


_DUMMY_PIN_HASH: str | None = None


def spend_pin_verification(pin: str) -> None:
    """Burn one PBKDF2 verification for a profile that does not exist.

    Without it a request for an unknown profile returns much faster than a
    wrong PIN, which leaks whether the profile exists.
    """
    global _DUMMY_PIN_HASH
    if _DUMMY_PIN_HASH is None:
        _DUMMY_PIN_HASH = hash_secret(secrets.token_hex(16))
    verify_secret(pin, _DUMMY_PIN_HASH)


# PINs and account passwords go through the same PBKDF2 routine; the names
# document intent at each call site.
hash_pin = hash_secret
verify_pin = verify_secret
hash_password = hash_secret
verify_password = verify_secret


class TokenError(Exception):
    pass


def private_token_version(pin_hash: str | None, secret: str) -> str:
    """Opaque marker for the profile's current PIN state.

    Changing or clearing the PIN changes this value, which invalidates private
    tokens issued earlier. It is an HMAC, so the stored PIN hash is never
    exposed to a client.
    """
    material = (pin_hash or "no-pin").encode("utf-8")
    return hmac.new(secret.encode("utf-8"), material, hashlib.sha256).hexdigest()[:16]


def create_token(
    profile_id: int,
    secret: str,
    ttl_minutes: int,
    scope: str = PROFILE_SCOPE,
    private_version: str | None = None,
    account: tuple[int, int] | None = None,
) -> str:
    """Sign a profile token.

    ``account`` carries (account id, session version) for profiles that belong
    to an account. Bumping the account's version invalidates every token it
    signed, which is how "sign out everywhere" and password changes revoke.
    """
    if scope not in SCOPES:
        raise ValueError(f"Unknown token scope: {scope}")
    payload: dict = {
        "sub": profile_id,
        "exp": int(time.time()) + ttl_minutes * 60,
        "scope": scope,
        "nonce": secrets.token_hex(8),
    }
    if account is not None:
        payload["acc"], payload["ver"] = account[0], account[1]
    if scope == PRIVATE_SCOPE:
        payload["pv"] = private_version or ""
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def decode_token(token: str, secret: str, required_scope: str | None = None) -> dict:
    """Verify signature, expiry, scope and claim types.

    Every failure is a ``TokenError``: callers turn that into a 401 and never
    see a traceback.
    """
    try:
        body, signature = token.split(".", 1)
    except ValueError as exc:
        raise TokenError("malformed token") from exc
    try:
        expected = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64decode(signature), expected):
            raise TokenError("invalid signature")
    except (binascii.Error, ValueError, UnicodeEncodeError) as exc:
        raise TokenError("malformed token") from exc
    try:
        payload = json.loads(_b64decode(body))
    except (binascii.Error, ValueError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise TokenError("invalid payload") from exc
    if not isinstance(payload, dict):
        raise TokenError("invalid payload")

    subject = payload.get("sub")
    expires = payload.get("exp")
    scope = payload.get("scope")
    if not isinstance(subject, int) or isinstance(subject, bool) or subject <= 0:
        raise TokenError("invalid subject")
    if not isinstance(expires, int) or isinstance(expires, bool):
        raise TokenError("invalid expiry")
    if expires < int(time.time()):
        raise TokenError("token expired")
    if scope not in SCOPES:
        raise TokenError("invalid scope")
    for claim in ("acc", "ver"):
        if claim in payload and (
            not isinstance(payload[claim], int) or isinstance(payload[claim], bool)
        ):
            raise TokenError("invalid account claims")
    if required_scope is not None and scope != required_scope:
        raise TokenError("insufficient token scope")
    return payload

