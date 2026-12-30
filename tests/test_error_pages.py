from __future__ import annotations

import html

from tests.helpers import extract_csrf_token, publish_paste
from tests.session_helpers import csrf_from, edit_key_from_success, login_user, register_user


def test_empty_publish_shows_localized_form_error(client):
    token = csrf_from(client, "/")
    response = client.post(
        "/publish",
        data={
            "title": "",
            "tags": "",
            "content": "",
            "custom_slug": "",
            "syntax": "auto",
            "mode": "auto",
            "expires": "never",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("text/html")
    assert "Paste content can't be empty." in html.unescape(response.text)
    assert '"detail"' not in response.text
    assert 'id="paste-form"' in response.text


def test_empty_edit_shows_localized_form_error(client):
    published = publish_paste(client, content="original body", title="Edit me")
    slug, key = edit_key_from_success(published)
    page = client.get(f"/edit/{slug}?key={key}")
    assert page.status_code == 200
    token = extract_csrf_token(page.text)
    response = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "Edit me",
            "tags": "",
            "content": "",
            "custom_slug": slug,
            "syntax": "text",
            "mode": "code",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("text/html")
    assert "Paste content can't be empty." in html.unescape(response.text)
    assert '"detail"' not in response.text
    view = client.get(f"/{slug}?key={key}")
    assert "original body" in view.text


def test_missing_paste_renders_html_error_for_browser(client):
    response = client.get("/missing-paste-slug", headers={"Accept": "text/html"})
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert "Not found" in response.text
    assert 'class="state-card' in response.text
    assert 'href="/"' in response.text
    assert '"detail"' not in response.text


def test_missing_paste_keeps_json_for_api_clients(client):
    response = client.get("/missing-paste-slug", headers={"Accept": "application/json"})
    assert response.status_code == 404
    assert response.json() == {"detail": "Paste not found"}


def test_missing_route_renders_html_error_for_browser(client):
    response = client.get("/definitely-not-a-route", headers={"Accept": "text/html"})
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("text/html")
    assert "Not found" in response.text


def test_missing_raw_paste_stays_non_html(client):
    response = client.get("/raw/missing-paste-slug")
    assert response.status_code == 404
    assert not response.headers["content-type"].startswith("text/html")


def test_unknown_edit_key_renders_forbidden_page(client):
    published = publish_paste(client, content="protected body")
    slug, _key = edit_key_from_success(published)
    response = client.get(f"/edit/{slug}?key=wrong-key", headers={"Accept": "text/html"})
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("text/html")
    assert "Access denied" in response.text
    assert "protected body" not in response.text


def test_empty_auth_and_account_fields_reach_form_validation(client):
    token = csrf_from(client, "/register")
    register = client.post(
        "/register",
        data={"username": "", "password": "", "confirm_password": "", "csrf_token": token},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert register.status_code == 400
    assert register.headers["content-type"].startswith("text/html")
    assert '"detail"' not in register.text

    token = csrf_from(client, "/login")
    login = client.post(
        "/login",
        data={"username": "", "password": "", "csrf_token": token},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert login.status_code == 400
    assert login.headers["content-type"].startswith("text/html")

    register_user(client, "valuser")
    token = csrf_from(client, "/account?tab=bookmarks")
    bookmark = client.post(
        "/account/bookmarks",
        data={"title": "No URL", "url": "", "description": "", "tags": "", "csrf_token": token},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert bookmark.status_code == 200
    assert "Bookmark URL must be a valid http:// or https:// address." in bookmark.text

    token = csrf_from(client, "/account?tab=notes")
    note = client.post(
        "/account/notes",
        data={"title": "", "content": "   ", "tags": "", "csrf_token": token},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert note.status_code == 200
    assert "Note content cannot be empty." in note.text


def test_login_still_works_after_empty_attempt(client):
    register_user(client, "loginuser", "password123")
    assert login_user(client, "loginuser", "password123").status_code == 303
