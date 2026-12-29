from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from tests.helpers import extract_csrf_token


def register_user(client: TestClient, username: str, password: str = "password123"):
    page = client.get("/register")
    assert page.status_code == 200
    token = extract_csrf_token(page.text)
    return client.post(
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


def login_user(client: TestClient, username: str, password: str = "password123"):
    page = client.get("/login")
    assert page.status_code == 200
    token = extract_csrf_token(page.text)
    return client.post(
        "/login",
        data={
            "username": username,
            "password": password,
            "next_path": "/account",
            "csrf_token": token,
        },
        follow_redirects=False,
    )


def csrf_from(client: TestClient, path: str = "/") -> str:
    page = client.get(path)
    assert page.status_code == 200, page.text
    return extract_csrf_token(page.text)


def edit_key_from_success(response) -> tuple[str, str]:
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    parsed = urlparse(location)
    slug = parsed.path.rstrip("/").rsplit("/", 1)[-1]
    key = parse_qs(parsed.query)["key"][0]
    return slug, key
