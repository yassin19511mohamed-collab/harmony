"""Spaces belong to the browser that created them.

Harmony started as a shared-device app with one database and one couple. Served
on a public address, that model would show every visitor the same spaces, so a
couple is now scoped to the opaque ``harmony_visitor`` cookie. These tests pin
the isolation: two browsers, one database, no overlap.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import VISITOR_COOKIE, app


def _bootstrap(client: TestClient, name: str = "Aya & Bassem") -> dict:
    response = client.post(
        "/api/bootstrap",
        json={"couple_name": name, "partner_a_name": "Aya", "partner_b_name": "Bassem"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_visitor_cookie_is_issued(client):
    assert client.get("/api/bootstrap/status").status_code == 200
    assert VISITOR_COOKIE in client.cookies
    assert len(client.cookies[VISITOR_COOKIE]) >= 32


def test_two_browsers_see_their_own_spaces(client):
    _bootstrap(client, "Aya & Bassem")

    other = TestClient(app)
    with other:
        assert other.get("/api/bootstrap/status").json()["initialized"] is False
        _bootstrap(other, "Nadia & Tarek")

        mine = client.get("/api/bootstrap/status").json()
        theirs = other.get("/api/bootstrap/status").json()

    assert [space["name"] for space in mine["spaces"]] == ["Aya & Bassem"]
    assert [space["name"] for space in theirs["spaces"]] == ["Nadia & Tarek"]
    assert mine["couple"]["name"] == "Aya & Bassem"
    assert theirs["couple"]["name"] == "Nadia & Tarek"


def test_bootstrap_conflict_is_per_browser(client):
    _bootstrap(client)
    duplicate = client.post(
        "/api/bootstrap",
        json={"couple_name": "Other", "partner_a_name": "X", "partner_b_name": "Y"},
    )
    assert duplicate.status_code == 409

    other = TestClient(app)
    with other:
        created = other.post(
            "/api/bootstrap",
            json={"couple_name": "Other", "partner_a_name": "X", "partner_b_name": "Y"},
        )
    assert created.status_code == 201


def test_profile_tokens_still_gate_data_across_browsers(client):
    created = _bootstrap(client)
    token = next(iter(created["tokens"].values()))

    other = TestClient(app)
    with other:
        # A visitor cookie alone reveals nothing without a profile token.
        assert other.get("/api/rooms").status_code == 401
        rooms = other.get("/api/rooms", headers={"Authorization": f"Bearer {token}"})
    assert rooms.status_code == 200
    assert rooms.json()["rooms"] == []
