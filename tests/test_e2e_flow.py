from __future__ import annotations

import json
import re
from urllib.parse import parse_qs, urlparse

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Paste, PasteLink, PasteRevision, Sticker
from tests.access_utils import (
    csrf_for,
    get_paste_row,
    new_client,
    register_user,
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
            "syntax": "text",
            "mode": "code",
            "visibility": visibility,
            "stickers": stickers,
            "csrf_token": token,
        },
        follow_redirects=False,
    )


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


def test_encrypted_edit_page_locks_save_until_decrypted(clients):
    alice = clients("alice")
    ciphertext = "Q0lQSEVSVEVYVF9NQVJLRVJfMTIzNDU2Nzg5MA=="
    slug = _publish(alice, content=ciphertext, title="Encrypted", encrypted="true")
    row = get_paste_row(slug)
    assert row is not None

    edit_page = alice.get(f"/edit/{slug}", params={"key": row.edit_key})
    assert edit_page.status_code == 200
    html = edit_page.text
    assert "data-encrypted-save disabled" in html
    assert re.search(r'<textarea[^>]*class="editor-source"[^>]*readonly', html)
    assert "data-encrypted-edit-status" in html
    assert f'data-paste-slug="{slug}"' in html
    assert 'data-encrypted="true"' in html
    assert "data-preview-toggle" not in html
    assert "no server-side merge" in html
    assert "data-missing-key-text=" in html
    assert "data-bad-key-text=" in html

    owner_without_key = alice.get(f"/edit/{slug}")
    assert owner_without_key.status_code == 200
    assert "data-encrypted-save disabled" in owner_without_key.text


def test_encrypted_success_page_exposes_payload_for_key_verification(clients):
    alice = clients("alice")
    ciphertext = "U1VDQ0VTU19DSVBIRVJURVhUX01BUktFUl8xMjM0NTY3ODkw"
    slug = _publish(alice, content=ciphertext, title="Encrypted", encrypted="true")
    row = get_paste_row(slug)
    assert row is not None

    success = alice.get(f"/success/{slug}", params={"key": row.edit_key})
    assert success.status_code == 200
    assert f'data-success-slug="{slug}"' in success.text
    assert "data-encrypted-payload" in success.text
    assert ciphertext in success.text
    assert "#key=" in success.text


def test_encrypted_edit_saves_ciphertext_and_survives_slug_change(clients):
    alice = clients("alice")
    ciphertext_one = "Q0lQSEVSVEVYVF9PTkVfMTIzNDU2Nzg5MA=="
    ciphertext_two = "Q0lQSEVSVEVYVF9UV09fMTIzNDU2Nzg5MA=="
    ciphertext_three = "Q0lQSEVSVEVYVF9USFJFRV8xMjM0NTY3ODkw"
    plaintext_marker = "PLAINTEXT_SHOULD_NEVER_BE_STORED"
    slug = _publish(alice, content=ciphertext_one, title="Encrypted", encrypted="true")
    row = get_paste_row(slug)
    assert row is not None
    edit_key = row.edit_key

    first_edit = _edit_paste(
        alice,
        slug,
        key=edit_key,
        content=ciphertext_two,
        title="Encrypted",
        stickers=json.dumps(["sticker should be ignored"]),
    )
    assert first_edit.status_code == 303, first_edit.text
    row = get_paste_row(slug)
    assert bool(row.is_encrypted) is True
    assert row.content == ciphertext_two
    assert _stickers_for(slug) == []
    assert _links_from(slug) == []
    assert [rev.content for rev in _revisions_for(slug)] == [ciphertext_one, ciphertext_two]

    renamed_edit = _edit_paste(
        alice,
        slug,
        key=edit_key,
        content=ciphertext_three,
        title="Encrypted Renamed",
        custom_slug="enc-renamed",
    )
    assert renamed_edit.status_code == 303, renamed_edit.text
    location = urlparse(renamed_edit.headers["location"])
    assert location.path == "/success/enc-renamed"
    assert "key" in parse_qs(location.query)
    assert get_paste_row(slug) is None
    renamed = get_paste_row("enc-renamed")
    assert renamed is not None
    assert bool(renamed.is_encrypted) is True
    assert renamed.content == ciphertext_three
    assert [rev.content for rev in _revisions_for("enc-renamed")] == [
        ciphertext_one,
        ciphertext_two,
        ciphertext_three,
    ]
    assert alice.get(f"/raw/{slug}").status_code == 404
    assert alice.get("/raw/enc-renamed").text == ciphertext_three

    export = alice.get("/account/export", params={"section": "all"})
    assert export.status_code == 200
    for ciphertext in (ciphertext_one, ciphertext_two, ciphertext_three):
        assert ciphertext in export.text
    assert edit_key not in export.text
    assert plaintext_marker not in export.text
    item = export.json()["sections"]["saved"][0]
    assert item["is_encrypted"] is True
    assert [rev["content"] for rev in item["revisions"]] == [
        ciphertext_one,
        ciphertext_two,
        ciphertext_three,
    ]
    assert "edit_key" not in item

    revisions_page = alice.get("/revisions/enc-renamed", params={"key": edit_key})
    assert revisions_page.status_code == 200
    revision_one = alice.get("/revisions/enc-renamed/1", params={"key": edit_key})
    assert revision_one.status_code == 200
    assert plaintext_marker not in revision_one.text
    pdf = alice.get(f"/raw/enc-renamed/pdf")
    assert pdf.status_code == 200


def test_encrypted_publish_ignores_stickers_and_wiki_links(clients):
    alice = clients("alice")
    target_slug = _publish(alice, content="wiki target body", title="Target", visibility="public")
    ciphertext = "Q0lQSEVSVEVYVF9XSUtJXzEyMzQ1Njc4OTA="
    slug = _publish(
        alice,
        content=ciphertext,
        title="Encrypted Wiki",
        encrypted="true",
        stickers=json.dumps(["sticker text"]),
    )
    row = get_paste_row(slug)
    assert row is not None
    assert bool(row.is_encrypted) is True
    assert row.view_mode == "code"
    assert row.syntax == "text"
    assert bool(row.is_url) is False
    assert _stickers_for(slug) == []
    assert _links_from(slug) == []

    edit_archive = {
        "version": 2,
        "sections": {
            "saved": [
                {
                    "slug": "encrypted-with-stickers",
                    "content": ciphertext,
                    "is_encrypted": True,
                    "stickers": ["must be dropped"],
                    "links": [target_slug],
                    "view_mode": "markdown",
                    "syntax": "markdown",
                }
            ]
        },
    }
    token = csrf_for(alice, "/account?tab=settings")
    response = alice.post(
        "/account/import",
        data={"section": "all", "csrf_token": token},
        files={"archive": ("archive.json", json.dumps(edit_archive), "application/json")},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    imported = get_paste_row("encrypted-with-stickers")
    assert imported is not None
    assert bool(imported.is_encrypted) is True
    assert imported.view_mode == "code"
    assert imported.syntax == "text"
    assert _stickers_for("encrypted-with-stickers") == []
    assert _links_from("encrypted-with-stickers") == []


def test_collaborator_encrypted_edit_receives_ciphertext_only_and_states_limits(clients):
    alice = clients("alice")
    bob = clients("bob")
    ciphertext_one = "Q09MTEFCX0NJUEhFUlRFWFRfT05FXzEyMzQ1Njc4OTA="
    ciphertext_two = "Q09MTEFCX0NJUEhFUlRFWFRfVFdPXzEyMzQ1Njc4OTA="
    plaintext_marker = "COLLAB_PLAINTEXT_MARKER"
    slug = _publish(alice, content=ciphertext_one, title="Shared Encrypted", encrypted="true")
    row = get_paste_row(slug)
    assert row is not None
    edit_key = row.edit_key

    bob_edit_page = bob.get(f"/edit/{slug}", params={"key": edit_key})
    assert bob_edit_page.status_code == 200
    assert "data-encrypted-save disabled" in bob_edit_page.text
    assert "no server-side merge" in bob_edit_page.text
    assert "full link that includes the #key= fragment" in bob_edit_page.text
    assert "You joined this document as a collaborator." in bob_edit_page.text

    bob_save = _edit_paste(
        bob,
        slug,
        key=edit_key,
        content=ciphertext_two,
        title="Shared Encrypted",
        stickers=json.dumps(["collab sticker"]),
    )
    assert bob_save.status_code == 303, bob_save.text
    row = get_paste_row(slug)
    assert bool(row.is_encrypted) is True
    assert row.content == ciphertext_two
    assert plaintext_marker not in row.content
    assert _stickers_for(slug) == []
    assert _links_from(slug) == []
    assert [rev.content for rev in _revisions_for(slug)] == [ciphertext_one, ciphertext_two]
    with SessionLocal() as session:
        collaborator_ids = {
            collaborator.user_id
            for paste in session.scalars(select(Paste).where(Paste.slug == slug)).all()
            for collaborator in paste.collaborators
        }
    bob_user = next(user for user in _users() if user.username == "bob")
    assert bob_user.id in collaborator_ids
    assert alice.get(f"/raw/{slug}").text == ciphertext_two


def _users():
    from app.models import User

    with SessionLocal() as session:
        return list(session.scalars(select(User)).all())


def test_encrypted_view_requires_key_and_never_shows_plaintext(clients):
    alice = clients("alice")
    ciphertext = "VklFV19DSVBIRVJURVhUX01BUktFUl8xMjM0NTY3ODkw"
    plaintext_marker = "NEVER_SENT_PLAINTEXT_MARKER"
    slug = _publish(alice, content=ciphertext, title="Encrypted View", encrypted="true")

    view = alice.get(f"/{slug}")
    assert view.status_code == 200
    assert "data-encrypted-view" in view.text
    assert "data-encrypted-payload" in view.text
    assert ciphertext in view.text
    assert plaintext_marker not in view.text

    raw = alice.get(f"/raw/{slug}")
    assert raw.status_code == 200
    assert raw.text == ciphertext
    assert plaintext_marker not in raw.text

    account = alice.get("/account")
    assert account.status_code == 200
    assert "Encrypted content" in account.text
    assert ciphertext not in account.text
    assert plaintext_marker not in account.text

    search = alice.get("/search", params={"q": ciphertext})
    assert search.status_code == 200
    assert slug not in search.text

    export = alice.get("/account/export", params={"section": "all"})
    assert export.status_code == 200
    assert ciphertext in export.text
    assert plaintext_marker not in export.text
    assert "edit_key" not in export.json()["sections"]["saved"][0]
