"""Accounts, sign-in and the invite that seats a second partner."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import Account, Couple, Invitation, Profile

PASSWORD = "correct horse battery"


def signup(client: TestClient, email: str = "aya@example.com", name: str = "Aya", **extra):
    return client.post(
        "/api/auth/signup",
        json={"email": email, "password": PASSWORD, "display_name": name, **extra},
    )


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_signup_creates_account_couple_and_one_seat(client):
    response = signup(client)
    assert response.status_code == 201, response.text
    data = response.json()
    assert data["account"]["email"] == "aya@example.com"
    assert data["couple"]["name"] == "Aya's space"
    assert data["profile"]["display_name"] == "Aya"
    assert len(data["profiles"]) == 1
    assert data["partner_joined"] is False
    assert data["seats_left"] == 1

    rooms = client.get("/api/rooms", headers=auth(data["token"]))
    assert rooms.status_code == 200
    assert rooms.json()["rooms"] == []


def test_signup_rejects_an_email_that_is_taken(client):
    assert signup(client).status_code == 201
    again = signup(client, name="Someone else")
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "email_taken"


def test_signup_normalises_the_email(client):
    assert signup(client, email="  Aya@Example.COM ").json()["account"]["email"] == "aya@example.com"
    login = client.post(
        "/api/auth/login", json={"email": "AYA@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200


def test_signup_refuses_short_passwords_and_bad_emails(client):
    weak = client.post(
        "/api/auth/signup",
        json={"email": "b@example.com", "password": "short", "display_name": "B"},
    )
    assert weak.status_code == 422
    malformed = client.post(
        "/api/auth/signup",
        json={"email": "not-an-email", "password": PASSWORD, "display_name": "B"},
    )
    assert malformed.status_code == 422


def test_a_wrong_password_and_an_unknown_email_answer_identically(client):
    assert signup(client).status_code == 201
    wrong = client.post("/api/auth/login", json={"email": "aya@example.com", "password": "nope"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_works_from_a_machine_that_never_saw_the_signup(client):
    token = signup(client).json()["token"]
    other = TestClient(app)  # a different browser: its own visitor cookie
    me = other.get("/api/auth/me", headers=auth(token))
    assert me.status_code == 200
    assert me.json()["account"]["email"] == "aya@example.com"

    login = other.post(
        "/api/auth/login", json={"email": "aya@example.com", "password": PASSWORD}
    )
    assert login.status_code == 200
    assert other.get("/api/rooms", headers=auth(login.json()["token"])).status_code == 200


def test_status_lists_the_account_space_for_a_signed_in_browser(client):
    token = signup(client).json()["token"]
    other = TestClient(app)
    assert other.get("/api/bootstrap/status").json()["initialized"] is False
    signed_in = other.get("/api/bootstrap/status", headers=auth(token)).json()
    assert signed_in["initialized"] is True
    assert signed_in["couple"]["name"] == "Aya's space"


def test_changing_the_password_revokes_every_old_token(client):
    token = signup(client).json()["token"]
    changed = client.post(
        "/api/auth/password",
        headers=auth(token),
        json={"current_password": PASSWORD, "new_password": "a brand new phrase"},
    )
    assert changed.status_code == 200, changed.text
    assert client.get("/api/rooms", headers=auth(token)).status_code == 401
    fresh = changed.json()["token"]
    assert client.get("/api/rooms", headers=auth(fresh)).status_code == 200

    login = client.post(
        "/api/auth/login", json={"email": "aya@example.com", "password": "a brand new phrase"}
    )
    assert login.status_code == 200


def test_changing_the_password_needs_the_current_one(client):
    token = signup(client).json()["token"]
    refused = client.post(
        "/api/auth/password",
        headers=auth(token),
        json={"current_password": "wrong", "new_password": "another long phrase"},
    )
    assert refused.status_code == 403
    assert client.get("/api/rooms", headers=auth(token)).status_code == 200


def test_sign_out_everywhere_kills_the_token(client):
    token = signup(client).json()["token"]
    assert client.post("/api/auth/logout-all", headers=auth(token)).status_code == 204
    assert client.get("/api/rooms", headers=auth(token)).status_code == 401


def test_an_invitation_seats_a_second_partner_on_another_device(client):
    aya = signup(client).json()

    invite = client.post("/api/invites", headers=auth(aya["token"]))
    assert invite.status_code == 201, invite.text
    token = invite.json()["token"]

    # The preview works without any account, so the link can be opened cold.
    preview = TestClient(app).get(f"/api/invites/{token}")
    assert preview.status_code == 200
    assert preview.json()["couple_name"] == "Aya's space"
    assert preview.json()["invited_by"] == "Aya"

    partner = TestClient(app)  # Bassem's own phone
    joined = partner.post(
        "/api/auth/signup",
        json={
            "email": "bassem@example.com",
            "password": PASSWORD,
            "display_name": "Bassem",
            "invite_token": token,
        },
    )
    assert joined.status_code == 201, joined.text
    bassem = joined.json()
    assert bassem["couple"]["id"] == aya["couple"]["id"]
    assert bassem["partner_joined"] is True
    assert bassem["seats_left"] == 0

    # Both accounts now see the same shared space, each with their own token.
    room = client.post(
        "/api/rooms", headers=auth(aya["token"]), json={"title": "Our room", "description": ""}
    )
    assert room.status_code == 201
    seen = partner.get("/api/rooms", headers=auth(bassem["token"]))
    assert [item["title"] for item in seen.json()["rooms"]] == ["Our room"]

    me = client.get("/api/auth/me", headers=auth(aya["token"])).json()
    assert me["partner_joined"] is True
    assert {item["display_name"] for item in me["profiles"]} == {"Aya", "Bassem"}


def test_an_invitation_cannot_be_used_twice(client):
    aya = signup(client).json()
    token = client.post("/api/invites", headers=auth(aya["token"])).json()["token"]
    first = signup(client, email="bassem@example.com", name="Bassem", invite_token=token)
    assert first.status_code == 201
    second = signup(client, email="third@example.com", name="Third", invite_token=token)
    assert second.status_code == 410
    assert "already been used" in second.json()["detail"]


def test_no_invitation_when_the_space_is_already_full(client):
    aya = signup(client).json()
    token = client.post("/api/invites", headers=auth(aya["token"])).json()["token"]
    bassem = signup(client, email="bassem@example.com", name="Bassem", invite_token=token).json()
    full = client.post("/api/invites", headers=auth(bassem["token"]))
    assert full.status_code == 409
    assert full.json()["detail"] == "This space already has two partners"


def test_an_expired_invitation_is_refused(client):
    aya = signup(client).json()
    token = client.post("/api/invites", headers=auth(aya["token"])).json()["token"]
    with SessionLocal() as db:
        invite = db.scalars(select(Invitation)).one()
        invite.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    expired = signup(client, email="bassem@example.com", name="Bassem", invite_token=token)
    assert expired.status_code == 410


def test_an_unknown_invitation_token_is_refused(client):
    signup(client)
    assert client.get("/api/invites/not-a-real-token-value").status_code == 404
    refused = signup(
        client, email="b@example.com", name="B", invite_token="not-a-real-token-value"
    )
    assert refused.status_code == 404


def test_signing_in_repeatedly_is_throttled(client):
    signup(client)
    statuses = [
        client.post(
            "/api/auth/login", json={"email": "aya@example.com", "password": "wrong"}
        ).status_code
        for _ in range(12)
    ]
    assert 429 in statuses
    blocked = client.post(
        "/api/auth/login", json={"email": "aya@example.com", "password": PASSWORD}
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "too_many_attempts"


def test_accepting_an_invite_moves_an_empty_space_over(client):
    # Bassem signed up on his own first, then receives the link.
    bassem = signup(client, email="bassem@example.com", name="Bassem").json()
    aya = signup(client, email="aya@example.com", name="Aya").json()
    token = client.post("/api/invites", headers=auth(aya["token"])).json()["token"]

    moved = client.post(f"/api/invites/{token}/accept", headers=auth(bassem["token"]))
    assert moved.status_code == 200, moved.text
    assert moved.json()["couple"]["id"] == aya["couple"]["id"]
    with SessionLocal() as db:
        assert db.query(Couple).count() == 1
        assert db.query(Profile).count() == 2


def test_accepting_is_refused_when_the_space_has_history(client):
    bassem = signup(client, email="bassem@example.com", name="Bassem").json()
    client.post("/api/rooms", headers=auth(bassem["token"]), json={"title": "Mine"})
    aya = signup(client, email="aya@example.com", name="Aya").json()
    token = client.post("/api/invites", headers=auth(aya["token"])).json()["token"]

    refused = client.post(f"/api/invites/{token}/accept", headers=auth(bassem["token"]))
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "space_not_empty"


def test_deleting_an_account_needs_the_password_and_removes_the_space(client):
    aya = signup(client).json()
    refused = client.request(
        "DELETE", "/api/auth/me", headers=auth(aya["token"]), json={"password": "wrong"}
    )
    assert refused.status_code == 403
    assert client.get("/api/rooms", headers=auth(aya["token"])).status_code == 200

    done = client.request(
        "DELETE", "/api/auth/me", headers=auth(aya["token"]), json={"password": PASSWORD}
    )
    assert done.status_code == 204
    assert client.get("/api/rooms", headers=auth(aya["token"])).status_code == 401
    with SessionLocal() as db:
        assert db.query(Account).count() == 0
        assert db.query(Profile).count() == 0
        assert db.query(Couple).count() == 0


def test_deleting_an_account_leaves_the_partner_alone(client):
    aya = signup(client).json()
    token = client.post("/api/invites", headers=auth(aya["token"])).json()["token"]
    bassem = signup(client, email="bassem@example.com", name="Bassem", invite_token=token).json()

    client.request(
        "DELETE", "/api/auth/me", headers=auth(aya["token"]), json={"password": PASSWORD}
    )
    remaining = client.get("/api/auth/me", headers=auth(bassem["token"]))
    assert remaining.status_code == 200
    assert remaining.json()["profiles"][0]["display_name"] == "Bassem"
    assert remaining.json()["partner_joined"] is False


def test_a_pin_is_still_needed_for_private_content_on_an_account(client):
    # Signing in is who you are; the PIN is what opens private notes on a
    # device somebody else can pick up.
    aya = signup(client).json()
    invite = client.post("/api/invites", headers=auth(aya["token"])).json()["token"]
    signup(client, email="bassem@example.com", name="Bassem", invite_token=invite)

    headers = auth(aya["token"])
    assert client.get("/api/onboarding", headers=headers).status_code == 403
    assert client.post(
        f"/api/profiles/{aya['profile']['id']}/pin", headers=headers, json={"pin": "4821"}
    ).status_code == 200
    unlocked = client.post(f"/api/profiles/{aya['profile']['id']}/unlock", json={"pin": "4821"})
    assert unlocked.status_code == 200
    private = unlocked.json()["private_token"]
    assert client.get("/api/onboarding", headers=auth(private)).status_code == 200
