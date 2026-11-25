"""Transport and abuse-control hardening.

The app is served from one origin, so the browser can be told to load nothing
else. These tests pin the headers that enforce that, the no-store rule for
personal API responses, the production-only HSTS, the refusal of localhost CORS
origins in production, and the budget on unauthenticated space creation.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import app
from app.rate_limit import space_limiter


@pytest.fixture()
def fresh_space_budget():
    space_limiter.reset()
    yield
    space_limiter.reset()


def test_browser_security_headers_are_present(client):
    response = client.get("/api/health")
    csp = response.headers["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "fonts.googleapis.com" not in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cross-origin-opener-policy"] == "same-origin"
    assert "camera=()" in response.headers["permissions-policy"]


def test_personal_api_responses_are_not_cacheable(client):
    response = client.get("/api/bootstrap/status")
    assert response.headers["cache-control"] == "no-store"


def test_static_assets_keep_their_own_caching(client):
    # index.html is served by the SPA fallback and must not inherit no-store.
    response = client.get("/")
    if response.status_code == 200:
        assert response.headers.get("cache-control") != "no-store"


def test_hsts_only_in_production(client):
    assert "strict-transport-security" not in client.get("/api/health").headers


def test_production_adds_hsts(monkeypatch):
    from app import main as main_module

    monkeypatch.setattr(
        main_module,
        "get_settings",
        lambda: Settings(_env_file=None, env="production", secret_key="Q" * 48, cors_origins=""),
    )
    with TestClient(app) as production_client:
        response = production_client.get("/api/health")
    assert response.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"


def test_api_docs_are_switched_off_in_production():
    from app.main import docs_urls

    assert docs_urls(Settings(_env_file=None)) == {}
    assert docs_urls(
        Settings(_env_file=None, env="production", secret_key="Q" * 48, cors_origins="")
    ) == {"docs_url": None, "redoc_url": None, "openapi_url": None}


def test_production_refuses_localhost_cors_origins():
    with pytest.raises(ValidationError, match="local origins"):
        Settings(_env_file=None, env="production", secret_key="Q" * 48)
    # An explicit same-origin deployment is accepted.
    settings = Settings(
        _env_file=None, env="production", secret_key="Q" * 48, cors_origins=""
    )
    assert settings.cors_origin_list == []


def test_space_creation_is_throttled_per_address(client, fresh_space_budget):
    limit = Settings(_env_file=None).space_max_per_window
    for index in range(limit):
        response = client.post(
            "/api/spaces",
            json={
                "couple_name": f"Space {index}",
                "partner_a_name": "A",
                "partner_b_name": "B",
            },
        )
        assert response.status_code == 201, response.text

    blocked = client.post(
        "/api/spaces",
        json={"couple_name": "One too many", "partner_a_name": "A", "partner_b_name": "B"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "too_many_attempts"
    assert int(blocked.headers["retry-after"]) > 0


def test_forwarded_for_is_ignored_without_a_trusted_proxy(client, fresh_space_budget, monkeypatch):
    """A client must not reset its own budget by inventing an address."""
    monkeypatch.setenv("HARMONY_TRUSTED_PROXY_HOPS", "0")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        limit = get_settings().space_max_per_window
        for index in range(limit):
            client.post(
                "/api/spaces",
                json={"couple_name": f"S{index}", "partner_a_name": "A", "partner_b_name": "B"},
                headers={"X-Forwarded-For": f"10.0.0.{index}"},
            )
        blocked = client.post(
            "/api/spaces",
            json={"couple_name": "S", "partner_a_name": "A", "partner_b_name": "B"},
            headers={"X-Forwarded-For": "10.9.9.9"},
        )
    finally:
        get_settings.cache_clear()
    assert blocked.status_code == 429


def test_client_address_uses_the_configured_hop(monkeypatch):
    from app import deps

    class FakeRequest:
        headers = {"x-forwarded-for": "203.0.113.7, 10.0.0.2"}
        client = type("C", (), {"host": "10.0.0.2"})()

    monkeypatch.setattr(deps, "get_settings", lambda: Settings(_env_file=None, trusted_proxy_hops=0))
    assert deps.client_address(FakeRequest()) == "10.0.0.2"

    monkeypatch.setattr(deps, "get_settings", lambda: Settings(_env_file=None, trusted_proxy_hops=1))
    assert deps.client_address(FakeRequest()) == "10.0.0.2"

    monkeypatch.setattr(deps, "get_settings", lambda: Settings(_env_file=None, trusted_proxy_hops=2))
    assert deps.client_address(FakeRequest()) == "203.0.113.7"
