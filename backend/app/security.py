"""Password (PIN) hashing and signed profile tokens.

Threat model note (deliberately honest): a local PIN is a *convenience* lock.
Anyone with full access to the device and its storage can bypass it. The API
therefore never claims PINs provide strong security; real authentication is a
later phase. What the PIN does guarantee is that the app does not *show* private
content without it.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time

PBKDF2_ITERATIONS = 210_000


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${_b64encode(salt)}${_b64encode(digest)}"


def verify_pin(pin: str, stored: str | None) -> bool:
    if not stored:
        return True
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


class TokenError(Exception):
    pass


def create_token(profile_id: int, secret: str, ttl_minutes: int, pin_verified: bool) -> str:
    payload = {
        "sub": profile_id,
        "exp": int(time.time()) + ttl_minutes * 60,
        "pin": pin_verified,
        "nonce": secrets.token_hex(8),
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def decode_token(token: str, secret: str) -> dict:
    try:
        body, signature = token.split(".", 1)
    except ValueError as exc:
        raise TokenError("malformed token") from exc
    expected = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    if not hmac.compare_digest(_b64decode(signature), expected):
        raise TokenError("invalid signature")
    try:
        payload = json.loads(_b64decode(body))
    except (ValueError, json.JSONDecodeError) as exc:
        raise TokenError("invalid payload") from exc
    if int(payload.get("exp", 0)) < int(time.time()):
        raise TokenError("token expired")
    return payload
