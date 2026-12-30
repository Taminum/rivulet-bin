from __future__ import annotations

import re

from tests.helpers import publish_paste
from tests.session_helpers import edit_key_from_success


def test_home_and_edit_forms_work_without_js(client):
    home = client.get("/")
    assert home.status_code == 200
    assert '<form id="paste-form"' in home.text
    assert 'name="content"' in home.text
    assert re.search(r'<button[^>]*type="submit"[^>]*form="paste-form"', home.text)
    assert re.search(r'<button[^>]*data-preview-toggle[^>]*hidden', home.text)
    assert "marked.min.js" not in home.text

    published = publish_paste(
        client,
        content="- [ ] a\n- [ ] b",
        title="Fallback",
        custom_slug="fallback-edit",
        syntax="markdown",
        mode="markdown",
    )
    slug, key = edit_key_from_success(published)
    edit_page = client.get(f"/edit/{slug}", params={"key": key})
    assert edit_page.status_code == 200
    assert f'action="/edit/{slug}"' in edit_page.text
    assert 'name="content"' in edit_page.text
    assert re.search(r'<button[^>]*type="submit"[^>]*form="edit-form"', edit_page.text)
    assert re.search(r'<button[^>]*data-preview-toggle[^>]*hidden', edit_page.text)
    assert "marked.min.js" not in edit_page.text


def test_preview_rejects_oversized_content(client):
    token = client.get("/").text
    csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', token).group(1)
    response = client.post("/preview", data={"content": "a" * 200_001, "csrf_token": csrf})
    assert response.status_code == 413
