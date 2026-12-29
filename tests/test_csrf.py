from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from tests.helpers import extract_csrf_token, slug_from_success_redirect


def test_fresh_client_publishes_on_first_post(client):
    page = client.get("/")
    token = extract_csrf_token(page.text)
    assert token == client.cookies.get("csrf_token")

    response = client.post(
        "/publish",
        data={
            "title": "",
            "tags": "",
            "content": "fresh client paste",
            "custom_slug": "",
            "syntax": "text",
            "mode": "code",
            "expires": "never",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    slug_from_success_redirect(response)


def test_fresh_client_registers_on_first_post(client):
    page = client.get("/register")
    token = extract_csrf_token(page.text)
    assert token == client.cookies.get("csrf_token")

    response = client.post(
        "/register",
        data={
            "username": "freshuser",
            "password": "password123",
            "confirm_password": "password123",
            "next_path": "/account",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/account"


def test_fresh_client_logs_in_on_first_post(client):
    page = client.get("/register")
    token = extract_csrf_token(page.text)
    register = client.post(
        "/register",
        data={
            "username": "loginuser",
            "password": "password123",
            "confirm_password": "password123",
            "next_path": "/account",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert register.status_code == 303

    with TestClient(app) as fresh_client:
        page = fresh_client.get("/login")
        token = extract_csrf_token(page.text)
        assert token == fresh_client.cookies.get("csrf_token")

        response = fresh_client.post(
            "/login",
            data={
                "username": "loginuser",
                "password": "password123",
                "next_path": "/account",
                "csrf_token": token,
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        assert response.headers["location"] == "/account"
