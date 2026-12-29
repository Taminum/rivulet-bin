from __future__ import annotations

import re

from fastapi.testclient import TestClient

CSRF_INPUT_RE = re.compile(r'name="csrf_token"\s+value="([^"]+)"')


def extract_csrf_token(html: str) -> str:
    match = CSRF_INPUT_RE.search(html)
    assert match is not None, "CSRF token hidden input not found"
    return match.group(1)


def publish_paste(client: TestClient, *, content: str = "hello world", **overrides: str):
    page = client.get("/")
    assert page.status_code == 200
    token = extract_csrf_token(page.text)
    data = {
        "title": "",
        "tags": "",
        "content": content,
        "custom_slug": "",
        "syntax": "text",
        "mode": "code",
        "expires": "never",
        "visibility": "unlisted",
        "csrf_token": token,
    }
    data.update(overrides)
    return client.post("/publish", data=data, follow_redirects=False)


def slug_from_success_redirect(response) -> str:
    assert response.status_code == 303, response.text
    location = response.headers["location"]
    path = location.split("?", 1)[0]
    return path.rstrip("/").rsplit("/", 1)[-1]
