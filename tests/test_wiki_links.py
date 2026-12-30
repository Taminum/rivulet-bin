from __future__ import annotations

from sqlalchemy import event, func, select

from app.database import SessionLocal, engine
from app.models import Paste, PasteLink
from app.rendering import extract_wiki_links, render_markdown
from app.markdown_features import apply_wiki_links
from tests.access_utils import get_paste_row, new_client, register_user, set_expire_at
from tests.helpers import extract_csrf_token, publish_paste
from tests.session_helpers import edit_key_from_success


def _publish(client, *, content: str, title: str = "", visibility: str = "unlisted", **overrides):
    response = publish_paste(
        client,
        content=content,
        title=title,
        visibility=visibility,
        **overrides,
    )
    slug, key = edit_key_from_success(response)
    return slug, key


def test_extract_wiki_links_skips_fenced_and_inline_code():
    content = (
        "`[[inline1]]`\n"
        "```python\n[[fenced1]]\n```\n"
        "~~~\n[[fenced2]]\n~~~\n"
        "<code>[[htmlcode]]</code>\n"
        "<pre>\n[[htmlpre]]\n</pre>\n"
        "[[real1]] and [[real1|Label]] and [[real2]]\n"
    )
    assert extract_wiki_links(content) == ["real1", "real2"]


def test_wiki_links_skip_code_and_escape_labels_in_view_and_revisions(client):
    target_slug, _ = _publish(client, content="target body", title="Target", custom_slug="targetpage")
    content = (
        "[[targetpage|Hello]]\n"
        "`[[targetpage]]`\n"
        "```python\nx = [[targetpage|Code]]\n```\n"
        "[[targetpage|<b>Bold</b>]]\n"
        "[[targetpage|A & B]]\n"
    )
    slug, key = _publish(client, content=content, title="Wiki Source", mode="markdown", syntax="markdown")

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    body = view.text
    assert '<a class="wiki-link" href="/targetpage">Hello</a>' in body
    assert "<code>[[targetpage]]</code>" in body
    assert "x = [[targetpage|Code]]" in body
    assert '<a class="wiki-link" href="/targetpage">Code</a>' not in body
    assert '<a class="wiki-link" href="/targetpage">&lt;b&gt;Bold&lt;/b&gt;</a>' in body
    assert '<a class="wiki-link" href="/targetpage"><b>' not in body
    assert '<a class="wiki-link" href="/targetpage">A &amp; B</a>' in body
    assert "&amp;amp;" not in body

    edit_page = client.get(f"/edit/{slug}?key={key}")
    token = extract_csrf_token(edit_page.text)
    edited = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "Wiki Source",
            "tags": "",
            "content": "clean content",
            "custom_slug": slug,
            "syntax": "markdown",
            "mode": "markdown",
            "visibility": "unlisted",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edited.status_code == 303

    for path in (f"/revisions/{slug}/1?key={key}", f"/revisions/{slug}/1/compare?key={key}"):
        response = client.get(path)
        assert response.status_code == 200
        page = response.text
        assert '<a class="wiki-link" href="/targetpage">Hello</a>' in page
        assert "x = [[targetpage|Code]]" in page
        assert '<a class="wiki-link" href="/targetpage">Code</a>' not in page
        assert '<a class="wiki-link" href="/targetpage">&lt;b&gt;Bold&lt;/b&gt;</a>' in page


def test_wiki_links_and_backlinks_respect_visibility_and_expiry(client):
    alice = new_client()
    bob = new_client()
    try:
        register_user(alice, "wikialice")
        register_user(bob, "wikibob")
        private_slug, private_key = _publish(
            alice,
            content="private target",
            title="Private Target",
            custom_slug="privtarget",
            visibility="private",
        )
        source_slug, _ = _publish(
            bob,
            content="See [[privtarget]] and [[expiredtarget]]",
            title="Bob Source",
            custom_slug="bobsourcelink",
            mode="markdown",
            syntax="markdown",
        )
        expired_slug, _ = _publish(
            alice,
            content="expired target",
            title="Expired Target",
            custom_slug="expiredtarget",
        )
        set_expire_at(expired_slug, past=True)

        anonymous = new_client()
        anonymous_view = anonymous.get(f"/{source_slug}")
        assert anonymous_view.status_code == 200
        assert '<span class="wiki-link-broken" title="Paste not found">privtarget</span>' in anonymous_view.text
        assert '<a class="wiki-link" href="/privtarget">' not in anonymous_view.text
        assert '<span class="wiki-link-broken" title="Paste not found">expiredtarget</span>' in anonymous_view.text

        alice_view = alice.get(f"/{source_slug}")
        assert alice_view.status_code == 200
        assert '<a class="wiki-link" href="/privtarget">privtarget</a>' in alice_view.text
        assert '<span class="wiki-link-broken" title="Paste not found">expiredtarget</span>' in alice_view.text

        # Backlinks from a private source are hidden from anonymous readers but visible to the target owner.
        private_source_slug, _ = _publish(
            alice,
            content="links to [[targetbacklink]]",
            title="Private Backlink Source",
            custom_slug="privatesourcelink",
            visibility="private",
            mode="markdown",
            syntax="markdown",
        )
        public_target_slug, _ = _publish(
            alice,
            content="target for backlinks",
            title="Backlink Target",
            custom_slug="targetbacklink",
        )
        anon_target = anonymous.get(f"/{public_target_slug}")
        assert anon_target.status_code == 200
        assert "Private Backlink Source" not in anon_target.text
        owner_target = alice.get(f"/{public_target_slug}")
        assert owner_target.status_code == 200
        assert "Private Backlink Source" in owner_target.text

        # An expired source no longer appears in backlinks.
        expiring_source_slug, _ = _publish(
            alice,
            content="links to [[targetbacklink]]",
            title="Expiring Backlink Source",
            custom_slug="expiringsource",
            mode="markdown",
            syntax="markdown",
        )
        owner_target = alice.get(f"/{public_target_slug}")
        assert "Expiring Backlink Source" in owner_target.text
        set_expire_at(expiring_source_slug, past=True)
        owner_target_after = alice.get(f"/{public_target_slug}")
        assert owner_target_after.status_code == 200
        assert "Expiring Backlink Source" not in owner_target_after.text
    finally:
        alice.close()
        bob.close()
        anonymous.close()


def test_preview_resolves_wiki_links_with_same_access_policy_as_view(client):
    alice = new_client()
    bob = new_client()
    anonymous = new_client()
    try:
        register_user(alice, "previewalice")
        register_user(bob, "previewbob")
        _publish(alice, content="public target", title="Public Preview Target", custom_slug="pubtarget", visibility="public")
        _publish(alice, content="unlisted target", title="Unlisted Preview Target", custom_slug="unlistedtarget")
        _publish(
            alice,
            content="private secret body",
            title="Private Preview Title",
            custom_slug="privtarget2",
            visibility="private",
        )
        _publish(alice, content="expired target", title="Expired Preview Title", custom_slug="expiredtarget2")
        set_expire_at("expiredtarget2", past=True)

        content = (
            "[[pubtarget]] [[unlistedtarget|label]] "
            "[[privtarget2]] [[expiredtarget2]] [[missing-preview-target]]\n\n"
            "`[[pubtarget]]`\n\n"
            "```\n[[unlistedtarget]]\n```"
        )
        token = extract_csrf_token(anonymous.get("/").text)
        response = anonymous.post("/preview", data={"content": content, "csrf_token": token})
        assert response.status_code == 200
        body = response.text
        assert '<a class="wiki-link" href="/pubtarget">pubtarget</a>' in body
        assert '<a class="wiki-link" href="/unlistedtarget">label</a>' in body
        assert '<a class="wiki-link" href="/privtarget2"' not in body
        assert '<a class="wiki-link" href="/expiredtarget2"' not in body
        assert '<a class="wiki-link" href="/missing-preview-target"' not in body
        assert "Private Preview Title" not in body
        assert "Expired Preview Title" not in body
        assert "private secret body" not in body
        assert '<span class="wiki-link-broken" title="Paste not found">privtarget2</span>' in body
        assert '<span class="wiki-link-broken" title="Paste not found">expiredtarget2</span>' in body
        assert '<span class="wiki-link-broken" title="Paste not found">missing-preview-target</span>' in body
        assert "<code>[[pubtarget]]</code>" in body
        assert "[[unlistedtarget]]" in body

        token_alice = extract_csrf_token(alice.get("/").text)
        owner_preview = alice.post(
            "/preview",
            data={"content": "[[privtarget2]]", "csrf_token": token_alice},
        )
        assert owner_preview.status_code == 200
        assert '<a class="wiki-link" href="/privtarget2">privtarget2</a>' in owner_preview.text

        _, private_key = _publish(
            alice,
            content="keyed private body",
            title="Keyed Private Title",
            custom_slug="keyedpriv",
            visibility="private",
        )
        token_bob = extract_csrf_token(bob.get("/").text)
        keyed_preview = bob.post(
            "/preview",
            data={
                "content": "[[keyedpriv]] [[privtarget2]]",
                "key": private_key,
                "csrf_token": token_bob,
            },
        )
        assert keyed_preview.status_code == 200
        assert '<a class="wiki-link" href="/keyedpriv">keyedpriv</a>' in keyed_preview.text
        assert '<a class="wiki-link" href="/privtarget2"' not in keyed_preview.text
        assert "Keyed Private Title" not in keyed_preview.text
        assert "keyed private body" not in keyed_preview.text
    finally:
        alice.close()
        bob.close()
        anonymous.close()


def test_wiki_rendering_batches_missing_slug_lookups():
    content = " ".join(f"[[missing-{index:03d}]]" for index in range(80))
    html = render_markdown(content)
    statements: list[str] = []

    def before_cursor_execute(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().lower().startswith("select"):
            statements.append(statement)

    with SessionLocal() as session:
        event.listen(engine, "before_cursor_execute", before_cursor_execute)
        try:
            rendered = str(apply_wiki_links(html, session))
        finally:
            event.remove(engine, "before_cursor_execute", before_cursor_execute)
    assert len(statements) == 1
    assert rendered.count("wiki-link-broken") == 80


def test_wiki_links_inside_code_do_not_create_backlinks(client):
    target_slug, _ = _publish(client, content="target", title="Code Target", custom_slug="codetarget")
    source_slug, _ = _publish(
        client,
        content="```\n[[codetarget]]\n```\n`[[codetarget]]`",
        title="Code Only Source",
        custom_slug="codeonlysource",
        mode="markdown",
        syntax="markdown",
    )
    target = client.get(f"/{target_slug}")
    assert target.status_code == 200
    assert "Code Only Source" not in target.text
    with SessionLocal() as session:
        source = session.scalar(select(Paste).where(Paste.slug == source_slug))
        assert source is not None
        link_count = session.scalar(
            select(func.count(PasteLink.id)).where(PasteLink.source_paste_id == source.id)
        )
        assert link_count == 0

    real_source_slug, _ = _publish(
        client,
        content="Real link [[codetarget]]",
        title="Real Link Source",
        custom_slug="reallinksource",
        mode="markdown",
        syntax="markdown",
    )
    target_after = client.get(f"/{target_slug}")
    assert "Real Link Source" in target_after.text
    with SessionLocal() as session:
        source = session.scalar(select(Paste).where(Paste.slug == real_source_slug))
        link_count = session.scalar(
            select(func.count(PasteLink.id)).where(PasteLink.source_paste_id == source.id)
        )
        assert link_count == 1
    assert get_paste_row(target_slug) is not None
