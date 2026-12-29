from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Paste, PasteCollaborator, PasteRevision, User
from tests.helpers import extract_csrf_token, publish_paste
from tests.session_helpers import csrf_from, edit_key_from_success, register_user


def _user_id(username: str) -> int:
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.username == username))
        assert user is not None
        return user.id


def _edit_paste(client: TestClient, slug: str, key: str, content: str, csrf_token: str):
    return client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "",
            "tags": "",
            "content": content,
            "custom_slug": slug,
            "syntax": "text",
            "mode": "code",
            "csrf_token": csrf_token,
        },
        follow_redirects=False,
    )


def test_first_logged_in_editor_of_anonymous_paste_becomes_collaborator_not_owner(client):
    published = publish_paste(client, content="anonymous original")
    slug, key = edit_key_from_success(published)

    with TestClient(app) as alice_client:
        assert register_user(alice_client, "alice").status_code == 303
        alice_id = _user_id("alice")
        page = alice_client.get(f"/edit/{slug}?key={key}")
        assert page.status_code == 200
        token = extract_csrf_token(page.text)
        saved = _edit_paste(alice_client, slug, key, "alice edit", token)
        assert saved.status_code == 303

        with SessionLocal() as session:
            paste = session.scalar(select(Paste).where(Paste.slug == slug))
            assert paste is not None
            assert paste.owner_id is None
            assert paste.last_editor_id == alice_id
            collaborators = session.scalars(
                select(PasteCollaborator).where(PasteCollaborator.paste_id == paste.id)
            ).all()
            assert [c.user_id for c in collaborators] == [alice_id]
            revisions = session.scalars(
                select(PasteRevision).where(PasteRevision.paste_id == paste.id).order_by(PasteRevision.revision_number)
            ).all()
            assert revisions[-1].editor_id == alice_id

        shared = alice_client.get("/account?tab=shared")
        assert shared.status_code == 200
        assert slug in shared.text

    with TestClient(app) as bob_client:
        assert register_user(bob_client, "bob").status_code == 303
        bob_id = _user_id("bob")
        page = bob_client.get(f"/edit/{slug}?key={key}")
        assert page.status_code == 200
        token = extract_csrf_token(page.text)
        assert _edit_paste(bob_client, slug, key, "bob edit", token).status_code == 303

        with SessionLocal() as session:
            paste = session.scalar(select(Paste).where(Paste.slug == slug))
            assert paste is not None
            assert paste.owner_id is None
            collaborators = session.scalars(
                select(PasteCollaborator).where(PasteCollaborator.paste_id == paste.id)
            ).all()
            assert {c.user_id for c in collaborators} == {alice_id, bob_id}


def test_owned_paste_keeps_owner_when_collaborator_edits(client):
    assert register_user(client, "owner").status_code == 303
    owner_id = _user_id("owner")
    published = publish_paste(client, content="owner content")
    slug, key = edit_key_from_success(published)

    with TestClient(app) as editor_client:
        assert register_user(editor_client, "editor").status_code == 303
        editor_id = _user_id("editor")
        page = editor_client.get(f"/edit/{slug}?key={key}")
        assert page.status_code == 200
        token = extract_csrf_token(page.text)
        assert _edit_paste(editor_client, slug, key, "editor content", token).status_code == 303

        with SessionLocal() as session:
            paste = session.scalar(select(Paste).where(Paste.slug == slug))
            assert paste is not None
            assert paste.owner_id == owner_id
            assert paste.last_editor_id == editor_id
            assert any(c.user_id == editor_id for c in paste.collaborators)

        account_token = csrf_from(editor_client, "/account?tab=shared")
        denied = editor_client.post(
            f"/account/delete/{slug}",
            data={"csrf_token": account_token},
            follow_redirects=False,
        )
        assert denied.status_code == 403
        with SessionLocal() as session:
            assert session.scalar(select(Paste).where(Paste.slug == slug)) is not None


def test_delete_anonymous_paste_with_edit_key(client):
    published = publish_paste(client, content="delete me by key")
    slug, key = edit_key_from_success(published)
    token = csrf_from(client)

    no_key = client.post(
        f"/edit/{slug}/delete",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert no_key.status_code == 403

    wrong_key = client.post(
        f"/edit/{slug}/delete",
        data={"key": "wrong-key", "csrf_token": token},
        follow_redirects=False,
    )
    assert wrong_key.status_code == 403

    no_csrf = client.post(
        f"/edit/{slug}/delete",
        data={"key": key},
        follow_redirects=False,
    )
    assert no_csrf.status_code == 403

    with SessionLocal() as session:
        assert session.scalar(select(Paste).where(Paste.slug == slug)) is not None

    deleted = client.post(
        f"/edit/{slug}/delete",
        data={"key": key, "csrf_token": token},
        follow_redirects=False,
    )
    assert deleted.status_code == 303
    assert deleted.headers["location"] == "/"
    with SessionLocal() as session:
        assert session.scalar(select(Paste).where(Paste.slug == slug)) is None


def test_logged_in_user_without_key_cannot_delete_anonymous_paste(client):
    published = publish_paste(client, content="protected anonymous")
    slug, _key = edit_key_from_success(published)

    with TestClient(app) as other_client:
        assert register_user(other_client, "stranger").status_code == 303
        token = csrf_from(other_client)
        denied = other_client.post(
            f"/edit/{slug}/delete",
            data={"csrf_token": token},
            follow_redirects=False,
        )
        assert denied.status_code == 403
        with SessionLocal() as session:
            assert session.scalar(select(Paste).where(Paste.slug == slug)) is not None


def test_collaborator_can_delete_anonymous_paste_from_account(client):
    published = publish_paste(client, content="anonymous collab delete")
    slug, key = edit_key_from_success(published)

    with TestClient(app) as collaborator_client:
        assert register_user(collaborator_client, "collab").status_code == 303
        assert collaborator_client.get(f"/edit/{slug}?key={key}").status_code == 200
        token = csrf_from(collaborator_client, "/account?tab=shared")
        deleted = collaborator_client.post(
            f"/account/delete/{slug}",
            data={"csrf_token": token},
            follow_redirects=False,
        )
        assert deleted.status_code == 303
        with SessionLocal() as session:
            assert session.scalar(select(Paste).where(Paste.slug == slug)) is None


def test_edit_page_contains_delete_form_for_key_holder(client):
    published = publish_paste(client, content="has delete form")
    slug, key = edit_key_from_success(published)
    page = client.get(f"/edit/{slug}?key={key}")
    assert page.status_code == 200
    assert f'action="/edit/{slug}/delete"' in page.text
    assert 'data-delete-form' in page.text
