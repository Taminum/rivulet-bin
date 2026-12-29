from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app, create_app
from tests.helpers import extract_csrf_token, slug_from_success_redirect
from tests.session_helpers import csrf_from, register_user


def _production_settings(monkeypatch, **extra_env):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_SALT", "production-test-salt-0123456789abcdef0123456789")
    for key, value in extra_env.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    get_settings.cache_clear()
    return get_settings()


def test_docs_disabled_in_production_by_default(monkeypatch):
    settings = _production_settings(monkeypatch, ENABLE_API_DOCS=None, PUBLIC_BASE_URL=None)
    assert settings.enable_api_docs is False
    production_app = create_app(settings)
    with TestClient(production_app) as production_client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert production_client.get(path).status_code == 404


def test_docs_enabled_in_production_with_env_flag(monkeypatch):
    settings = _production_settings(monkeypatch, ENABLE_API_DOCS="1", PUBLIC_BASE_URL=None)
    assert settings.enable_api_docs is True
    production_app = create_app(settings)
    with TestClient(production_app) as production_client:
        assert production_client.get("/docs").status_code == 200
        assert production_client.get("/redoc").status_code == 200
        assert production_client.get("/openapi.json").status_code == 200


def test_docs_enabled_in_development_by_default(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SECRET_SALT", "dev-test-salt-0123456789abcdef0123456789")
    monkeypatch.delenv("ENABLE_API_DOCS", raising=False)
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.enable_api_docs is True


@pytest.mark.parametrize(
    "value",
    [
        "not-a-url",
        "ftp://example.com",
        "https://user:pass@example.com",
        "https://example.com/path",
        "https://example.com/?q=1",
        "https://exa mple.com",
    ],
)
def test_invalid_public_base_url_rejected(monkeypatch, value):
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("SECRET_SALT", "dev-test-salt-0123456789abcdef0123456789")
    monkeypatch.setenv("PUBLIC_BASE_URL", value)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        get_settings()


def test_public_base_url_used_for_links_and_secure_cookies(monkeypatch):
    settings = _production_settings(
        monkeypatch,
        ENABLE_API_DOCS=None,
        PUBLIC_BASE_URL="https://paste.example.com/",
    )
    assert settings.public_base_url == "https://paste.example.com"
    public_app = create_app(settings)
    with TestClient(public_app, base_url="https://testserver") as public_client:
        home = public_client.get("/")
        assert home.status_code == 200
        assert 'href="/static/styles.css' in home.text
        assert "testserver" not in home.text

        token = extract_csrf_token(home.text)
        published = public_client.post(
            "/publish",
            data={
                "title": "",
                "tags": "",
                "content": "public base url paste",
                "custom_slug": "",
                "syntax": "text",
                "mode": "code",
                "expires": "never",
                "visibility": "public",
                "csrf_token": token,
            },
            follow_redirects=False,
        )
        slug = slug_from_success_redirect(published)
        assert published.headers["location"].startswith("/success/")
        success = public_client.get(published.headers["location"])
        assert success.status_code == 200
        assert f"https://paste.example.com/{slug}" in success.text
        assert f"https://paste.example.com/edit/{slug}" in success.text
        assert "https://testserver" not in success.text

        search = public_client.get("/search", params={"q": "public base url paste"})
        assert search.status_code == 200
        assert f"https://paste.example.com/{slug}" in search.text
        assert "https://testserver" not in search.text


def test_malformed_host_header_is_rejected(client):
    response = client.get("/", headers={"host": "evil.example/path"})
    assert response.status_code == 400


def test_edit_keys_redacted_from_access_logs_and_referrer_policy(client):
    import logging

    from app.main import _RedactEditKeysFilter

    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:50000", "GET", "/edit/abc?key=supersecret&x=1", "1.1", 200),
        None,
    )
    assert _RedactEditKeysFilter().filter(record) is True
    assert "supersecret" not in str(record.args)
    assert "key=[redacted]" in record.args[2]

    response = client.get("/")
    assert response.headers["referrer-policy"] == "no-referrer"


def test_csrf_failure_html_for_forms_and_json_for_api(client):
    home = client.get("/")
    token = extract_csrf_token(home.text)
    data = {
        "title": "",
        "tags": "",
        "content": "csrf failure",
        "custom_slug": "",
        "syntax": "text",
        "mode": "code",
        "expires": "never",
        "csrf_token": token + "broken",
    }
    form_response = client.post(
        "/publish",
        data=data,
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert form_response.status_code == 403
    assert form_response.headers["content-type"].startswith("text/html")
    assert "Security check failed" in form_response.text
    assert '"detail"' not in form_response.text

    json_response = client.post(
        "/publish",
        data=data,
        headers={"Accept": "application/json"},
        follow_redirects=False,
    )
    assert json_response.status_code == 403
    assert json_response.json() == {"detail": "CSRF validation failed"}


def test_secure_cookies_set_on_https_scheme():
    with TestClient(app, base_url="https://testserver") as https_client:
        home = https_client.get("/")
        csrf_lines = [line for line in home.headers.get_list("set-cookie") if line.startswith("csrf_token=")]
        assert csrf_lines and "secure" in csrf_lines[0].lower()
        assert "samesite=strict" in csrf_lines[0].lower()

        register = register_user(https_client, "secureuser")
        assert register.status_code == 303
        set_cookies = register.headers.get_list("set-cookie")
        session_line = next(line for line in set_cookies if line.startswith("rivulet_session="))
        assert "secure" in session_line.lower()
        assert "httponly" in session_line.lower()
        assert "samesite=lax" in session_line.lower()
        for name in ("rivulet_lang=", "rivulet_theme="):
            line = next(line for line in set_cookies if line.startswith(name))
            assert "secure" in line.lower()

        token = csrf_from(https_client)
        published = https_client.post(
            "/publish",
            data={
                "title": "",
                "tags": "",
                "content": "secure history",
                "custom_slug": "",
                "syntax": "text",
                "mode": "code",
                "expires": "never",
                "csrf_token": token,
            },
            follow_redirects=False,
        )
        assert published.status_code == 303
        history_line = next(
            line for line in published.headers.get_list("set-cookie") if line.startswith("rivulet_history=")
        )
        assert "secure" in history_line.lower()
        assert "httponly" in history_line.lower()
        assert "samesite=lax" in history_line.lower()

    with TestClient(app, base_url="http://testserver") as http_client:
        home = http_client.get("/")
        csrf_lines = [line for line in home.headers.get_list("set-cookie") if line.startswith("csrf_token=")]
        assert csrf_lines and "secure" not in csrf_lines[0].lower()
        register = register_user(http_client, "plainuser")
        session_line = next(
            line for line in register.headers.get_list("set-cookie") if line.startswith("rivulet_session=")
        )
        assert "secure" not in session_line.lower()
