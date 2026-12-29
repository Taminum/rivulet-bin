from __future__ import annotations

import re

from app.rendering import render_markdown
from tests.access_utils import get_paste_row, new_client, register_user
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect
from tests.session_helpers import edit_key_from_success


XSS_MARKDOWN = """<script>alert(1)</script>
<img src=x onerror=alert(1)>
[click](javascript:alert(1))
<a href="data:text/html,<script>alert(1)</script>">data link</a>
[[targetpage|Hello]]
[[targetpage|<img src=x onerror=alert(2)>]]
`[[targetpage]]`
"""


def test_render_markdown_strips_scripts_events_and_dangerous_uris():
    rendered = str(render_markdown(XSS_MARKDOWN))
    assert "<script" not in rendered
    assert "onerror" not in rendered
    assert "javascript:" not in rendered
    assert "data:text/html" not in rendered
    assert "<img" not in rendered


def test_preview_endpoint_sanitizes_markdown_and_requires_csrf():
    client = new_client()
    page = client.get("/")
    token = extract_csrf_token(page.text)

    response = client.post(
        "/preview",
        data={"content": XSS_MARKDOWN, "csrf_token": token},
    )
    assert response.status_code == 200
    assert "<script" not in response.text
    assert "onerror" not in response.text
    assert "javascript:" not in response.text
    assert "data:text/html" not in response.text
    assert "<img" not in response.text

    tasks = client.post(
        "/preview",
        data={"content": "- [x] done\n- [ ] todo", "csrf_token": token},
    )
    assert tasks.status_code == 200
    assert 'class="task-checkbox"' in tasks.text
    assert "disabled" in tasks.text
    assert "data-task-index=\"0\"" in tasks.text
    assert "data-task-index=\"1\"" in tasks.text

    missing_csrf = client.post("/preview", data={"content": "hello"})
    assert missing_csrf.status_code == 403


def test_csp_disallows_inline_scripts_and_templates_have_no_inline_scripts():
    client = new_client()
    for path in ("/", "/about", "/login", "/register", "/search"):
        response = client.get(path)
        assert response.status_code == 200
        csp = response.headers["content-security-policy"]
        directives = {}
        for part in csp.split(";"):
            part = part.strip()
            if not part:
                continue
            name, _, value = part.partition(" ")
            directives[name] = value.strip()
        assert directives["default-src"] == "'self'"
        assert directives["script-src"] == "'self'"
        assert "unsafe-inline" not in directives["script-src"]
        assert directives["object-src"] == "'none'"
        assert directives["base-uri"] == "'self'"
        assert directives["form-action"] == "'self'"
        assert directives["frame-ancestors"] == "'none'"
        assert "'self'" in directives["style-src"]

        script_tags = re.findall(r"<script\b[^>]*>", response.text, flags=re.IGNORECASE)
        assert script_tags
        for tag in script_tags:
            assert re.search(r'\bsrc="', tag), tag
        assert "/static/theme-init.js" in response.text
        assert "/static/app.js" in response.text
        assert "marked.min.js" not in response.text


def test_markdown_view_and_revisions_sanitize_content_and_render_wiki_links():
    client = new_client()
    target = publish_paste(
        client,
        content="target body",
        title="Target",
        custom_slug="targetpage",
        mode="code",
        syntax="text",
    )
    assert target.status_code == 303

    published = publish_paste(
        client,
        content=XSS_MARKDOWN,
        title="Markdown security",
        mode="markdown",
        syntax="markdown",
    )
    slug, key = edit_key_from_success(published)
    assert get_paste_row(slug) is not None

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    body = view.text
    assert "onerror" not in body
    assert 'href="javascript:' not in body
    assert "data:text/html" not in body
    assert '<a class="wiki-link" href="/targetpage">Hello</a>' in body
    assert "<code>[[targetpage]]</code>" in body

    edit_page = client.get(f"/edit/{slug}?key={key}")
    assert edit_page.status_code == 200
    token = extract_csrf_token(edit_page.text)
    edited = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "Markdown security",
            "tags": "",
            "content": "clean content",
            "custom_slug": slug,
            "syntax": "text",
            "mode": "code",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edited.status_code == 303

    revisions = client.get(f"/revisions/{slug}?key={key}")
    assert revisions.status_code == 200
    snapshot = client.get(f"/revisions/{slug}/1?key={key}")
    assert snapshot.status_code == 200
    assert "onerror" not in snapshot.text
    assert 'href="javascript:' not in snapshot.text
    assert '<a class="wiki-link" href="/targetpage">Hello</a>' in snapshot.text

    compare = client.get(f"/revisions/{slug}/1/compare?key={key}")
    assert compare.status_code == 200
    assert "onerror" not in compare.text
    assert 'href="javascript:' not in compare.text
    assert '<a class="wiki-link" href="/targetpage">Hello</a>' in compare.text


def test_markdown_page_csp_and_editor_pages_have_no_inline_scripts():
    client = new_client()
    register_user(client, "markdownuser")
    published = publish_paste(
        client,
        content="plain markdown",
        title="MD",
        mode="markdown",
        syntax="markdown",
    )
    slug, key = edit_key_from_success(published)
    for path in (f"/{slug}", f"/edit/{slug}?key={key}", "/account"):
        response = client.get(path)
        assert response.status_code == 200, path
        script_tags = re.findall(r"<script\b[^>]*>", response.text, flags=re.IGNORECASE)
        assert script_tags
        for tag in script_tags:
            assert re.search(r'\bsrc="', tag), tag
