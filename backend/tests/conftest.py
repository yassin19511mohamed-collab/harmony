"""Test fixtures.

The environment is configured before importing the app so the engine points at
a throwaway SQLite file instead of development data.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

TMP_DIR = Path(tempfile.mkdtemp(prefix="harmony-tests-"))
os.environ["HARMONY_DATABASE_URL"] = f"sqlite:///{TMP_DIR / 'test.db'}"
os.environ["HARMONY_SECRET_KEY"] = "test-secret-key-not-for-production"
os.environ["HARMONY_AI_PROVIDER"] = "heuristic"
os.environ["HARMONY_ENV"] = "test"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.rate_limit import space_limiter, unlock_limiter  # noqa: E402
from app.routers.accounts import login_limiter, signup_limiter  # noqa: E402

# Bootstrap no longer creates rooms: a new space starts empty so nothing appears
# that the couple did not make. Tests that need rooms create these.
STARTER_ROOMS = [
    {
        "title": "General Relationship",
        "description": "Everyday life, feelings and how things are going.",
        "icon": "heart",
    },
    {
        "title": "Communication Issues",
        "description": "How you talk, listen and repair after disagreements.",
        "icon": "chat",
    },
    {
        "title": "Future Plans",
        "description": "Marriage, children, money, home and career.",
        "icon": "compass",
    },
    {
        "title": "Trust and Understanding",
        "description": "Trust, honesty, jealousy and feeling understood.",
        "icon": "shield",
    },
]


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    # Rate-limit state is process-local, so it must not leak between tests.
    unlock_limiter.reset()
    space_limiter.reset()
    login_limiter.reset()
    signup_limiter.reset()
    get_settings.cache_clear()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def couple(client):
    response = client.post(
        "/api/bootstrap",
        json={
            "couple_name": "Aya & Bassem",
            "partner_a_name": "Aya",
            "partner_b_name": "Bassem",
            "partner_a_language": "en",
            "partner_b_language": "ar",
        },
    )
    assert response.status_code == 201, response.text
    data = response.json()
    tokens = data["tokens"]
    profiles = {profile["display_name"]: profile for profile in data["profiles"]}
    headers = {
        name: {"Authorization": f"Bearer {tokens[str(profile['id'])]}"}
        for name, profile in profiles.items()
    }
    # Private content is closed until a profile has a PIN (audit finding H-1),
    # so every fixture profile sets its own and unlocks with it.
    pins = {name: f"{profile['id']}mint" for name, profile in profiles.items()}
    for name, profile in profiles.items():
        created = client.post(
            f"/api/profiles/{profile['id']}/pin",
            headers=headers[name],
            json={"pin": pins[name]},
        )
        assert created.status_code == 200, created.text
    private_headers = {
        name: {
            "Authorization": f"Bearer {unlock(client, profile['id'], pins[name])['private_token']}"
        }
        for name, profile in profiles.items()
    }
    rooms = {}
    for room in STARTER_ROOMS:
        created = client.post("/api/rooms", headers=headers["Aya"], json=room)
        assert created.status_code == 201, created.text
        rooms[room["title"]] = created.json()["room"]
    return {
        "profiles": profiles,
        "headers": headers,
        "private_headers": private_headers,
        "pins": pins,
        "rooms": rooms,
    }


def unlock(client, profile_id: int, pin: str) -> dict:
    """Exchange the profile's PIN for both tokens."""
    response = client.post(f"/api/profiles/{profile_id}/unlock", json={"pin": pin})
    assert response.status_code == 200, response.text
    return response.json()

