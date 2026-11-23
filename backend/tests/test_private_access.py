"""Audit finding H-1: private access must fail closed without a PIN.

The rule these tests protect: a private token is only ever issued after a PIN
has been verified. A profile with no PIN has no private access at all, so an
unauthenticated caller can no longer read private notes or private memories
merely because the owner never set one.
"""

from __future__ import annotations

from app.security import create_token, private_token_version

SECRET = "test-secret-key-not-for-production"
PIN_A = "8421"
PIN_B = "9315"
PRIVATE_NOTE = "I am saving money in case I need to leave."
PRIVATE_MEMORY = "The argument on Sunday still hurts."


def _bootstrap(client):
    response = client.post(
        "/api/bootstrap",
        json={"couple_name": "Aya & Bassem", "partner_a_name": "Aya", "partner_b_name": "Bassem"},
    )
    assert response.status_code == 201, response.text
    data = response.json()
    names = {profile["display_name"]: profile["id"] for profile in data["profiles"]}
    headers = {
        name: {"Authorization": f"Bearer {data['tokens'][str(profile_id)]}"}
        for name, profile_id in names.items()
    }
    return names, headers


def _set_pin(client, profile_id, headers, pin):
    response = client.post(f"/api/profiles/{profile_id}/pin", headers=headers, json={"pin": pin})
    assert response.status_code == 200, response.text
    return response.json()["profile"]


def _unlock(client, profile_id, pin):
    return client.post(f"/api/profiles/{profile_id}/unlock", json={"pin": pin})


def _private(client, profile_id, pin):
    data = _unlock(client, profile_id, pin)
    assert data.status_code == 200, data.text
    token = data.json()["private_token"]
    assert token
    return {"Authorization": f"Bearer {token}"}


def _seed_private(client, headers, note=PRIVATE_NOTE, memory=PRIVATE_MEMORY):
    saved = client.put(
        "/api/onboarding",
        headers=headers,
        json={
            "answers": [{"topic_key": "trust_honesty", "note": note, "share_with_partner": False}],
            "completed": True,
        },
    )
    assert saved.status_code == 200, saved.text
    created = client.post(
        "/api/memories", headers=headers, json={"content": memory, "scope": "private"}
    )
    assert created.status_code == 201, created.text


def _pinless_in_database(profile_id: int) -> None:
    """Simulate an installation that predates the rule: private data, no PIN."""
    from app.db import SessionLocal
    from app.models import Profile

    with SessionLocal() as db:
        profile = db.get(Profile, profile_id)
        profile.pin_hash = None
        db.commit()


def test_pinless_unlock_returns_no_private_token(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]

    # Exactly the request the audit used: no PIN, no credential.
    response = _unlock(client, aya, "")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["private_token"] is None
    assert body["pin_required"] is True
    assert body["token"]

    ordinary = {"Authorization": f"Bearer {body['token']}"}
    for path in ("/api/onboarding", "/api/memories"):
        denied = client.get(path, headers=ordinary)
        assert denied.status_code == 403, path
        assert denied.json()["detail"]["code"] == "private_access_required"

    # The ordinary token still reaches ordinary screens.
    assert client.get("/api/me", headers=ordinary).status_code == 200


def test_existing_install_without_a_pin_stays_closed(client):
    """A profile that already holds private notes but has no PIN."""
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)
    _seed_private(client, _private(client, aya, PIN_A))

    _pinless_in_database(aya)

    response = _unlock(client, aya, "")
    assert response.status_code == 200
    assert response.json()["private_token"] is None
    ordinary = {"Authorization": f"Bearer {response.json()['token']}"}
    assert client.get("/api/onboarding", headers=ordinary).status_code == 403
    assert PRIVATE_NOTE not in client.get("/api/onboarding", headers=ordinary).text
    assert PRIVATE_MEMORY not in client.get("/api/memories", headers=ordinary).text

    # A private token minted for the "no PIN" state is not accepted either.
    legacy = create_token(
        aya, SECRET, 20, scope="private", private_version=private_token_version(None, SECRET)
    )
    stale = {"Authorization": f"Bearer {legacy}"}
    assert client.get("/api/onboarding", headers=stale).status_code == 403
    assert client.get("/api/memories", headers=stale).status_code == 403


def test_ordinary_token_cannot_read_private_content(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)
    _seed_private(client, _private(client, aya, PIN_A))

    for path in ("/api/onboarding", "/api/memories"):
        response = client.get(path, headers=headers["Aya"])
        assert response.status_code == 403, path
        assert "private_access_required" in response.text
        assert PRIVATE_NOTE not in response.text


def test_wrong_pin_is_rejected_without_a_token(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)

    wrong = _unlock(client, aya, "0000")
    assert wrong.status_code == 403
    assert wrong.json()["detail"]["code"] == "unlock_failed"
    assert "private_token" not in wrong.text

    empty = _unlock(client, aya, "")
    assert empty.status_code == 403
    assert "private_token" not in empty.text


def test_correct_pin_unlocks_private_access(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)
    private = _private(client, aya, PIN_A)
    _seed_private(client, private)

    assert PRIVATE_NOTE in client.get("/api/onboarding", headers=private).text
    assert PRIVATE_MEMORY in client.get("/api/memories", headers=private).text

    unlocked = _unlock(client, aya, PIN_A).json()
    assert unlocked["private_token"] != unlocked["token"]
    assert unlocked["pin_required"] is False


def test_expired_private_token_is_rejected(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)
    _seed_private(client, _private(client, aya, PIN_A))

    from app.db import SessionLocal
    from app.models import Profile

    with SessionLocal() as db:
        stored = db.get(Profile, aya).pin_hash
    expired = create_token(
        aya, SECRET, -1, scope="private", private_version=private_token_version(stored, SECRET)
    )
    response = client.get("/api/onboarding", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401
    assert "expired" in response.text


def test_pin_change_invalidates_older_private_tokens(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)
    older = _private(client, aya, PIN_A)
    _seed_private(client, older)

    changed = client.patch(f"/api/profiles/{aya}", headers=older, json={"pin": PIN_B})
    assert changed.status_code == 200
    assert client.get("/api/onboarding", headers=older).status_code == 403

    renewed = _private(client, aya, PIN_B)
    assert PRIVATE_NOTE in client.get("/api/onboarding", headers=renewed).text


def test_partners_keep_independent_private_access(client):
    names, headers = _bootstrap(client)
    aya, bassem = names["Aya"], names["Bassem"]
    _set_pin(client, aya, headers["Aya"], PIN_A)
    _set_pin(client, bassem, headers["Bassem"], PIN_B)

    aya_private = _private(client, aya, PIN_A)
    bassem_private = _private(client, bassem, PIN_B)
    _seed_private(client, aya_private, note="AYA-ONLY", memory="AYA-MEMORY")
    _seed_private(client, bassem_private, note="BASSEM-ONLY", memory="BASSEM-MEMORY")

    assert "AYA-ONLY" in client.get("/api/onboarding", headers=aya_private).text
    assert "BASSEM-ONLY" not in client.get("/api/onboarding", headers=aya_private).text
    assert "BASSEM-MEMORY" not in client.get("/api/memories", headers=aya_private).text

    # Each PIN only opens its own profile.
    assert _unlock(client, aya, PIN_B).status_code == 403
    assert _unlock(client, bassem, PIN_A).status_code == 403

    # Revoking one partner's private access leaves the other working.
    assert client.get("/api/onboarding", headers=bassem_private).status_code == 200


def test_first_pin_requires_the_profiles_own_token(client):
    names, headers = _bootstrap(client)
    aya, bassem = names["Aya"], names["Bassem"]

    anonymous = client.post(f"/api/profiles/{aya}/pin", json={"pin": PIN_A})
    assert anonymous.status_code == 401

    # The other partner cannot protect (or claim) this profile.
    other = client.post(f"/api/profiles/{aya}/pin", headers=headers["Bassem"], json={"pin": PIN_A})
    assert other.status_code == 403
    assert client.get("/api/me", headers=headers["Bassem"]).json()["profile"]["id"] == bassem

    own = client.post(f"/api/profiles/{aya}/pin", headers=headers["Aya"], json={"pin": PIN_A})
    assert own.status_code == 200
    assert own.json()["profile"]["pin_enabled"] is True


def test_first_pin_cannot_replace_an_existing_pin(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)

    conflict = client.post(f"/api/profiles/{aya}/pin", headers=headers["Aya"], json={"pin": PIN_B})
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "pin_already_set"

    # The original PIN is still the only way in.
    assert _unlock(client, aya, PIN_A).status_code == 200
    assert _unlock(client, aya, PIN_B).status_code == 403


def test_short_pin_is_rejected(client):
    names, headers = _bootstrap(client)
    response = client.post(
        f"/api/profiles/{names['Aya']}/pin", headers=headers["Aya"], json={"pin": "12"}
    )
    assert response.status_code == 422


def test_clearing_the_pin_closes_private_access_again(client):
    names, headers = _bootstrap(client)
    aya = names["Aya"]
    _set_pin(client, aya, headers["Aya"], PIN_A)
    private = _private(client, aya, PIN_A)
    _seed_private(client, private)

    cleared = client.patch(f"/api/profiles/{aya}", headers=private, json={"clear_pin": True})
    assert cleared.status_code == 200
    assert client.get("/api/onboarding", headers=private).status_code == 403

    response = _unlock(client, aya, "")
    assert response.status_code == 200
    assert response.json()["private_token"] is None
    assert response.json()["pin_required"] is True
    ordinary = {"Authorization": f"Bearer {response.json()['token']}"}
    assert client.get("/api/onboarding", headers=ordinary).status_code == 403
    assert PRIVATE_NOTE not in client.get("/api/onboarding", headers=ordinary).text


def test_pin_setup_uses_the_unlock_throttle(client, monkeypatch):
    """The first-PIN endpoint shares H1's guards, so it cannot be spammed."""
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "unlock_ip_max_failures", 3)

    names, headers = _bootstrap(client)
    aya, bassem = names["Aya"], names["Bassem"]
    _set_pin(client, bassem, headers["Bassem"], PIN_B)

    # Burn the shared address budget on the profile that has a PIN to verify.
    for _ in range(3):
        assert _unlock(client, bassem, "0000").status_code == 403

    blocked = client.post(f"/api/profiles/{aya}/pin", headers=headers["Aya"], json={"pin": PIN_A})
    assert blocked.status_code == 429
    assert "retry_after" in blocked.json()["detail"]
    # And nothing was written while the address was blocked.
    profile = client.get("/api/me", headers=headers["Aya"]).json()["profile"]
    assert profile["pin_enabled"] is False
