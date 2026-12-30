from __future__ import annotations

import base64
import json

import pytest

from app.database import SessionLocal
from app.models import Paste
from tests.access_utils import (
    csrf_for,
    get_paste_row,
    new_client,
    register_user,
    set_expire_at,
    set_view_count,
)
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect


@pytest.fixture
def clients():
    created = []

    def _new(username: str | None = None):
        client = new_client()
        created.append(client)
        if username:
            register_user(client, username)
        return client

    yield _new
    for client in created:
        client.close()


def _publish(client, *, content: str, title: str = "", visibility: str = "unlisted", **overrides):
    response = publish_paste(
        client,
        content=content,
        title=title,
        visibility=visibility,
        **overrides,
    )
    return slug_from_success_redirect(response)


def _make_expired(client, *, content: str, title: str, visibility: str = "public", expires: str = "1h"):
    slug = _publish(client, content=content, title=title, visibility=visibility, expires=expires)
    row = get_paste_row(slug)
    assert row is not None
    set_expire_at(slug, past=True)
    return slug, row.edit_key


def test_public_paste_read_points_and_search(client, clients):
    owner = clients("alice")
    other = clients("bob")
    marker = "public-marker-content-41ac"
    slug = _publish(owner, content=marker, title="Public Doc", visibility="public", tags="#pub")

    anon_view = client.get(f"/{slug}")
    assert anon_view.status_code == 200
    assert marker in anon_view.text
    assert 'data-visibility="public"' in anon_view.text

    assert client.get(f"/raw/{slug}").text == marker
    assert client.get(f"/raw/{slug}/pdf").status_code == 200
    success = client.get(f"/success/{slug}")
    assert success.status_code == 200
    assert "Public Doc" in success.text

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert "Public Doc" in search.text
    assert slug in search.text

    assert "Public Doc" in owner.get("/account").text
    assert "Public Doc" not in other.get("/account").text

    row = get_paste_row(slug)
    key = row.edit_key
    assert client.get(f"/edit/{slug}").status_code == 403
    assert client.get(f"/edit/{slug}?key={key}").status_code == 200
    assert other.get(f"/revisions/{slug}").status_code == 403
    assert owner.get(f"/revisions/{slug}").status_code == 200
    assert client.get(f"/revisions/{slug}?key={key}").status_code == 200
    assert client.get(f"/revisions/{slug}/1?key={key}").status_code == 200
    assert client.get(f"/revisions/{slug}/1/compare?key={key}").status_code == 200

    export = owner.get("/account/export", params={"section": "all"}).json()
    assert any(
        item["slug"] == slug and item["visibility"] == "public"
        for item in export["sections"]["saved"]
    )


def test_unlisted_paste_direct_link_only(client, clients):
    owner = clients("alice")
    other = clients("bob")
    marker = "unlisted-marker-content-52bd"
    slug = _publish(owner, content=marker, title="Unlisted Doc", visibility="unlisted")

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert marker in view.text
    assert 'data-visibility="unlisted"' in view.text
    assert client.get(f"/raw/{slug}").text == marker
    assert client.get(f"/raw/{slug}/pdf").status_code == 200
    assert client.get(f"/success/{slug}").status_code == 200

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert slug not in search.text
    assert "Unlisted Doc" not in search.text
    assert "search-results" not in search.text

    assert "Unlisted Doc" in owner.get("/account").text
    assert "Unlisted Doc" not in other.get("/account").text
    assert other.get(f"/{slug}").status_code == 200


def test_private_paste_access_and_isolation(client, clients):
    owner = clients("alice")
    other = clients("bob")
    marker = "private-secret-content-63ce"
    slug = _publish(owner, content=marker, title="Private Secret", visibility="private", tags="#secret")
    row = get_paste_row(slug)
    key = row.edit_key

    for url in (f"/{slug}", f"/success/{slug}", f"/raw/{slug}", f"/raw/{slug}/pdf"):
        response = client.get(url)
        assert response.status_code in (403, 404), url
        assert marker not in response.text
        assert "Private Secret" not in response.text

    for url in (f"/{slug}", f"/success/{slug}", f"/raw/{slug}", f"/raw/{slug}/pdf"):
        response = other.get(url)
        assert response.status_code in (403, 404), url
        assert marker not in response.text
        assert "Private Secret" not in response.text

    assert "Private Secret" not in other.get("/account").text
    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert slug not in search.text
    assert "Private Secret" not in search.text

    owner_view = owner.get(f"/{slug}")
    assert owner_view.status_code == 200
    assert marker in owner_view.text
    assert 'data-visibility="private"' in owner_view.text
    assert owner.get(f"/raw/{slug}").text == marker
    assert owner.get(f"/raw/{slug}/pdf").status_code == 200
    assert owner.get(f"/success/{slug}").status_code == 200
    assert "Private Secret" in owner.get("/account").text

    export = owner.get("/account/export", params={"section": "all"}).json()
    assert any(
        item["slug"] == slug and item["visibility"] == "private"
        for item in export["sections"]["saved"]
    )

    anon_key_view = client.get(f"/{slug}", params={"key": key})
    assert anon_key_view.status_code == 200
    assert marker in anon_key_view.text
    assert f"/raw/{slug}?key={key}" in anon_key_view.text
    assert f"/raw/{slug}/pdf?key={key}" in anon_key_view.text
    assert f"/edit/{slug}?key={key}" in anon_key_view.text
    assert client.get(f"/raw/{slug}", params={"key": key}).text == marker
    assert client.get(f"/raw/{slug}/pdf", params={"key": key}).status_code == 200
    assert client.get(f"/success/{slug}", params={"key": key}).status_code == 200
    assert client.get(f"/edit/{slug}", params={"key": key}).status_code == 200
    assert client.get(f"/revisions/{slug}", params={"key": key}).status_code == 200
    assert client.get(f"/revisions/{slug}/1", params={"key": key}).status_code == 200

    wrong_key_view = client.get(f"/{slug}", params={"key": "wrong-key"})
    assert wrong_key_view.status_code == 403
    assert marker not in wrong_key_view.text
    assert client.get(f"/raw/{slug}", params={"key": "wrong-key"}).status_code == 403
    assert client.get(f"/raw/{slug}/pdf", params={"key": "wrong-key"}).status_code == 403
    assert client.get(f"/edit/{slug}", params={"key": "wrong-key"}).status_code == 403

    collab_edit = other.get(f"/edit/{slug}", params={"key": key})
    assert collab_edit.status_code == 200
    assert marker in collab_edit.text
    assert other.get(f"/{slug}").status_code == 200
    assert "Private Secret" in other.get("/account", params={"tab": "shared"}).text
    shared_export = other.get("/account/export", params={"section": "shared"}).json()
    assert any(item["slug"] == slug for item in shared_export["sections"]["shared"])


def test_encrypted_paste_excluded_from_search_and_ciphertext_preview(client, clients):
    owner = clients("alice")
    ciphertext = "ENCRYPTED_CIPHERTEXT_MARKER_9f2c"
    slug = _publish(
        owner,
        content=ciphertext,
        title="Encrypted Public",
        visibility="public",
        encrypted="true",
    )
    row = get_paste_row(slug)
    assert bool(row.is_encrypted) is True

    for query in (ciphertext, "Encrypted Public"):
        search = client.get("/search", params={"q": query})
        assert search.status_code == 200
        assert slug not in search.text
        assert "search-result" not in search.text

    account = owner.get("/account")
    assert account.status_code == 200
    assert "Encrypted content" in account.text
    assert ciphertext not in account.text

    account_search = owner.get("/account", params={"q": ciphertext})
    assert account_search.status_code == 200
    assert "Encrypted Public" not in account_search.text

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert "encrypted-content" in view.text


def test_anonymous_private_paste_creator_gets_keyed_links(client):
    response = publish_paste(client, content="anon private body", title="Anon Private", visibility="private")
    slug = slug_from_success_redirect(response)
    key = get_paste_row(slug).edit_key

    success = client.get(f"/success/{slug}", params={"key": key})
    assert success.status_code == 200
    assert f"/{slug}?key={key}" in success.text
    view = client.get(f"/{slug}", params={"key": key})
    assert view.status_code == 200
    assert "anon private body" in view.text
    assert f"/raw/{slug}?key={key}" in view.text
    assert f"/edit/{slug}?key={key}" in view.text

    assert client.get(f"/{slug}").status_code == 403
    assert client.get(f"/success/{slug}").status_code == 403
    assert client.get(f"/raw/{slug}").status_code == 403

    home = client.get("/")
    assert f'href="/{slug}?key={key}"' in home.text
    edit_page = client.get(f"/edit/{slug}", params={"key": key})
    assert f'href="/{slug}?key={key}"' in edit_page.text
    revisions_page = client.get(f"/revisions/{slug}", params={"key": key})
    assert f'href="/{slug}?key={key}"' in revisions_page.text
    snapshot = client.get(f"/revisions/{slug}/1", params={"key": key})
    assert f'href="/{slug}?key={key}"' in snapshot.text
    compare = client.get(f"/revisions/{slug}/1/compare", params={"key": key})
    assert f'href="/{slug}?key={key}"' in compare.text


def test_key_authorized_checklist_toggle_accepts_edit_key(client, clients):
    owner = clients("alice")
    marker = "key-toggle-task-marker-f2a3"
    slug = _publish(
        owner,
        content=f"- [ ] {marker}",
        title="Key Toggle Checklist",
        visibility="private",
        syntax="markdown",
        mode="markdown",
    )
    row = get_paste_row(slug)
    key = row.edit_key

    anon_csrf = csrf_for(client, "/")
    denied = client.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "csrf_token": anon_csrf},
        follow_redirects=False,
    )
    assert denied.status_code == 403
    assert marker in get_paste_row(slug).content

    view = client.get(f"/{slug}", params={"key": key})
    assert view.status_code == 200
    assert f'data-edit-key="{key}"' in view.text

    allowed = client.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "key": key, "csrf_token": anon_csrf},
        follow_redirects=False,
    )
    assert allowed.status_code == 200
    assert allowed.json() == {"checked": True}
    assert f"- [x] {marker}" in get_paste_row(slug).content


def test_private_encrypted_paste_requires_access(client, clients):
    owner = clients("alice")
    ciphertext = "PRIVATE_CIPHERTEXT_BLOB_77aa"
    slug = _publish(
        owner,
        content=ciphertext,
        title="Private Encrypted",
        visibility="private",
        encrypted="true",
    )
    row = get_paste_row(slug)
    anon = client.get(f"/{slug}")
    assert anon.status_code == 403
    assert ciphertext not in anon.text
    assert "Private Encrypted" not in anon.text
    assert client.get(f"/raw/{slug}").status_code == 403
    assert client.get(f"/success/{slug}").status_code == 403
    assert owner.get(f"/{slug}").status_code == 200
    assert client.get(f"/{slug}", params={"key": row.edit_key}).status_code == 200


def test_view_limited_excluded_from_public_search_and_expires(client, clients):
    owner = clients("alice")
    other = clients("bob")
    marker = "burn-limited-marker-7c1d"
    slug = _publish(
        owner,
        content=marker,
        title="Limited Public",
        visibility="public",
        expires="burn",
    )
    row = get_paste_row(slug)
    key = row.edit_key

    search_before = client.get("/search", params={"q": marker})
    assert search_before.status_code == 200
    assert slug not in search_before.text
    assert "Limited Public" not in search_before.text

    raw_before = client.get(f"/raw/{slug}")
    assert raw_before.status_code == 403
    assert marker not in raw_before.text
    assert client.get(f"/raw/{slug}/pdf").status_code == 403
    assert get_paste_row(slug).view_count == 0

    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert marker not in confirm.text
    assert "Limited Public" not in confirm.text
    assert f'action="/open/{slug}"' in confirm.text
    assert get_paste_row(slug).view_count == 0

    csrf = extract_csrf_token(confirm.text)
    opened = client.post(
        f"/open/{slug}",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    assert opened.status_code == 303
    assert opened.headers["location"] == f"/{slug}"

    first_view = client.get(f"/{slug}")
    assert first_view.status_code == 200
    assert marker in first_view.text
    assert get_paste_row(slug).view_count == 1

    assert client.get(f"/raw/{slug}").text == marker
    assert client.get(f"/raw/{slug}/pdf").status_code == 200
    assert get_paste_row(slug).view_count == 1

    expired_view = other.get(f"/{slug}")
    assert expired_view.status_code == 410
    assert marker not in expired_view.text
    assert "Limited Public" not in expired_view.text

    for url in (f"/raw/{slug}", f"/raw/{slug}/pdf", f"/success/{slug}", f"/edit/{slug}?key={key}", f"/revisions/{slug}?key={key}"):
        response = other.get(url)
        assert response.status_code in (404, 410), url
        assert marker not in response.text
        assert "Limited Public" not in response.text

    search_after = client.get("/search", params={"q": marker})
    assert search_after.status_code == 200
    assert slug not in search_after.text


@pytest.mark.parametrize(
    "path_template",
    [
        "/{slug}",
        "/raw/{slug}",
        "/raw/{slug}/pdf",
        "/success/{slug}",
        "/edit/{slug}?key={key}",
        "/revisions/{slug}?key={key}",
        "/revisions/{slug}/1?key={key}",
        "/revisions/{slug}/1/compare?key={key}",
    ],
)
def test_time_expired_paste_hidden_from_read_points(client, clients, path_template):
    owner = clients("alice")
    marker = "time-expired-secret-8e4f"
    slug, key = _make_expired(owner, content=marker, title="Expired Secret", visibility="public")
    path = path_template.format(slug=slug, key=key)
    response = client.get(path)
    assert response.status_code in (404, 410), path
    assert marker not in response.text
    assert "Expired Secret" not in response.text


def test_expired_paste_hidden_from_toggle_account_export_history_and_search(client, clients):
    owner = clients("alice")
    marker = "expired-everywhere-marker-91a2"
    title = "Expired Everywhere"
    slug, key = _make_expired(
        owner,
        content=f"- [ ] {marker}",
        title=title,
        visibility="public",
        expires="1h",
    )
    with SessionLocal() as session:
        paste = session.query(Paste).filter(Paste.slug == slug).one()
        paste.view_mode = "markdown"
        paste.syntax = "markdown"
        session.commit()

    csrf = csrf_for(owner, "/")
    toggle = owner.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "csrf_token": csrf},
        follow_redirects=False,
    )
    assert toggle.status_code in (404, 410)
    assert marker not in toggle.text

    # Recreate because toggle deleted the expired paste on access.
    slug, key = _make_expired(
        owner,
        content=marker,
        title=title,
        visibility="public",
        expires="1h",
    )

    account = owner.get("/account")
    assert account.status_code == 200
    assert title not in account.text
    assert marker not in account.text
    assert get_paste_row(slug) is not None

    export = owner.get("/account/export", params={"section": "all"})
    assert export.status_code == 200
    assert slug not in export.text
    assert title not in export.text
    assert marker not in export.text

    home = owner.get("/")
    assert home.status_code == 200
    assert title not in home.text
    assert marker not in home.text

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert slug not in search.text
    assert title not in search.text
    assert get_paste_row(slug) is None


def test_view_limited_expired_after_view_count_reached_hidden_everywhere(client, clients):
    owner = clients("alice")
    marker = "views-limit-expired-4f7b"
    slug = _publish(
        owner,
        content=marker,
        title="Views Expired",
        visibility="public",
        expires="views10",
    )
    row = get_paste_row(slug)
    key = row.edit_key
    set_view_count(slug, 10)

    assert client.get(f"/{slug}").status_code == 410
    assert client.get(f"/raw/{slug}").status_code == 404
    assert client.get(f"/raw/{slug}/pdf").status_code == 404
    assert client.get(f"/success/{slug}").status_code in (404, 410)
    assert client.get(f"/edit/{slug}?key={key}").status_code in (404, 410)
    assert "Views Expired" not in client.get(f"/{slug}").text


def test_toggle_requires_edit_rights_and_respects_visibility(client, clients):
    owner = clients("alice")
    other = clients("bob")
    marker = "toggle-task-marker-a1b2"
    slug = _publish(
        owner,
        content=f"- [ ] {marker}",
        title="Checklist",
        visibility="public",
        syntax="markdown",
        mode="markdown",
    )

    anon_csrf = csrf_for(client, "/")
    anon_toggle = client.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "csrf_token": anon_csrf},
        follow_redirects=False,
    )
    assert anon_toggle.status_code == 403

    other_csrf = csrf_for(other, "/")
    other_toggle = other.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "csrf_token": other_csrf},
        follow_redirects=False,
    )
    assert other_toggle.status_code == 403

    owner_csrf = csrf_for(owner, "/")
    owner_toggle = owner.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "csrf_token": owner_csrf},
        follow_redirects=False,
    )
    assert owner_toggle.status_code == 200
    assert owner_toggle.json() == {"checked": True}

    private_slug = _publish(
        owner,
        content=f"- [ ] {marker}",
        title="Private Checklist",
        visibility="private",
        syntax="markdown",
        mode="markdown",
    )
    private_toggle_anon = client.post(
        f"/toggle/{private_slug}",
        data={"task_index": 0, "csrf_token": anon_csrf},
        follow_redirects=False,
    )
    assert private_toggle_anon.status_code == 403
    assert marker in get_paste_row(private_slug).content


def test_public_search_restrictions_wildcards_empty_and_limit(client, clients):
    owner = clients("alice")
    marker = "search-scope-marker-c3d4"
    public_slug = _publish(owner, content=f"{marker} public", title="Public Result", visibility="public")
    unlisted_slug = _publish(owner, content=f"{marker} unlisted", title="Unlisted Result", visibility="unlisted")
    private_slug = _publish(owner, content=f"{marker} private", title="Private Result", visibility="private")
    encrypted_slug = _publish(
        owner,
        content=f"{marker} encrypted",
        title="Encrypted Result",
        visibility="public",
        encrypted="true",
    )
    limited_slug = _publish(
        owner,
        content=f"{marker} limited",
        title="Limited Result",
        visibility="public",
        expires="burn",
    )

    search = client.get("/search", params={"q": marker})
    assert search.status_code == 200
    assert public_slug in search.text
    for hidden_slug in (unlisted_slug, private_slug, encrypted_slug, limited_slug):
        assert hidden_slug not in search.text
    for hidden_title in ("Unlisted Result", "Private Result", "Encrypted Result", "Limited Result"):
        assert hidden_title not in search.text

    for query in ("", "   ", "%", "_", "!", "%%%", "__", "!%"):
        empty_search = client.get("/search", params={"q": query})
        assert empty_search.status_code == 200
        assert "search-result" not in empty_search.text

    long_query = "x" * 5000
    long_search = client.get("/search", params={"q": long_query})
    assert long_search.status_code == 200
    assert "search-result" not in long_search.text

    with SessionLocal() as session:
        for index in range(55):
            session.add(
                Paste(
                    slug=f"bulk-limit-{index:02d}",
                    title=f"Bulk {index}",
                    tags_json="[]",
                    content="bulk-limit-marker content",
                    syntax="text",
                    view_mode="code",
                    is_url=False,
                    is_encrypted=False,
                    visibility="public",
                    edit_key=f"bulk-key-{index:02d}",
                    view_count=0,
                )
            )
        session.commit()

    bulk_search = client.get("/search", params={"q": "bulk-limit-marker"})
    assert bulk_search.status_code == 200
    assert bulk_search.text.count('class="search-result"') == 50


def test_account_search_isolation_and_encrypted_preview(client, clients):
    alice = clients("alice")
    bob = clients("bob")
    marker = "account-isolation-marker-d5e6"
    private_slug = _publish(alice, content=f"{marker} private", title="Alice Private", visibility="private")
    unlisted_slug = _publish(alice, content=f"{marker} unlisted", title="Alice Unlisted", visibility="unlisted")
    _publish(alice, content=f"{marker} expired", title="Alice Expired", visibility="private", expires="1h")
    with SessionLocal() as session:
        expired = session.query(Paste).filter(Paste.title == "Alice Expired").one()
        expired_slug = expired.slug
    set_expire_at(expired_slug, past=True)

    alice_account = alice.get("/account", params={"q": marker})
    assert alice_account.status_code == 200
    assert "Alice Private" in alice_account.text
    assert "Alice Unlisted" in alice_account.text
    assert "Alice Expired" not in alice_account.text
    assert private_slug in alice_account.text

    bob_account = bob.get("/account", params={"q": marker})
    assert bob_account.status_code == 200
    assert "Alice Private" not in bob_account.text
    assert "Alice Unlisted" not in bob_account.text
    assert private_slug not in bob_account.text
    assert unlisted_slug not in bob_account.text

    bob_shared = bob.get("/account", params={"tab": "shared", "q": marker})
    assert "Alice Private" not in bob_shared.text

    private_row = get_paste_row(private_slug)
    bob.get(f"/edit/{private_slug}", params={"key": private_row.edit_key})
    bob_shared_after = bob.get("/account", params={"tab": "shared", "q": marker})
    assert "Alice Private" in bob_shared_after.text


def test_export_excludes_expired_and_import_restores_safe_visibility(client, clients):
    owner = clients("alice")
    public_slug = _publish(owner, content="export public", title="Export Public", visibility="public")
    private_slug = _publish(owner, content="export private", title="Export Private", visibility="private")
    expired_slug, _ = _make_expired(owner, content="export expired", title="Export Expired", visibility="public")

    export = owner.get("/account/export", params={"section": "all"})
    assert export.status_code == 200
    payload = export.json()
    by_slug = {item["slug"]: item for item in payload["sections"]["saved"]}
    assert by_slug[public_slug]["visibility"] == "public"
    assert by_slug[private_slug]["visibility"] == "private"
    assert expired_slug not in by_slug

    archive = {
        "app": "rivulet-bin",
        "version": 1,
        "sections": {
            "saved": [
                {"slug": "imp-public", "content": "imp public body", "visibility": "public"},
                {"slug": "imp-private", "content": "imp private body", "visibility": "private"},
                {"slug": "imp-missing", "content": "imp missing body"},
                {"slug": "imp-bogus", "content": "imp bogus body", "visibility": "world-readable"},
                {
                    "slug": "imp-encrypted",
                    "content": "IMP_CIPHERTEXT_MARKER",
                    "visibility": "public",
                    "is_encrypted": True,
                },
            ]
        },
    }
    token = csrf_for(owner, "/account?tab=settings")
    imported = owner.post(
        "/account/import",
        data={"section": "all", "csrf_token": token},
        files={"archive": ("archive.json", json.dumps(archive), "application/json")},
        follow_redirects=False,
    )
    assert imported.status_code == 303, imported.text

    assert get_paste_row("imp-public").visibility == "public"
    assert get_paste_row("imp-private").visibility == "private"
    assert get_paste_row("imp-missing").visibility == "unlisted"
    assert get_paste_row("imp-bogus").visibility == "unlisted"
    encrypted_row = get_paste_row("imp-encrypted")
    assert encrypted_row.visibility == "public"
    assert bool(encrypted_row.is_encrypted) is True

    search = client.get("/search", params={"q": "IMP_CIPHERTEXT_MARKER"})
    assert "imp-encrypted" not in search.text


def test_wiki_links_and_backlinks_respect_visibility_and_expiry(client, clients):
    alice = clients("alice")
    bob = clients("bob")
    public_target = _publish(alice, content="public target body", title="Public Target", visibility="public")
    unlisted_target = _publish(alice, content="unlisted target body", title="Unlisted Target", visibility="unlisted")
    private_target = _publish(alice, content="private target body", title="Private Target", visibility="private")
    expired_target, _ = _make_expired(alice, content="expired target body", title="Expired Target", visibility="public")

    source_body = (
        f"Links: [[{public_target}|Public Link]] "
        f"[[{unlisted_target}|Unlisted Link]] "
        f"[[{private_target}|Private Link]] "
        f"[[{expired_target}|Expired Link]]"
    )
    source_slug = _publish(
        alice,
        content=source_body,
        title="Wiki Source",
        visibility="public",
        syntax="markdown",
        mode="markdown",
    )

    anon_view = client.get(f"/{source_slug}")
    assert anon_view.status_code == 200
    assert f'href="/{public_target}"' in anon_view.text
    assert f'href="/{unlisted_target}"' in anon_view.text
    assert f'href="/{private_target}"' not in anon_view.text
    assert f'href="/{expired_target}"' not in anon_view.text
    assert "wiki-link-broken" in anon_view.text

    owner_view = alice.get(f"/{source_slug}")
    assert f'href="/{private_target}"' in owner_view.text

    # Backlinks: public target sees public source, but not private or expired sources.
    private_source = _publish(
        bob,
        content=f"private source links [[{public_target}|Public Target]]",
        title="Bob Private Source",
        visibility="private",
        syntax="markdown",
        mode="markdown",
    )
    expired_source, _ = _make_expired(
        bob,
        content=f"expired source links [[{public_target}|Public Target]]",
        title="Bob Expired Source",
        visibility="public",
        expires="1h",
    )
    target_view = client.get(f"/{public_target}")
    assert target_view.status_code == 200
    assert "Wiki Source" in target_view.text
    assert "Bob Private Source" not in target_view.text
    assert "Bob Expired Source" not in target_view.text
    assert f'href="/{private_source}"' not in target_view.text
    assert f'href="/{expired_source}"' not in target_view.text

    bob_target_view = bob.get(f"/{public_target}")
    assert "Bob Private Source" in bob_target_view.text
    assert "Bob Expired Source" not in bob_target_view.text


def test_history_cookie_hides_expired_and_inaccessible_private_pastes(client, clients):
    alice = clients("alice")
    bob = clients("bob")
    private_slug = _publish(alice, content="history private body", title="History Private", visibility="private")
    private_row = get_paste_row(private_slug)
    expired_slug, expired_key = _make_expired(
        alice,
        content="history expired body",
        title="History Expired",
        visibility="public",
        expires="1h",
    )

    alice_home = alice.get("/")
    assert "History Private" in alice_home.text
    assert "History Expired" not in alice_home.text

    def history_cookie(entries):
        encoded = base64.urlsafe_b64encode(json.dumps(entries).encode("utf-8")).decode("utf-8").rstrip("=")
        return encoded

    bob.cookies.set("rivulet_history", history_cookie([{"slug": private_slug, "key": "wrong-key"}]))
    bob_home = bob.get("/")
    assert "History Private" not in bob_home.text

    bob.cookies.set(
        "rivulet_history",
        history_cookie([{"slug": private_slug, "key": private_row.edit_key}]),
    )
    bob_home_with_key = bob.get("/")
    assert "History Private" in bob_home_with_key.text
    assert f'href="/{private_slug}?key={private_row.edit_key}"' in bob_home_with_key.text

    bob.cookies.set(
        "rivulet_history",
        history_cookie([{"slug": expired_slug, "key": expired_key}]),
    )
    bob_home_expired = bob.get("/")
    assert "History Expired" not in bob_home_expired.text
