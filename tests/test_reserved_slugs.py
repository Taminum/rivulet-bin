from __future__ import annotations

from sqlalchemy import select

from app.config import SYSTEM_RESERVED_SLUGS, get_settings
from app.database import SessionLocal
from app.main import app
from app.models import Paste, User
from app.rendering import validate_slug
from app.lifecycle import claim_slug
from tests.access_utils import csrf_for, register_user
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect

REQUIRED_RESERVED = {
    "about",
    "account",
    "api",
    "detect-syntax",
    "docs",
    "edit",
    "healthz",
    "login",
    "logout",
    "open",
    "openapi.json",
    "preview",
    "publish",
    "raw",
    "redoc",
    "register",
    "revisions",
    "search",
    "static",
    "success",
    "sw.js",
    "toggle",
}


def _iter_route_paths(routes, prefix: str = ""):
    for route in routes:
        original_router = getattr(route, "original_router", None)
        if original_router is not None:
            context = getattr(route, "include_context", None)
            nested_prefix = getattr(context, "prefix", "") or ""
            yield from _iter_route_paths(original_router.routes, prefix + nested_prefix)
            continue
        path = getattr(route, "path", "") or ""
        if path:
            yield prefix + path


def test_reserved_slugs_cover_all_top_level_routes():
    settings = get_settings()
    assert settings.reserved_slugs == SYSTEM_RESERVED_SLUGS
    assert REQUIRED_RESERVED.issubset(settings.reserved_slugs)
    top_level_segments: set[str] = set()
    missing: set[str] = set()
    for path in _iter_route_paths(app.routes):
        if path == "/":
            continue
        segment = path.lstrip("/").split("/", 1)[0]
        if not segment or segment.startswith("{") or segment.startswith("$"):
            continue
        top_level_segments.add(segment)
        if segment not in settings.reserved_slugs:
            missing.add(segment)
    assert {"detect-syntax", "preview", "publish", "revisions", "account", "raw"} <= top_level_segments
    assert not missing, f"top-level routes missing from reserved_slugs: {sorted(missing)}"


def test_claim_slug_rejects_every_reserved_slug():
    settings = get_settings()
    with SessionLocal() as session:
        for slug in sorted(settings.reserved_slugs):
            assert claim_slug(session, settings, slug) is None, slug
        generated = claim_slug(session, settings, "")
        assert generated is not None
        assert generated not in settings.reserved_slugs
        assert validate_slug(generated)
        assert claim_slug(session, settings, "fresh-custom-slug") == "fresh-custom-slug"


def test_publish_rejects_reserved_custom_slugs(client):
    for slug in ("search", "toggle"):
        response = publish_paste(client, content=f"body for {slug}", custom_slug=slug)
        assert response.status_code == 400, response.text
        assert "custom URL is unavailable" in response.text
        with SessionLocal() as session:
            assert session.scalar(select(Paste).where(Paste.slug == slug)) is None


def test_edit_rejects_renaming_to_reserved_slug(client):
    register_user(client, "slug_editor")
    response = publish_paste(client, content="rename guard body", custom_slug="rename-guard")
    slug = slug_from_success_redirect(response)
    token = csrf_for(client, f"/edit/{slug}")
    edit = client.post(
        f"/edit/{slug}",
        data={
            "key": "",
            "title": "",
            "tags": "",
            "content": "rename guard body",
            "custom_slug": "revisions",
            "syntax": "text",
            "mode": "code",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edit.status_code == 400
    assert "custom URL is unavailable" in edit.text
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        assert paste.slug == slug
        assert session.scalar(select(Paste).where(Paste.slug == "revisions")) is None


def test_legacy_reserved_slug_paste_remains_accessible_and_can_be_renamed(client):
    register_user(client, "legacy_owner")
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.username == "legacy_owner"))
        assert user is not None
        session.add(
            Paste(
                slug="search",
                title="Legacy search paste",
                tags_json="[]",
                content="legacy search body 4f1a",
                syntax="text",
                view_mode="code",
                is_url=False,
                is_encrypted=False,
                visibility="unlisted",
                edit_key="legacy-edit-key",
                owner_id=user.id,
                creator_id=user.id,
                last_editor_id=user.id,
            )
        )
        session.commit()

    search_page = client.get("/search", params={"q": "legacy"})
    assert search_page.status_code == 200
    assert "Search public pastes" in search_page.text
    assert "legacy search body 4f1a" not in search_page.text

    raw = client.get("/raw/search")
    assert raw.status_code == 200
    assert raw.text == "legacy search body 4f1a"

    account = client.get("/account?tab=saved")
    assert account.status_code == 200
    assert "belongs to a system page" in account.text
    assert "/raw/search" in account.text
    assert "/edit/search" in account.text

    edit_page = client.get("/edit/search?key=legacy-edit-key")
    assert edit_page.status_code == 200
    token = extract_csrf_token(edit_page.text)
    rename = client.post(
        "/edit/search",
        data={
            "key": "legacy-edit-key",
            "title": "Legacy renamed",
            "tags": "",
            "content": "legacy search body 4f1a",
            "custom_slug": "legacy-renamed",
            "syntax": "text",
            "mode": "code",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert rename.status_code == 303, rename.text
    with SessionLocal() as session:
        assert session.scalar(select(Paste).where(Paste.slug == "search")) is None
        renamed = session.scalar(select(Paste).where(Paste.slug == "legacy-renamed"))
        assert renamed is not None
        assert renamed.content == "legacy search body 4f1a"

    view = client.get("/legacy-renamed")
    assert view.status_code == 200
    assert "legacy search body 4f1a" in view.text
    assert client.get("/raw/search").status_code == 404
    assert "Search public pastes" in client.get("/search").text
