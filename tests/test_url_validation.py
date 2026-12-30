from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Bookmark, Paste
from app.rendering import generate_edit_key
from app.urls import normalize_external_url
from tests.access_utils import csrf_for, get_paste_row, new_client, register_user
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("https://example.com/path?q=1#frag", "https://example.com/path?q=1#frag"),
        ("http://example.com", "http://example.com"),
        ("example.com", "https://example.com"),
        ("example.com:8080/path", "https://example.com:8080/path"),
        ("localhost:8080", "https://localhost:8080"),
        ("  https://example.com  ", "https://example.com"),
        ("https://[::1]:8080/a", "https://[::1]:8080/a"),
        ("https://127.0.0.1", "https://127.0.0.1"),
    ],
)
def test_normalize_external_url_accepts_http_and_https(raw, expected):
    assert normalize_external_url(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        "javascript:alert(1)",
        "javascript://%0aalert(1)",
        "data:text/html,<script>alert(1)</script>",
        "data://text/html,hi",
        "file:///etc/passwd",
        "vbscript:msgbox(1)",
        "mailto:a@example.com",
        "ftp://example.com/file",
        "https://user:pass@example.com",
        "https://example.com@evil.com",
        "https://example.com\\@evil.com",
        "//evil.com",
        "http:example.com",
        "https://",
        "https://exa mple.com",
        "https://example.com:99999",
        "https://example.com:/",
        "https://256.256.256.256",
        "https://2130706433",
        "https://example.com/<script>",
        "https://example.com/" + "a" * 2100,
    ],
)
def test_normalize_external_url_rejects_unsafe_or_malformed(raw):
    assert normalize_external_url(raw) is None


@pytest.mark.parametrize(
    "payload",
    [
        "javascript:alert(1)",
        "javascript://%0aalert(1)",
        "data:text/html,<script>alert(1)</script>",
        "data://text/html,hi",
        "file:///etc/passwd",
        "https://user:pass@example.com",
        "https://example.com\\@evil.com",
        "//evil.com",
    ],
)
def test_publish_link_mode_rejects_unsafe_schemes(payload):
    client = new_client()
    before = _paste_count()
    response = publish_paste(
        client,
        content=payload,
        title="Unsafe",
        mode="link",
        syntax="text",
    )
    assert response.status_code == 400
    assert "Short link must be a valid http:// or https:// URL." in response.text
    assert _paste_count() == before


def test_publish_link_mode_normalizes_and_redirects_only_safe_urls():
    client = new_client()
    response = publish_paste(
        client,
        content="example.com/path?x=1",
        title="Example",
        mode="link",
        syntax="text",
    )
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert row.content == "https://example.com/path?x=1"
    assert row.is_url is True
    assert row.view_mode == "link"

    redirect = client.get(f"/{slug}", follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"] == "https://example.com/path?x=1"

    auto_response = publish_paste(
        client,
        content="https://example.org/auto",
        title="Auto",
        mode="auto",
        syntax="text",
    )
    auto_slug = slug_from_success_redirect(auto_response)
    auto_row = get_paste_row(auto_slug)
    assert auto_row is not None
    assert auto_row.is_url is True
    assert auto_row.view_mode == "link"
    assert auto_row.content == "https://example.org/auto"
    auto_redirect = client.get(f"/{auto_slug}", follow_redirects=False)
    assert auto_redirect.status_code == 307
    assert auto_redirect.headers["location"] == "https://example.org/auto"


def test_edit_link_mode_rejects_invalid_scheme_and_keeps_existing_url():
    client = new_client()
    response = publish_paste(
        client,
        content="https://example.com/original",
        title="Original",
        mode="link",
        syntax="text",
    )
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    key = row.edit_key
    original_content = row.content

    token = csrf_for(client, f"/edit/{slug}?key={key}")
    edit = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "Original",
            "tags": "",
            "content": "javascript:alert(1)",
            "custom_slug": slug,
            "syntax": "text",
            "mode": "link",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edit.status_code == 400
    assert "Short link must be a valid http:// or https:// URL." in edit.text
    assert get_paste_row(slug).content == original_content

    token = csrf_for(client, f"/edit/{slug}?key={key}")
    edit = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "Fixed",
            "tags": "",
            "content": "https://example.org/fixed",
            "custom_slug": slug,
            "syntax": "text",
            "mode": "link",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edit.status_code == 303
    updated = get_paste_row(slug)
    assert updated is not None
    assert updated.content == "https://example.org/fixed"
    assert updated.is_url is True


def test_legacy_unsafe_link_is_not_redirected_and_owner_can_fix_it():
    client = new_client()
    edit_key = generate_edit_key()
    with SessionLocal() as session:
        session.add(
            Paste(
                slug="legacybad",
                title="Legacy bad link",
                content="javascript:alert(1)",
                syntax="text",
                view_mode="link",
                is_url=True,
                edit_key=edit_key,
                visibility="unlisted",
            )
        )
        session.commit()

    view = client.get("/legacybad", follow_redirects=False)
    assert view.status_code == 200
    assert "not opened automatically" in view.text
    assert 'href="javascript:' not in view.text
    assert "javascript:alert(1)" in view.text

    edit_page = client.get(f"/edit/legacybad?key={edit_key}")
    assert edit_page.status_code == 200
    assert "not opened automatically" in edit_page.text
    token = extract_csrf_token(edit_page.text)
    fixed = client.post(
        "/edit/legacybad",
        data={
            "key": edit_key,
            "title": "Fixed legacy",
            "tags": "",
            "content": "https://example.com/fixed",
            "custom_slug": "legacybad",
            "syntax": "text",
            "mode": "link",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert fixed.status_code == 303
    row = get_paste_row("legacybad")
    assert row is not None
    assert row.content == "https://example.com/fixed"
    redirect = client.get("/legacybad", follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"] == "https://example.com/fixed"


def test_import_skips_unsafe_link_and_bookmark_urls():
    client = new_client()
    register_user(client, "importer")
    payload = {
        "app": "rivulet-bin",
        "version": 1,
        "sections": {
            "links": [
                {
                    "slug": "badlink",
                    "title": "Bad link",
                    "content": "javascript:alert(1)",
                    "syntax": "text",
                    "view_mode": "link",
                    "is_url": True,
                },
                {
                    "slug": "goodlink",
                    "title": "Good link",
                    "content": "example.com/good",
                    "syntax": "text",
                    "view_mode": "link",
                    "is_url": True,
                },
            ],
            "bookmarks": [
                {"title": "Bad bookmark", "url": "javascript:alert(1)"},
                {"title": "Good bookmark", "url": "example.org"},
            ],
        },
    }
    token = csrf_for(client, "/account?tab=settings")
    response = client.post(
        "/account/import",
        data={"section": "all", "csrf_token": token},
        files={"archive": ("backup.json", json.dumps(payload), "application/json")},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text

    with SessionLocal() as session:
        bad_link = session.scalar(select(Paste).where(Paste.slug == "badlink"))
        good_link = session.scalar(select(Paste).where(Paste.slug == "goodlink"))
        bookmarks = session.scalars(select(Bookmark).order_by(Bookmark.id)).all()
    assert bad_link is None
    assert good_link is not None
    assert good_link.content == "https://example.com/good"
    assert good_link.is_url is True
    assert good_link.view_mode == "link"
    assert [bookmark.url for bookmark in bookmarks] == ["https://example.org"]


def test_bookmark_create_and_update_reject_unsafe_urls():
    client = new_client()
    register_user(client, "bookmarker")
    token = csrf_for(client, "/account?tab=bookmarks")
    response = client.post(
        "/account/bookmarks",
        data={
            "title": "Bad",
            "url": "javascript:alert(1)",
            "description": "",
            "tags": "",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert response.status_code == 200
    assert "Bookmark URL must be a valid http:// or https:// address." in response.text
    assert 'type="url" name="url"' not in response.text
    assert 'inputmode="url"' in response.text
    with SessionLocal() as session:
        assert session.scalars(select(Bookmark)).all() == []

    token = csrf_for(client, "/account?tab=bookmarks")
    created = client.post(
        "/account/bookmarks",
        data={
            "title": "Good",
            "url": "example.com/book",
            "description": "",
            "tags": "",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert created.status_code == 303
    with SessionLocal() as session:
        bookmark = session.scalar(select(Bookmark))
        assert bookmark is not None
        assert bookmark.url == "https://example.com/book"
        bookmark_id = bookmark.id

    token = csrf_for(client, "/account?tab=bookmarks")
    updated = client.post(
        f"/account/bookmarks/{bookmark_id}",
        data={
            "title": "Bad update",
            "url": "data:text/html,<script>alert(1)</script>",
            "description": "",
            "tags": "",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert updated.status_code == 200
    assert "Bookmark URL must be a valid http:// or https:// address." in updated.text
    with SessionLocal() as session:
        bookmark = session.scalar(select(Bookmark).where(Bookmark.id == bookmark_id))
        assert bookmark is not None
        assert bookmark.url == "https://example.com/book"


def test_legacy_unsafe_bookmark_and_link_paste_are_not_active_links_in_account():
    client = new_client()
    register_user(client, "legacyuser")
    with SessionLocal() as session:
        from app.models import User

        user = session.scalar(select(User).where(User.username == "legacyuser"))
        assert user is not None
        session.add(
            Bookmark(
                user_id=user.id,
                title="Legacy bookmark",
                url="javascript:alert(1)",
            )
        )
        session.add(
            Paste(
                slug="legacylink",
                title="Legacy link",
                content="javascript:alert(1)",
                syntax="text",
                view_mode="link",
                is_url=True,
                edit_key=generate_edit_key(),
                owner_id=user.id,
                creator_id=user.id,
                visibility="unlisted",
            )
        )
        session.commit()

    bookmarks_page = client.get("/account?tab=bookmarks")
    assert bookmarks_page.status_code == 200
    assert 'href="javascript:' not in bookmarks_page.text
    assert "Unsafe URL - edit to fix" in bookmarks_page.text

    links_page = client.get("/account?tab=links")
    assert links_page.status_code == 200
    assert 'href="javascript:' not in links_page.text
    assert "Unsafe URL - edit to fix" in links_page.text


def _paste_count() -> int:
    with SessionLocal() as session:
        return len(session.scalars(select(Paste)).all())
