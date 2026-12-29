from __future__ import annotations

import base64
import hashlib
import hmac
import time

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.database import SessionLocal, engine
from app.main import app
from app.models import Bookmark, Note, Paste, PasteCollaborator, PasteRevision, User
from app.services import _bump_session_version
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect
from tests.session_helpers import csrf_from, edit_key_from_success, login_user, register_user


def test_legacy_session_token_format_is_rejected():
    issued_at = int(time.time())
    payload = f"1:{issued_at}"
    signature = hmac.new(
        get_settings().secret_salt.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    legacy_token = base64.urlsafe_b64encode(f"{payload}:{signature}".encode("utf-8")).decode("utf-8").rstrip("=")
    with TestClient(app, cookies={"rivulet_session": legacy_token}) as stale_client:
        response = stale_client.get("/account", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"].startswith("/login")


def test_session_version_bump_is_atomic_against_stale_orm_state():
    with SessionLocal() as setup:
        user = User(username="atomicuser", password_hash="x")
        setup.add(user)
        setup.commit()
        user_id = user.id

    with SessionLocal() as stale_session, SessionLocal() as fresh_session:
        stale_user = stale_session.get(User, user_id)
        assert stale_user is not None
        assert stale_user.session_version == 0
        assert _bump_session_version(fresh_session, user_id) == 1
        assert _bump_session_version(stale_session, user_id) == 2

    with SessionLocal() as check_session:
        assert check_session.get(User, user_id).session_version == 2


def test_deleted_account_cookie_cannot_authenticate_reused_sqlite_id(client):
    assert register_user(client, "oldalice").status_code == 303
    old_token = client.cookies.get("rivulet_session")
    with SessionLocal() as session:
        old_user = session.scalar(select(User).where(User.username == "oldalice"))
        old_id = old_user.id
        old_epoch = old_user.session_epoch
    assert old_id and old_epoch

    token = csrf_from(client, "/account?tab=settings")
    deleted = client.post(
        "/account/settings/delete",
        data={
            "current_password": "password123",
            "confirm_delete": "yes",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert deleted.status_code == 303

    with TestClient(app) as new_client:
        assert register_user(new_client, "newalice").status_code == 303
        with SessionLocal() as session:
            new_user = session.scalar(select(User).where(User.username == "newalice"))
            if engine.dialect.name == "sqlite":
                assert new_user.id == old_id
            else:
                # PostgreSQL sequences do not reuse ids; the old token must still be rejected.
                assert new_user.id != old_id
            assert new_user.session_version == 0
            assert new_user.session_epoch != old_epoch

    with TestClient(app, cookies={"rivulet_session": old_token}) as stale_client:
        stale = stale_client.get("/account", follow_redirects=False)
        assert stale.status_code == 303
        assert stale.headers["location"].startswith("/login")


def test_logout_requires_post_and_csrf(client):
    response = register_user(client, "logoutuser")
    assert response.status_code == 303
    old_token = client.cookies.get("rivulet_session")
    assert old_token

    get_logout = client.get("/logout", follow_redirects=False)
    assert get_logout.status_code in {404, 405}
    assert client.get("/account", follow_redirects=False).status_code == 200

    no_csrf = client.post("/logout", data={}, follow_redirects=False)
    assert no_csrf.status_code == 403
    assert client.get("/account", follow_redirects=False).status_code == 200

    published = publish_paste(client, content="history entry to clear")
    assert published.status_code == 303
    assert client.cookies.get("rivulet_history")

    page = client.get("/")
    assert '<form method="post" action="/logout"' in page.text
    token = extract_csrf_token(page.text)
    logout = client.post("/logout", data={"csrf_token": token}, follow_redirects=False)
    assert logout.status_code == 303
    assert logout.headers["location"] == "/"
    assert not client.cookies.get("rivulet_session")
    assert not client.cookies.get("rivulet_history")
    after = client.get("/account", follow_redirects=False)
    assert after.status_code == 303
    assert after.headers["location"].startswith("/login")

    with TestClient(app, cookies={"rivulet_session": old_token}) as stale_client:
        stale = stale_client.get("/account", follow_redirects=False)
        assert stale.status_code == 303
        assert stale.headers["location"].startswith("/login")


def test_two_logins_have_unique_tokens_and_logout_revokes_all(client):
    assert register_user(client, "multisession").status_code == 303
    token_a = client.cookies.get("rivulet_session")

    with TestClient(app) as second_client:
        assert login_user(second_client, "multisession").status_code == 303
        token_b = second_client.cookies.get("rivulet_session")
        assert token_a and token_b
        assert token_a != token_b

        token = csrf_from(client)
        logout = client.post("/logout", data={"csrf_token": token}, follow_redirects=False)
        assert logout.status_code == 303

        with TestClient(app, cookies={"rivulet_session": token_b}) as stale_client:
            stale = stale_client.get("/account", follow_redirects=False)
            assert stale.status_code == 303
            assert stale.headers["location"].startswith("/login")


def test_password_change_requires_current_and_revokes_old_sessions(client):
    assert register_user(client, "passuser", password="password123").status_code == 303
    token_a = client.cookies.get("rivulet_session")

    with TestClient(app) as second_client:
        assert login_user(second_client, "passuser", password="password123").status_code == 303
        token_b = second_client.cookies.get("rivulet_session")

        token = csrf_from(client, "/account?tab=settings")
        wrong = client.post(
            "/account/settings/password",
            data={
                "current_password": "not-the-password",
                "new_password": "newpassword123",
                "confirm_password": "newpassword123",
                "csrf_token": token,
            },
            follow_redirects=False,
        )
        assert wrong.status_code == 400
        assert "Current password is incorrect." in wrong.text
        assert client.cookies.get("rivulet_session") == token_a

        changed = client.post(
            "/account/settings/password",
            data={
                "current_password": "password123",
                "new_password": "newpassword123",
                "confirm_password": "newpassword123",
                "csrf_token": token,
            },
            follow_redirects=False,
        )
        assert changed.status_code == 303
        assert "notice=password_updated" in changed.headers["location"]
        new_token = client.cookies.get("rivulet_session")
        assert new_token and new_token != token_a
        assert client.get("/account", follow_redirects=False).status_code == 200

        for stale_token in (token_a, token_b):
            with TestClient(app, cookies={"rivulet_session": stale_token}) as stale_client:
                stale = stale_client.get("/account", follow_redirects=False)
                assert stale.status_code == 303
                assert stale.headers["location"].startswith("/login")

        with TestClient(app) as old_password_client:
            old_login = login_user(old_password_client, "passuser", password="password123")
            assert old_login.status_code == 400
        with TestClient(app) as new_password_client:
            new_login = login_user(new_password_client, "passuser", password="newpassword123")
            assert new_login.status_code == 303


def test_account_deletion_requires_confirmation_and_cleans_up(client):
    assert register_user(client, "alice").status_code == 303
    alice_publish = publish_paste(client, content="alice owned content", title="Alice paste")
    alice_slug = slug_from_success_redirect(alice_publish)
    with SessionLocal() as session:
        alice = session.scalar(select(User).where(User.username == "alice"))
        alice_id = alice.id
        alice_paste = session.scalar(select(Paste).where(Paste.slug == alice_slug))
        alice_paste_id = alice_paste.id
        session.add(Bookmark(user_id=alice_id, title="Alice bookmark", url="https://example.com"))
        session.add(Note(user_id=alice_id, content="Alice note"))
        session.commit()
    old_alice_token = client.cookies.get("rivulet_session")

    with TestClient(app) as bob_client:
        assert register_user(bob_client, "bob").status_code == 303
        bob_publish = publish_paste(bob_client, content="bob content", title="Bob paste")
        bob_slug, bob_key = edit_key_from_success(bob_publish)

        edit_page = client.get(f"/edit/{bob_slug}?key={bob_key}")
        assert edit_page.status_code == 200
        edit_token = extract_csrf_token(edit_page.text)
        saved = client.post(
            f"/edit/{bob_slug}",
            data={
                "key": bob_key,
                "title": "Bob paste",
                "tags": "",
                "content": "alice edited bob's paste",
                "custom_slug": bob_slug,
                "syntax": "text",
                "mode": "code",
                "csrf_token": edit_token,
            },
            follow_redirects=False,
        )
        assert saved.status_code == 303

        with SessionLocal() as session:
            bob_paste = session.scalar(select(Paste).where(Paste.slug == bob_slug))
            assert bob_paste is not None
            assert bob_paste.last_editor_id == alice_id
            assert any(c.user_id == alice_id for c in bob_paste.collaborators)

        settings_token = csrf_from(client, "/account?tab=settings")
        no_confirm = client.post(
            "/account/settings/delete",
            data={"current_password": "password123", "csrf_token": settings_token},
            follow_redirects=False,
        )
        assert no_confirm.status_code == 400
        wrong_password = client.post(
            "/account/settings/delete",
            data={
                "current_password": "wrong-password",
                "confirm_delete": "yes",
                "csrf_token": settings_token,
            },
            follow_redirects=False,
        )
        assert wrong_password.status_code == 400
        assert client.get("/account", follow_redirects=False).status_code == 200

        deleted = client.post(
            "/account/settings/delete",
            data={
                "current_password": "password123",
                "confirm_delete": "yes",
                "csrf_token": settings_token,
            },
            follow_redirects=False,
        )
        assert deleted.status_code == 303
        assert deleted.headers["location"] == "/"
        assert not client.cookies.get("rivulet_session")

        with SessionLocal() as session:
            assert session.scalar(select(User).where(User.username == "alice")) is None
            assert session.scalar(select(Paste).where(Paste.slug == alice_slug)) is None
            assert session.scalars(
                select(PasteRevision).where(PasteRevision.paste_id == alice_paste_id)
            ).all() == []
            assert session.scalars(
                select(PasteCollaborator).where(PasteCollaborator.paste_id == alice_paste_id)
            ).all() == []
            assert session.scalars(select(Bookmark).where(Bookmark.user_id == alice_id)).all() == []
            assert session.scalars(select(Note).where(Note.user_id == alice_id)).all() == []
            bob_paste = session.scalar(select(Paste).where(Paste.slug == bob_slug))
            assert bob_paste is not None
            assert bob_paste.last_editor_id is None
            assert session.scalars(select(PasteCollaborator).where(PasteCollaborator.paste_id == bob_paste.id)).all() == []
            revisions = session.scalars(select(PasteRevision).where(PasteRevision.paste_id == bob_paste.id)).all()
            assert all(revision.editor_id != alice_id for revision in revisions)

        with TestClient(app, cookies={"rivulet_session": old_alice_token}) as stale_client:
            stale = stale_client.get("/account", follow_redirects=False)
            assert stale.status_code == 303
            assert stale.headers["location"].startswith("/login")

        with TestClient(app) as login_client:
            assert login_user(login_client, "alice", password="password123").status_code == 400

        assert bob_client.get(f"/{bob_slug}", follow_redirects=False).status_code == 200
