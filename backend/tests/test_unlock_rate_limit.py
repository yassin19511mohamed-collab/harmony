"""Audit finding H1: brute-force protection on ``POST /profiles/{id}/unlock``."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

from app.config import get_settings

WRONG = "0000"
RIGHT = "4821"


def _set_pin(client, couple, name: str = "Aya", pin: str = RIGHT) -> int:
    profile_id = couple["profiles"][name]["id"]
    response = client.patch(
        f"/api/profiles/{profile_id}",
        headers=couple["private_headers"][name],
        json={"pin": pin},
    )
    assert response.status_code == 200, response.text
    return profile_id


def _unlock(client, profile_id: int, pin: str = WRONG):
    return client.post(f"/api/profiles/{profile_id}/unlock", json={"pin": pin})


def test_repeated_wrong_pins_are_throttled(client, couple):
    aya = _set_pin(client, couple)
    limit = get_settings().unlock_max_failures

    statuses = [_unlock(client, aya).status_code for _ in range(limit + 3)]

    assert statuses[:limit] == [403] * limit
    assert statuses[limit:] == [429] * 3


def test_correct_pin_during_lockout_is_rejected(client, couple):
    aya = _set_pin(client, couple)
    for _ in range(get_settings().unlock_max_failures):
        assert _unlock(client, aya).status_code == 403

    locked = _unlock(client, aya, RIGHT)

    assert locked.status_code == 429
    assert locked.json()["detail"]["code"] == "too_many_attempts"
    assert int(locked.headers["Retry-After"]) > 0
    assert "private_token" not in locked.json()


def test_lockout_expires_and_unlock_recovers(client, couple, monkeypatch):
    monkeypatch.setenv("HARMONY_UNLOCK_MAX_FAILURES", "2")
    monkeypatch.setenv("HARMONY_UNLOCK_LOCKOUT_SECONDS", "0.2")
    get_settings.cache_clear()
    aya = _set_pin(client, couple)

    assert _unlock(client, aya).status_code == 403
    assert _unlock(client, aya).status_code == 403
    assert _unlock(client, aya).status_code == 429

    time.sleep(0.3)
    recovered = _unlock(client, aya, RIGHT)

    assert recovered.status_code == 200
    assert recovered.json()["private_token"]


def test_attempts_across_profile_ids_share_the_address_budget(client, couple, monkeypatch):
    monkeypatch.setenv("HARMONY_UNLOCK_IP_MAX_FAILURES", "4")
    get_settings.cache_clear()
    aya = _set_pin(client, couple, "Aya")
    bassem = _set_pin(client, couple, "Bassem")

    assert _unlock(client, aya).status_code == 403
    assert _unlock(client, aya).status_code == 403
    assert _unlock(client, bassem).status_code == 403
    assert _unlock(client, bassem).status_code == 403

    # The address budget is spent, so the correct PIN and an invented profile id
    # are throttled exactly like the real profile.
    assert _unlock(client, aya, RIGHT).status_code == 429
    assert _unlock(client, bassem, RIGHT).status_code == 429
    assert _unlock(client, 9999).status_code == 429


def test_unknown_profile_returns_the_same_generic_error(client, couple):
    aya = _set_pin(client, couple)

    wrong_pin = _unlock(client, aya)
    unknown = _unlock(client, 9999)

    assert wrong_pin.status_code == unknown.status_code == 403
    assert wrong_pin.json()["detail"] == unknown.json()["detail"]
    body = str(unknown.json()).lower()
    assert "not found" not in body
    assert "profile" not in body


def test_successful_unlock_under_normal_conditions(client, couple):
    aya = _set_pin(client, couple)

    unlocked = _unlock(client, aya, RIGHT)

    assert unlocked.status_code == 200
    payload = unlocked.json()
    private = {"Authorization": f"Bearer {payload['private_token']}"}
    ordinary = {"Authorization": f"Bearer {payload['token']}"}
    assert client.get("/api/onboarding", headers=private).status_code == 200
    assert client.get("/api/onboarding", headers=ordinary).status_code == 403
    # A successful unlock must not leave the profile throttled.
    assert _unlock(client, aya, RIGHT).status_code == 200


def test_existing_private_token_survives_a_lockout(client, couple):
    aya = _set_pin(client, couple)
    payload = _unlock(client, aya, RIGHT).json()
    private = {"Authorization": f"Bearer {payload['private_token']}"}

    for _ in range(get_settings().unlock_max_failures):
        _unlock(client, aya)
    assert _unlock(client, aya, RIGHT).status_code == 429

    # The lockout blocks new unlocks; it does not revoke a session that was
    # already authorised (task 02 behaviour).
    assert client.get("/api/memories", headers=private).status_code == 200


def test_concurrent_attempts_cannot_exceed_the_budget(client, couple):
    aya = _set_pin(client, couple)
    limit = get_settings().unlock_max_failures

    with ThreadPoolExecutor(max_workers=8) as pool:
        statuses = list(pool.map(lambda _: _unlock(client, aya).status_code, range(24)))

    assert 500 not in statuses
    assert set(statuses) <= {403, 429}
    assert statuses.count(403) <= limit
    assert statuses.count(429) >= 1
