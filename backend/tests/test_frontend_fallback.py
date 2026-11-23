"""Frontend history fallback (audit finding M-6).

Direct navigation and refresh on a client route must return the app shell,
while API paths keep their JSON responses, including 404 and server errors.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.frontend import mount_frontend

INDEX_HTML = "<!doctype html><html><body><div id=\"root\"></div></body></html>"
APP_JS = "console.log('harmony')\n"


@pytest.fixture()
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc123.js").write_text(APP_JS)
    (tmp_path / "assets" / "index-abc123.css").write_text("body{}\n")
    (tmp_path / "index.html").write_text(INDEX_HTML)
    (tmp_path / "favicon.svg").write_text("<svg/>")
    return tmp_path


@pytest.fixture()
def spa_client(dist: Path):
    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/boom")
    def boom():
        raise RuntimeError("database is on fire")

    mount_frontend(app, dist)
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


@pytest.mark.parametrize(
    "path",
    ["/", "/memories", "/reports/4", "/rooms/2/session/7", "/settings", "/memories?filter=shared"],
)
def test_client_routes_return_the_app_shell(spa_client, path):
    response = spa_client.get(path)
    assert response.status_code == 200, path
    assert response.headers["content-type"].startswith("text/html")
    assert response.text == INDEX_HTML


def test_root_files_are_served_as_files(spa_client):
    icon = spa_client.get("/favicon.svg")
    assert icon.status_code == 200
    assert icon.text == "<svg/>"


def test_built_assets_keep_their_content_type(spa_client):
    script = spa_client.get("/assets/index-abc123.js")
    assert script.status_code == 200
    assert script.text == APP_JS
    assert "javascript" in script.headers["content-type"]

    stylesheet = spa_client.get("/assets/index-abc123.css")
    assert stylesheet.status_code == 200
    assert "text/css" in stylesheet.headers["content-type"]


def test_missing_asset_is_not_replaced_by_html(spa_client):
    response = spa_client.get("/assets/index-gone.js")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")


def test_real_api_route_still_wins(spa_client):
    response = spa_client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/does-not-exist", "/api/memories/999"])
def test_unknown_api_paths_stay_json_404(spa_client, path):
    response = spa_client.get(path)
    assert response.status_code == 404, path
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Not Found"}


def test_api_errors_are_not_hidden_by_the_fallback(spa_client):
    response = spa_client.get("/api/boom")
    assert response.status_code == 500
    assert not response.headers["content-type"].startswith("text/html")
    assert INDEX_HTML not in response.text


def test_non_get_requests_do_not_receive_the_app_shell(spa_client):
    response = spa_client.post("/memories")
    assert response.status_code in {404, 405}
    assert response.headers["content-type"].startswith("application/json")


def test_dotdot_paths_cannot_escape_the_build_directory(spa_client, dist: Path):
    secret = dist.parent / "outside.txt"
    secret.write_text("do not serve me")
    for path in ("/../outside.txt", "/%2e%2e/outside.txt", "/assets/../../outside.txt"):
        response = spa_client.get(path)
        assert "do not serve me" not in response.text, path


def test_regression_unknown_api_path_on_the_real_app(client):
    """The shipped app keeps JSON 404s whether or not a build is present."""
    response = client.get("/api/there-is-no-such-endpoint")
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/json")
    assert response.json() == {"detail": "Not Found"}
