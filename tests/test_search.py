from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Paste
from app.services import REVEAL_GRANT_TTL_SECONDS
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect


def test_burn_paste_hidden_from_search(client):
    marker = "burn-search-marker-7f3a"
    response = publish_paste(client, content=marker, title="Burn secret", expires="burn")
    slug = slug_from_success_redirect(response)

    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert marker not in confirm.text
    opened = client.post(
        f"/open/{slug}",
        data={"csrf_token": extract_csrf_token(confirm.text)},
        follow_redirects=False,
    )
    assert opened.status_code == 303

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert marker in view.text

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert "Burn secret" not in search.text
    assert slug not in search.text
    assert "search-results" not in search.text

    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        assert paste.view_count == 1
        paste.last_viewed_at = datetime.now(timezone.utc) - timedelta(seconds=REVEAL_GRANT_TTL_SECONDS + 1)
        session.commit()

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert "Burn secret" not in search.text
    assert slug not in search.text

    with SessionLocal() as session:
        assert session.scalar(select(Paste).where(Paste.slug == slug)) is None


def test_time_expired_paste_hidden_from_search(client):
    marker = "time-expired-marker-9c2e"
    response = publish_paste(client, content=marker, title="Expired secret", expires="1h")
    slug = slug_from_success_redirect(response)

    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        paste.expire_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        session.commit()

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert "Expired secret" not in search.text
    assert slug not in search.text
    assert "search-results" not in search.text

    with SessionLocal() as session:
        assert session.scalar(select(Paste).where(Paste.slug == slug)) is None


def test_active_paste_visible_in_search(client):
    marker = "active-search-marker-4b8d"
    response = publish_paste(client, content=marker, title="Active paste", visibility="public")
    slug = slug_from_success_redirect(response)

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert marker in search.text
    assert slug in search.text


def test_search_escapes_like_wildcards(client):
    response = publish_paste(client, content="wildcard-guard-content", title="Wildcard guard")
    slug = slug_from_success_redirect(response)

    for query in ("%", "_", "\\"):
        search = client.get("/search", params={"q": query})
        assert search.status_code == 200
        assert slug not in search.text


def test_startup_purges_expired_pastes():
    with SessionLocal() as session:
        session.add(
            Paste(
                slug="startup-expired",
                title="Old paste",
                content="old content",
                edit_key="startup-key",
                expire_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            )
        )
        session.commit()

    with TestClient(app):
        pass

    with SessionLocal() as session:
        assert session.scalar(select(Paste).where(Paste.slug == "startup-expired")) is None
