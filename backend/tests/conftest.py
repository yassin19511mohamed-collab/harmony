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

from app.db import Base, engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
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
    rooms = client.get("/api/rooms", headers=headers["Aya"]).json()["rooms"]
    return {
        "profiles": profiles,
        "headers": headers,
        "rooms": {room["title"]: room for room in rooms},
    }
