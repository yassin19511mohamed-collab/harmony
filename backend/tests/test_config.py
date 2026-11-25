"""Configuration must fail closed (audit finding M2).

A misconfigured production deployment must refuse to start rather than run
with the publicly known development signing key, and production error
responses must not echo internals.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import (
    DEV_SECRET_KEY,
    MIN_SECRET_KEY_LENGTH,
    Settings,
    get_settings,
)
from app.main import app

STRONG_KEY = "Q" * 48


def _settings(**overrides) -> Settings:
    # _env_file=None keeps a developer's local .env out of these assertions.
    # Production also refuses the localhost CORS defaults, so tests that do not
    # care about CORS state the same-origin deployment explicitly.
    overrides.setdefault("cors_origins", "")
    return Settings(_env_file=None, **overrides)


def test_production_accepts_a_strong_key():
    settings = _settings(env="production", secret_key=STRONG_KEY)
    assert settings.is_production is True
    assert settings.uses_development_secret is False


def test_production_rejects_a_missing_key():
    with pytest.raises(ValidationError) as excinfo:
        _settings(env="production")
    assert "HARMONY_SECRET_KEY" in str(excinfo.value)


def test_production_rejects_the_development_default_key():
    with pytest.raises(ValidationError) as excinfo:
        _settings(env="production", secret_key=DEV_SECRET_KEY)
    assert "placeholder" in str(excinfo.value)


@pytest.mark.parametrize(
    "secret_key",
    [
        "",
        "   ",
        "short",
        "x" * (MIN_SECRET_KEY_LENGTH - 1),
        "change-me-to-a-long-random-string",
        "test-secret-key-not-for-production",
        "dev-only-something-long-enough-to-pass-length-checks",
    ],
)
def test_production_rejects_empty_or_weak_keys(secret_key):
    with pytest.raises(ValidationError):
        _settings(env="production", secret_key=secret_key)


@pytest.mark.parametrize("env", ["staging", "qa", "prod-ish", "", "prodction"])
def test_unknown_environments_are_rejected(env):
    """Unknown values must not silently fall back to development defaults."""
    with pytest.raises(ValidationError) as excinfo:
        _settings(env=env, secret_key=STRONG_KEY)
    assert "HARMONY_ENV" in str(excinfo.value)


def test_environment_names_are_case_and_space_insensitive():
    assert _settings(env=" Production ", secret_key=STRONG_KEY).is_production is True
    assert _settings(env="TEST").is_production is False


@pytest.mark.parametrize("env", ["development", "dev", "test", "testing"])
def test_development_and_tests_keep_the_convenient_default(env, monkeypatch):
    # conftest exports a test key; clear it to see the built-in fallback.
    monkeypatch.delenv("HARMONY_SECRET_KEY", raising=False)
    settings = _settings(env=env)
    assert settings.secret_key == DEV_SECRET_KEY
    assert settings.is_production is False
    assert settings.uses_development_secret is True


def test_settings_cache_can_be_cleared_after_env_changes(monkeypatch):
    monkeypatch.setenv("HARMONY_ENV", "production")
    monkeypatch.setenv("HARMONY_SECRET_KEY", STRONG_KEY)
    monkeypatch.setenv("HARMONY_CORS_ORIGINS", "")
    get_settings.cache_clear()
    try:
        assert get_settings().is_production is True
    finally:
        get_settings.cache_clear()


def _raise_from_rooms(monkeypatch, message: str) -> None:
    """Make a list endpoint fail; bootstrap always seeds rooms to serialise."""
    from app.routers import rooms as rooms_router

    def boom(_room):
        raise RuntimeError(message)

    monkeypatch.setattr(rooms_router, "room_out", boom)


def _production_headers(couple, profile_name: str) -> dict:
    """A token signed with the production key, for the production-mode client."""
    from app.security import create_token

    settings = get_settings()
    token = create_token(
        couple["profiles"][profile_name]["id"],
        settings.secret_key,
        settings.token_ttl_minutes,
    )
    return {"Authorization": f"Bearer {token}"}


def test_production_error_response_is_generic(client, couple, monkeypatch):
    _raise_from_rooms(monkeypatch, "sqlite3.OperationalError: /secret/path/harmony.db")
    monkeypatch.setenv("HARMONY_ENV", "production")
    monkeypatch.setenv("HARMONY_SECRET_KEY", STRONG_KEY)
    monkeypatch.setenv("HARMONY_CORS_ORIGINS", "")
    get_settings.cache_clear()

    with TestClient(app, raise_server_exceptions=False) as prod_client:
        response = prod_client.get("/api/rooms", headers=_production_headers(couple, "Aya"))

    assert response.status_code == 500
    body = response.json()
    assert body["detail"] == "Internal server error"
    assert body["request_id"]
    serialized = response.text
    for leak in ("RuntimeError", "OperationalError", "/secret/path", "Traceback"):
        assert leak not in serialized


def test_development_error_response_stays_useful(client, couple, monkeypatch):
    _raise_from_rooms(monkeypatch, "boom-in-development")

    # raise_server_exceptions=False so the handler's response is returned.
    with TestClient(app, raise_server_exceptions=False) as dev_client:
        response = dev_client.get("/api/rooms", headers=couple["headers"]["Aya"])

    assert response.status_code == 500
    assert "boom-in-development" in response.json()["detail"]


def test_production_settings_refuse_to_start_with_a_placeholder_key(monkeypatch):
    """The app-level gate, independent of the Settings validator."""
    from types import SimpleNamespace

    import app.main as main_module

    monkeypatch.setenv("HARMONY_ENV", "production")
    monkeypatch.setenv("HARMONY_SECRET_KEY", DEV_SECRET_KEY)
    monkeypatch.setenv("HARMONY_CORS_ORIGINS", "")
    get_settings.cache_clear()
    try:
        with pytest.raises(ValidationError):
            get_settings()
    finally:
        get_settings.cache_clear()

    # Even if a Settings object were built by another path, lifespan refuses it.
    stub = SimpleNamespace(
        is_production=True,
        uses_development_secret=True,
        env="production",
        database_url="sqlite://",
    )
    monkeypatch.setattr(main_module, "get_settings", lambda: stub)
    with pytest.raises(RuntimeError, match="development value"):
        with TestClient(app):
            pass


def test_postgres_urls_are_pointed_at_psycopg():
    from app.db import normalize_url

    assert normalize_url("postgres://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    assert normalize_url("postgresql://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"
    # Already-driver-qualified URLs and SQLite paths pass through untouched.
    assert normalize_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert normalize_url("sqlite:///./data/harmony.db") == "sqlite:///./data/harmony.db"
