from __future__ import annotations

import inspect
import json
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import (
    Bookmark,
    Note,
    Paste,
    PasteCollaborator,
    PasteLink,
    PasteRevision,
    Sticker,
    User,
)
from app.routers import account_routes
from app.services import _rate_limit_store
from tests.access_utils import (
    csrf_for,
    get_paste_row,
    new_client,
    register_user,
    set_expire_at,
)
from tests.helpers import publish_paste, slug_from_success_redirect


@pytest.fixture
def clients():
    created = []

    def _new(username: str | None = None):
        client = new_client()
        created.append(client)
        if username:
            register_user(client, username)
        return client

    yield _new
    for client in created:
        client.close()


def _publish(client, *, content: str, title: str = "", visibility: str = "unlisted", **overrides):
    response = publish_paste(client, content=content, title=title, visibility=visibility, **overrides)
    return slug_from_success_redirect(response)


def _edit_paste(
    client,
    slug: str,
    *,
    key: str = "",
    content: str,
    title: str = "",
    tags: str = "",
    custom_slug: str | None = None,
    syntax: str = "text",
    mode: str = "code",
    visibility: str = "unlisted",
    stickers: str = "",
):
    token = csrf_for(client, "/account?tab=settings")
    return client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": title,
            "tags": tags,
            "content": content,
            "custom_slug": slug if custom_slug is None else custom_slug,
            "syntax": syntax,
            "mode": mode,
            "visibility": visibility,
            "stickers": stickers,
            "csrf_token": token,
        },
        follow_redirects=False,
    )


def _post_import(client, archive: object = None, *, section: str = "all", raw: bytes | None = None):
    _rate_limit_store.clear()
    token = csrf_for(client, "/account?tab=settings")
    body = raw if raw is not None else json.dumps(archive).encode("utf-8")
    return client.post(
        "/account/import",
        data={"section": section, "csrf_token": token},
        files={"archive": ("archive.json", body, "application/json")},
        follow_redirects=False,
    )


def _location_params(response) -> dict[str, str]:
    assert response.status_code == 303, response.text
    query = parse_qs(urlparse(response.headers["location"]).query)
    return {key: values[0] for key, values in query.items()}


def _rows(model):
    with SessionLocal() as session:
        return session.scalars(select(model)).all()


def _user_by_name(username: str) -> User:
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.username == username))
        assert user is not None
        return user


def _revisions_for(slug: str) -> list[PasteRevision]:
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        return list(
            session.scalars(
                select(PasteRevision)
                .where(PasteRevision.paste_id == paste.id)
                .order_by(PasteRevision.revision_number)
            ).all()
        )


def _stickers_for(slug: str) -> list[Sticker]:
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        return list(session.scalars(select(Sticker).where(Sticker.paste_id == paste.id)).all())


def _links_from(slug: str) -> list[PasteLink]:
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        return list(session.scalars(select(PasteLink).where(PasteLink.source_paste_id == paste.id)).all())


def test_export_v2_roundtrip_preserves_all_supported_data(clients):
    alice = clients("alice")
    normal_slug = _publish(
        alice,
        content="roundtrip normal body v1",
        title="Normal Doc",
        tags="alpha beta",
        visibility="private",
        syntax="text",
        mode="code",
        expires="views10",
        stickers=json.dumps(["sticker one", "sticker two"]),
    )
    markdown_slug = _publish(
        alice,
        content=f"Link to [[{normal_slug}|Normal]]",
        title="Markdown Doc",
        syntax="markdown",
        mode="markdown",
        visibility="public",
    )
    ciphertext = "Q0lQSEVSVEVYVF9NQVJLRVJfMTIzNDU2Nzg5MA=="
    encrypted_slug = _publish(
        alice,
        content=ciphertext,
        title="Encrypted Doc",
        visibility="public",
        encrypted="true",
        stickers=json.dumps(["encrypted stickers are ignored"]),
    )
    link_slug = _publish(
        alice,
        content="https://example.com/path?x=1",
        title="Short Link",
        mode="link",
        syntax="text",
    )

    normal_key = get_paste_row(normal_slug).edit_key
    edit_response = _edit_paste(
        alice,
        normal_slug,
        key=normal_key,
        content="roundtrip normal body v2",
        title="Normal Doc",
        tags="alpha beta",
        visibility="private",
        syntax="text",
        mode="code",
        stickers=json.dumps(["sticker one", "sticker two"]),
    )
    assert edit_response.status_code == 303, edit_response.text

    token = csrf_for(alice, "/account?tab=settings")
    bookmark_response = alice.post(
        "/account/bookmarks",
        data={
            "title": "Bookmark Title",
            "url": "https://example.org/docs",
            "description": "Bookmark description",
            "tags": "docs",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert bookmark_response.status_code == 303, bookmark_response.text
    note_response = alice.post(
        "/account/notes",
        data={
            "title": "Note Title",
            "content": "Note body text",
            "tags": "notes",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert note_response.status_code == 303, note_response.text
    preferences_response = alice.post(
        "/account/settings/preferences",
        data={
            "preferred_language": "ru",
            "theme_preference": "light",
            "pygments_theme": "monokai",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert preferences_response.status_code == 303, preferences_response.text

    export = alice.get("/account/export", params={"section": "all"})
    assert export.status_code == 200
    payload = export.json()
    assert payload["app"] == "rivulet-bin"
    assert payload["version"] == 2
    assert payload["user"]["preferred_language"] == "ru"
    assert payload["user"]["theme_preference"] == "light"
    assert payload["user"]["pygments_theme"] == "monokai"
    assert "edit_key" in payload["manifest"]["excluded"]
    assert "encryption_key" in payload["manifest"]["excluded"]

    saved = {item["slug"]: item for item in payload["sections"]["saved"]}
    links = {item["slug"]: item for item in payload["sections"]["links"]}
    assert set(saved) == {normal_slug, markdown_slug, encrypted_slug}
    assert set(links) == {link_slug}

    normal_item = saved[normal_slug]
    assert normal_item["content"] == "roundtrip normal body v2"
    assert normal_item["visibility"] == "private"
    assert normal_item["is_encrypted"] is False
    assert normal_item["stickers"] == ["sticker one", "sticker two"]
    assert normal_item["expire_after_views"] == 10
    assert normal_item["expire_at"] is None
    assert normal_item["links"] == []
    assert [rev["content"] for rev in normal_item["revisions"]] == [
        "roundtrip normal body v1",
        "roundtrip normal body v2",
    ]
    assert normal_item["revisions"][0]["event"] == "created"
    assert normal_item["revisions"][1]["event"] == "saved"

    markdown_item = saved[markdown_slug]
    assert markdown_item["view_mode"] == "markdown"
    assert markdown_item["links"] == [normal_slug]

    encrypted_item = saved[encrypted_slug]
    assert encrypted_item["is_encrypted"] is True
    assert encrypted_item["content"] == ciphertext
    assert encrypted_item["stickers"] == []
    assert encrypted_item["links"] == []

    link_item = links[link_slug]
    assert link_item["is_url"] is True
    assert link_item["view_mode"] == "link"
    assert link_item["content"] == "https://example.com/path?x=1"

    assert normal_key not in export.text
    for item in list(saved.values()) + list(links.values()):
        assert "edit_key" not in item
        assert "view_count" not in item
        assert "owner_id" not in item

    bob = clients("bob")
    delete_token = csrf_for(alice, "/account?tab=settings")
    delete_response = alice.post(
        "/account/settings/delete",
        data={
            "current_password": "password123",
            "confirm_delete": "yes",
            "csrf_token": delete_token,
        },
        follow_redirects=False,
    )
    assert delete_response.status_code == 303, delete_response.text

    import_response = _post_import(bob, payload, section="all")
    params = _location_params(import_response)
    assert params["imported"] == "6"
    assert params["skipped"] == "0"
    assert params["duplicates"] == "0"
    assert params["conflicts"] == "0"

    bob_user = _user_by_name("bob")
    imported_normal = get_paste_row(normal_slug)
    assert imported_normal.owner_id == bob_user.id
    assert imported_normal.edit_key != normal_key
    assert imported_normal.content == "roundtrip normal body v2"
    assert imported_normal.title == "Normal Doc"
    assert imported_normal.visibility == "private"
    assert bool(imported_normal.is_encrypted) is False
    assert imported_normal.expire_after_views == 10
    assert imported_normal.expire_at is None
    assert imported_normal.view_count == 0
    assert json.loads(imported_normal.tags_json) == ["alpha", "beta"]
    assert [sticker.text for sticker in _stickers_for(normal_slug)] == ["sticker one", "sticker two"]
    imported_revisions = _revisions_for(normal_slug)
    assert [rev.revision_number for rev in imported_revisions] == [1, 2]
    assert [rev.content for rev in imported_revisions] == [
        "roundtrip normal body v1",
        "roundtrip normal body v2",
    ]
    assert [rev.event for rev in imported_revisions] == ["created", "saved"]

    imported_markdown = get_paste_row(markdown_slug)
    assert imported_markdown.owner_id == bob_user.id
    assert imported_markdown.view_mode == "markdown"
    assert imported_markdown.syntax == "markdown"
    assert [link.target_slug for link in _links_from(markdown_slug)] == [normal_slug]

    imported_encrypted = get_paste_row(encrypted_slug)
    assert imported_encrypted.owner_id == bob_user.id
    assert bool(imported_encrypted.is_encrypted) is True
    assert imported_encrypted.content == ciphertext
    assert _stickers_for(encrypted_slug) == []
    assert _links_from(encrypted_slug) == []
    assert bob.get(f"/raw/{encrypted_slug}").text == ciphertext
    search = bob.get("/search", params={"q": ciphertext})
    assert search.status_code == 200
    assert encrypted_slug not in search.text

    imported_link = get_paste_row(link_slug)
    assert bool(imported_link.is_url) is True
    assert imported_link.view_mode == "link"
    assert imported_link.content == "https://example.com/path?x=1"

    bob_bookmarks = _rows(Bookmark)
    assert len(bob_bookmarks) == 1
    assert bob_bookmarks[0].user_id == bob_user.id
    assert bob_bookmarks[0].url == "https://example.org/docs"
    assert bob_bookmarks[0].title == "Bookmark Title"
    assert bob_bookmarks[0].description == "Bookmark description"
    bob_notes = _rows(Note)
    assert len(bob_notes) == 1
    assert bob_notes[0].user_id == bob_user.id
    assert bob_notes[0].title == "Note Title"
    assert bob_notes[0].content == "Note body text"

    with SessionLocal() as session:
        refreshed_bob = session.get(User, bob_user.id)
        assert refreshed_bob.preferred_language == "ru"
        assert refreshed_bob.theme_preference == "light"
        assert refreshed_bob.pygments_theme == "monokai"

    assert get_paste_row(normal_slug).owner_id == bob_user.id

    redirect_page = bob.get(import_response.headers["location"])
    assert redirect_page.status_code == 200
    assert "6" in redirect_page.text


def test_import_accepts_v1_and_unversioned_archives(clients):
    bob = clients("bob")
    archive_v1 = {
        "app": "rivulet-bin",
        "version": 1,
        "sections": {
            "saved": [
                {
                    "slug": "v1-slug",
                    "title": "V1 Doc",
                    "content": "v1 body",
                    "syntax": "text",
                    "view_mode": "code",
                    "is_url": False,
                    "is_encrypted": False,
                    "visibility": "public",
                    "tags": ["one", "two"],
                    "created_at": "2025-01-02T03:04:05+00:00",
                    "revisions": [
                        {
                            "revision_number": 1,
                            "event": "created",
                            "title": "V1 Doc",
                            "content": "v1 body",
                            "syntax": "text",
                            "view_mode": "code",
                            "created_at": "2025-01-02T03:04:05+00:00",
                        }
                    ],
                }
            ],
            "bookmarks": [{"title": "Old Bookmark", "url": "https://example.com/old"}],
            "notes": [{"title": "Old Note", "content": "old note body"}],
        },
    }
    response = _post_import(bob, archive_v1)
    params = _location_params(response)
    assert params["imported"] == "3"
    row = get_paste_row("v1-slug")
    assert row.content == "v1 body"
    assert row.visibility == "public"
    assert row.expire_at is None
    assert row.expire_after_views is None
    assert _stickers_for("v1-slug") == []
    revisions = _revisions_for("v1-slug")
    assert [rev.content for rev in revisions] == ["v1 body"]
    assert len(_rows(Bookmark)) == 1
    assert len(_rows(Note)) == 1

    charlie = clients("charlie")
    unversioned = {
        "sections": {
            "saved": [{"slug": "unversioned-slug", "content": "unversioned body"}],
        }
    }
    response = _post_import(charlie, unversioned)
    params = _location_params(response)
    assert params["imported"] == "1"
    assert get_paste_row("unversioned-slug").content == "unversioned body"


def test_import_rejects_corrupt_oversized_and_too_large_archives(client, clients, monkeypatch):
    alice = clients("alice")

    bad_json = _post_import(alice, raw=b"not json")
    assert bad_json.status_code == 400
    assert "valid UTF-8 JSON" in bad_json.text

    bad_utf8 = _post_import(alice, raw=b"\xff\xfe\x00")
    assert bad_utf8.status_code == 400
    assert "valid UTF-8 JSON" in bad_utf8.text

    for archive in (
        [],
        {"sections": []},
        {"app": "other-app", "sections": {}},
        {"version": 1, "sections": {"saved": "oops"}},
        {"version": 1, "sections": {}, "user": []},
        {"version": 1, "section": "unknown", "sections": {}},
    ):
        response = _post_import(alice, archive)
        assert response.status_code == 400, archive
        assert "unsupported format" in response.text

    for version in (99, "abc", True, 2.5):
        response = _post_import(alice, {"version": version, "sections": {}})
        assert response.status_code == 400, version
        assert "version is not supported" in response.text

    monkeypatch.setattr(account_routes, "PROFILE_IMPORT_LIMIT", 120)
    oversized = _post_import(
        alice,
        {"version": 2, "sections": {"saved": [{"slug": "big", "content": "x" * 400}]}},
    )
    assert oversized.status_code == 400
    assert "too large" in oversized.text

    monkeypatch.setattr(account_routes, "PROFILE_IMPORT_LIMIT", 25_000_000)
    monkeypatch.setattr("app.services.PROFILE_IMPORT_MAX_ITEMS_PER_SECTION", 2)
    too_many = _post_import(
        alice,
        {
            "version": 2,
            "sections": {
                "saved": [
                    {"slug": "many-one", "content": "one"},
                    {"slug": "many-two", "content": "two"},
                    {"slug": "many-three", "content": "three"},
                ]
            },
        },
    )
    assert too_many.status_code == 400
    assert "too many items" in too_many.text

    assert _rows(Paste) == []
    assert _rows(Bookmark) == []
    assert _rows(Note) == []


def test_import_rolls_back_on_unexpected_failure(client, clients, monkeypatch):
    alice = clients("alice")

    def _boom(*args, **kwargs):
        raise RuntimeError("simulated failure")

    monkeypatch.setattr("app.services._import_note_items", _boom)
    archive = {
        "version": 2,
        "user": {"preferred_language": "ru", "theme_preference": "light"},
        "sections": {
            "saved": [{"slug": "rolled-back", "content": "should not persist"}],
            "notes": [{"title": "N", "content": "note body"}],
        },
    }
    response = _post_import(alice, archive)
    assert response.status_code == 400
    assert "Import failed. Nothing was changed." in response.text
    assert _rows(Paste) == []
    assert _rows(Note) == []
    user = _user_by_name("alice")
    assert user.preferred_language == "en"
    assert user.theme_preference == "dark"


def test_import_is_synchronous_threadpool_handler():
    assert not inspect.iscoroutinefunction(account_routes.import_account_archive)


def test_import_validates_fields_limits_and_reports_skips(clients):
    alice = clients("alice")
    archive = {
        "app": "rivulet-bin",
        "version": 2,
        "sections": {
            "saved": [
                {
                    "slug": "good-one",
                    "content": "good body",
                    "revisions": [
                        {"revision_number": "abc", "content": "bad revision"},
                        {"revision_number": 1, "event": "created", "content": "good body"},
                        {"revision_number": 2, "event": "saved", "content": "y" * 200_001},
                    ],
                },
                {"slug": "oversized", "content": "x" * 200_001},
                {"slug": "dict-content", "content": {"a": 1}},
                {"slug": "bad-tags", "content": "body", "tags": 123},
                {"slug": "bad-encrypted", "content": "body", "is_encrypted": "yes"},
                {"slug": "bad-expire", "content": "body", "expire_at": "not-a-date"},
                {"slug": "past-expire", "content": "body", "expire_at": "2000-01-01T00:00:00+00:00"},
                {"slug": "zero-views", "content": "body", "expire_after_views": 0},
                {"slug": "bad-link", "content": "javascript://%0aalert(1)", "view_mode": "link", "is_url": True},
                {"slug": "bad-stickers", "content": "body", "stickers": "oops"},
                {"slug": 123, "content": "body"},
                {"slug": "bad-visibility", "content": "body", "visibility": 123},
                {"slug": "bad-syntax", "content": "body", "syntax": 123},
                {"slug": "bad-links", "content": "body", "links": "oops"},
                {"slug": "search", "content": "reserved slug body"},
                {"slug": "dup-slug", "content": "dup body"},
                {"slug": "dup-slug", "content": "dup body again"},
            ],
            "bookmarks": [
                {"title": "Bad", "url": "javascript://%0aalert(1)"},
                {"title": "Good Bookmark", "url": "https://example.com/a"},
                {"title": "Duplicate Bookmark", "url": "https://example.com/a"},
            ],
            "notes": [
                {"title": "Good Note", "content": "note body"},
                {"title": "Good Note", "content": "note body"},
                {"title": "Empty", "content": "   "},
                {"title": 5, "content": "wrong title type"},
            ],
        },
    }
    response = _post_import(alice, archive)
    params = _location_params(response)
    assert params["imported"] == "5"
    assert params["skipped"] == "18"
    assert params["duplicates"] == "3"
    assert params["conflicts"] == "1"

    pastes = {paste.slug: paste for paste in _rows(Paste)}
    assert len(pastes) == 3
    assert "good-one" in pastes
    assert "dup-slug" in pastes
    assert "search" not in pastes
    assert any(paste.content == "reserved slug body" for paste in pastes.values())
    revisions = _revisions_for("good-one")
    assert [rev.revision_number for rev in revisions] == [1]
    assert [rev.content for rev in revisions] == ["good body"]

    bookmarks = _rows(Bookmark)
    assert len(bookmarks) == 1
    assert bookmarks[0].url == "https://example.com/a"
    notes = _rows(Note)
    assert len(notes) == 1
    assert notes[0].title == "Good Note"

    report_page = alice.get(response.headers["location"])
    assert report_page.status_code == 200
    assert "Import completed. Restored 5 items." in report_page.text
    assert "Skipped 18 invalid or expired entries, 3 duplicates, 1 slug conflicts." in report_page.text


def test_import_duplicate_conflict_and_shared_policy(clients):
    alice = clients("alice")
    bob = clients("bob")
    archive = {
        "version": 2,
        "sections": {
            "saved": [{"slug": "shared-slug", "content": "alice body"}],
            "bookmarks": [{"title": "Dup Bookmark", "url": "https://example.com/dup"}],
            "notes": [{"title": "N", "content": "same"}],
        },
    }
    first = _post_import(alice, archive)
    assert _location_params(first)["imported"] == "3"

    repeat = _post_import(alice, archive)
    repeat_params = _location_params(repeat)
    assert repeat_params["imported"] == "0"
    assert repeat_params["duplicates"] == "3"
    assert len(_rows(Paste)) == 1
    assert len(_rows(Bookmark)) == 1
    assert len(_rows(Note)) == 1
    repeat_page = alice.get(repeat.headers["location"])
    assert repeat_page.status_code == 200
    assert "Restored 0 items" in repeat_page.text
    assert "3 duplicates" in repeat_page.text

    bob_import = _post_import(bob, archive)
    bob_params = _location_params(bob_import)
    assert bob_params["imported"] == "3"
    assert bob_params["conflicts"] == "1"
    assert bob_params["duplicates"] == "0"
    alice_row = get_paste_row("shared-slug")
    alice_user = _user_by_name("alice")
    bob_user = _user_by_name("bob")
    assert alice_row.owner_id == alice_user.id
    with SessionLocal() as session:
        bob_paste = session.scalar(
            select(Paste).where(Paste.owner_id == bob_user.id, Paste.content == "alice body")
        )
        assert bob_paste is not None
        assert bob_paste.slug != "shared-slug"

    shared_archive = {
        "version": 2,
        "sections": {
            "shared": [{"slug": "shared-copy", "content": "shared body"}],
        },
    }
    shared_first = _post_import(bob, shared_archive)
    assert _location_params(shared_first)["imported"] == "1"
    shared_row = get_paste_row("shared-copy")
    assert shared_row.owner_id is None
    with SessionLocal() as session:
        membership = session.scalar(
            select(PasteCollaborator).where(
                PasteCollaborator.paste_id == shared_row.id,
                PasteCollaborator.user_id == bob_user.id,
            )
        )
        assert membership is not None
    shared_repeat = _post_import(bob, shared_archive)
    shared_params = _location_params(shared_repeat)
    assert shared_params["imported"] == "0"
    assert shared_params["duplicates"] == "1"

    reclaim_slug = _publish(alice, content="expired original", title="Expired Original")
    set_expire_at(reclaim_slug, past=True)
    reclaim_archive = {
        "version": 2,
        "sections": {
            "saved": [{"slug": reclaim_slug, "content": "reclaimed body"}],
        },
    }
    reclaim = _post_import(bob, reclaim_archive)
    reclaim_params = _location_params(reclaim)
    assert reclaim_params["imported"] == "1"
    assert reclaim_params["conflicts"] == "0"
    reclaimed = get_paste_row(reclaim_slug)
    assert reclaimed.owner_id == bob_user.id
    assert reclaimed.content == "reclaimed body"


def test_import_preserves_future_expiry_and_normalizes_offsets(clients):
    from datetime import datetime, timezone

    alice = clients("alice")
    archive = {
        "version": 2,
        "sections": {
            "saved": [
                {
                    "slug": "future-expiry",
                    "content": "future expiry body",
                    "expire_at": "2099-01-01T16:00:00+03:00",
                    "expire_after_views": 5,
                    "created_at": "2098-12-31T22:00:00-05:00",
                    "revisions": [
                        {"revision_number": 1, "event": "created", "content": "future expiry body"},
                        {"revision_number": 2, "event": "toggled", "content": "future expiry body toggled"},
                    ],
                }
            ]
        },
    }
    response = _post_import(alice, archive)
    params = _location_params(response)
    assert params["imported"] == "1"
    row = get_paste_row("future-expiry")
    assert row.expire_after_views == 5
    assert row.view_count == 0
    stored_expire = row.expire_at
    if stored_expire.tzinfo is None:
        stored_expire = stored_expire.replace(tzinfo=timezone.utc)
    assert stored_expire == datetime(2099, 1, 1, 13, 0, tzinfo=timezone.utc)
    stored_created = row.created_at
    if stored_created.tzinfo is None:
        stored_created = stored_created.replace(tzinfo=timezone.utc)
    assert stored_created == datetime(2099, 1, 1, 3, 0, tzinfo=timezone.utc)
    assert [rev.event for rev in _revisions_for("future-expiry")] == ["created", "toggled"]


def test_import_skips_overflowing_timestamps_without_aborting(clients):
    alice = clients("alice")
    archive = {
        "version": 2,
        "sections": {
            "saved": [
                {"slug": "overflow-expire", "content": "body", "expire_at": "9999-12-31T23:00:00-05:00"},
                {"slug": "overflow-created", "content": "body 2", "created_at": "0001-01-01T00:00:00+01:00"},
                {"slug": "good-after-overflow", "content": "good"},
            ]
        },
    }
    response = _post_import(alice, archive)
    params = _location_params(response)
    assert params["imported"] == "2"
    assert params["skipped"] == "1"
    assert get_paste_row("overflow-expire") is None
    assert get_paste_row("overflow-created") is not None
    assert get_paste_row("good-after-overflow") is not None


def test_import_enforces_revision_caps(clients, monkeypatch):
    alice = clients("alice")
    monkeypatch.setattr("app.services.PROFILE_IMPORT_MAX_REVISIONS_PER_PASTE", 2)
    monkeypatch.setattr("app.services.PROFILE_IMPORT_MAX_TOTAL_REVISIONS", 3)
    archive = {
        "version": 2,
        "sections": {
            "saved": [
                {
                    "slug": "rev-paste-one",
                    "content": "body one",
                    "revisions": [
                        {"revision_number": 1, "content": "r1"},
                        {"revision_number": 2, "content": "r2"},
                        {"revision_number": 3, "content": "r3"},
                        {"revision_number": 4, "content": "r4"},
                    ],
                },
                {
                    "slug": "rev-paste-two",
                    "content": "body two",
                    "revisions": [
                        {"revision_number": 1, "content": "s1"},
                        {"revision_number": 2, "content": "s2"},
                    ],
                },
                {"slug": "rev-paste-three", "content": "body three"},
            ]
        },
    }
    response = _post_import(alice, archive)
    params = _location_params(response)
    assert params["imported"] == "3"
    assert params["skipped"] == "4"
    assert [rev.revision_number for rev in _revisions_for("rev-paste-one")] == [1, 2]
    assert [rev.revision_number for rev in _revisions_for("rev-paste-two")] == [1]
    assert _revisions_for("rev-paste-three") == []


def test_encrypted_paste_export_import_never_exposes_keys_or_plaintext(clients):
    alice = clients("alice")
    bob = clients("bob")
    ciphertext_one = "Q0lQSEVSVEVYVF9NQVJLRVJfMTIzNDU2Nzg5MA=="
    ciphertext_two = "TkVXX0NJUEhFUlRFWFRfTUFSS0VSXzEyMzQ1Njc4OTA="
    plaintext_marker = "TOP_SECRET_PLAINTEXT_MARKER"
    slug = _publish(
        alice,
        content=ciphertext_one,
        title="Encrypted Doc",
        visibility="private",
        encrypted="true",
    )
    row = get_paste_row(slug)
    assert row is not None
    edit_key = row.edit_key
    edit_response = _edit_paste(
        alice,
        slug,
        key=edit_key,
        content=ciphertext_two,
        title="Encrypted Doc",
        visibility="private",
        stickers=json.dumps(["plain sticker"]),
    )
    assert edit_response.status_code == 303, edit_response.text
    row = get_paste_row(slug)
    assert bool(row.is_encrypted) is True
    assert row.content == ciphertext_two
    assert _stickers_for(slug) == []
    assert _links_from(slug) == []
    revisions = _revisions_for(slug)
    assert [rev.content for rev in revisions] == [ciphertext_one, ciphertext_two]

    export = alice.get("/account/export", params={"section": "all"})
    assert export.status_code == 200
    assert ciphertext_one in export.text
    assert ciphertext_two in export.text
    assert edit_key not in export.text
    assert plaintext_marker not in export.text
    payload = export.json()
    item = payload["sections"]["saved"][0]
    assert item["is_encrypted"] is True
    assert item["stickers"] == []
    assert "edit_key" not in item
    assert "encryption_key" in payload["manifest"]["excluded"]
    assert "encryption_key" in payload["manifest"]["notes"]

    with SessionLocal() as session:
        alice_row = session.scalar(select(Paste).where(Paste.slug == slug))
        assert alice_row is not None
        session.delete(alice_row)
        session.commit()

    imported = _post_import(bob, payload)
    import_params = _location_params(imported)
    assert import_params["imported"] == "1"
    assert import_params["conflicts"] == "0"
    bob_row = get_paste_row(slug)
    assert bob_row.owner_id == _user_by_name("bob").id
    assert bool(bob_row.is_encrypted) is True
    assert bob_row.content == ciphertext_two
    assert bob_row.edit_key != edit_key
    assert [rev.content for rev in _revisions_for(slug)] == [ciphertext_one, ciphertext_two]
    assert bob.get(f"/raw/{slug}").text == ciphertext_two
    assert bob.get(f"/raw/{slug}/pdf").status_code == 200
    account_page = bob.get("/account")
    assert account_page.status_code == 200
    assert "Encrypted content" in account_page.text
    assert ciphertext_two not in account_page.text
    search = bob.get("/search", params={"q": ciphertext_two})
    assert search.status_code == 200
    assert slug not in search.text
