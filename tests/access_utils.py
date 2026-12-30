from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.database import SessionLocal
from app.main import app
from app.models import Paste
from tests.helpers import extract_csrf_token


def new_client() -> TestClient:
    return TestClient(app)


def register_user(client: TestClient, username: str, password: str = "password123") -> TestClient:
    page = client.get("/register")
    token = extract_csrf_token(page.text)
    response = client.post(
        "/register",
        data={
            "username": username,
            "password": password,
            "confirm_password": password,
            "next_path": "/account",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return client


def csrf_for(client: TestClient, path: str = "/") -> str:
    page = client.get(path)
    assert page.status_code == 200, page.text
    return extract_csrf_token(page.text)


def get_paste_row(slug: str) -> Paste | None:
    with SessionLocal() as session:
        return session.scalar(select(Paste).where(Paste.slug == slug))


def set_expire_at(slug: str, *, past: bool = True) -> None:
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        paste.expire_at = datetime.now(timezone.utc) + (
            timedelta(minutes=-5) if past else timedelta(hours=1)
        )
        session.commit()


def set_view_count(slug: str, count: int) -> None:
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        paste.view_count = count
        session.commit()
