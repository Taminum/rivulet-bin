from __future__ import annotations

import time

from fastapi.testclient import TestClient

import app.services as services
from app.auth import DUMMY_PASSWORD_HASH
from app.main import app
from tests.session_helpers import login_user, register_user


def test_prune_stale_rate_limit_keys():
    now = time.time()
    services._rate_limit_store.clear()
    services._rate_limit_windows.clear()
    services._rate_limit_store["stale:key"] = [now - 120]
    services._rate_limit_windows["stale:key"] = 60.0
    services._rate_limit_store["fresh:key"] = [now - 5]
    services._rate_limit_windows["fresh:key"] = 60.0
    services._rate_limit_windows["orphan:key"] = 60.0

    removed = services._prune_stale_rate_limits(now)
    assert removed == 1
    assert "stale:key" not in services._rate_limit_store
    assert "stale:key" not in services._rate_limit_windows
    assert "fresh:key" in services._rate_limit_store
    assert "orphan:key" not in services._rate_limit_windows


def test_rate_limit_auto_prunes_after_interval():
    now = time.time()
    services._rate_limit_store.clear()
    services._rate_limit_windows.clear()
    services._rate_limit_store["old:key"] = [now - 120]
    services._rate_limit_windows["old:key"] = 60.0
    services._rate_limit_checks = services._RATE_LIMIT_PRUNE_INTERVAL - 1

    assert services._check_rate_limit("fresh:key", limit=5, window=60.0) is True
    assert "old:key" not in services._rate_limit_store
    assert "fresh:key" in services._rate_limit_store


def test_login_rate_limited_by_username_across_ips():
    with TestClient(app) as setup_client:
        assert register_user(setup_client, "bruteuser").status_code == 303

    statuses = []
    for index in range(5):
        with TestClient(app, client=(f"10.0.0.{index + 1}", 50000)) as attempt_client:
            response = login_user(attempt_client, "bruteuser", password="wrong-password")
            statuses.append(response.status_code)
    assert statuses == [400, 400, 400, 400, 400]
    assert "login-user:bruteuser" in services._rate_limit_store

    with TestClient(app, client=("10.0.0.99", 50000)) as blocked_client:
        blocked = login_user(blocked_client, "bruteuser", password="password123")
        assert blocked.status_code == 429
        assert "Too many attempts" in blocked.text


def test_search_rate_limit_returns_html_429(client):
    now = time.time()
    services._rate_limit_store["search:testclient"] = [now] * 30
    services._rate_limit_windows["search:testclient"] = 60.0
    response = client.get("/search", params={"q": "anything"})
    assert response.status_code == 429
    assert response.headers["content-type"].startswith("text/html")
    assert "Too many requests" in response.text


def test_unknown_user_login_still_verifies_dummy_hash(client, monkeypatch):
    calls = []
    import app.routers.auth_routes as auth_routes

    real_verify = auth_routes.verify_password

    def spy(password: str, password_hash: str) -> bool:
        calls.append((password, password_hash))
        return real_verify(password, password_hash)

    monkeypatch.setattr(auth_routes, "verify_password", spy)
    response = login_user(client, "no_such_user", password="whatever123")
    assert response.status_code == 400
    assert len(calls) == 1
    assert calls[0][1] == DUMMY_PASSWORD_HASH
