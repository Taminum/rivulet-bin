from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone

import pytest

from app.config import get_settings
from app.database import SessionLocal
from app.models import Paste
from app.services import (
    REVEAL_GRANT_TTL_SECONDS,
    _issue_reveal_token,
    _reveal_cookie_name,
    _verify_reveal_token,
)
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

    def _new():
        client = new_client()
        created.append(client)
        return client

    yield _new
    for client in created:
        client.close()


def _publish(client, *, content="burn marker content", title="", visibility="unlisted", **overrides):
    response = publish_paste(
        client,
        content=content,
        title=title,
        visibility=visibility,
        **overrides,
    )
    return slug_from_success_redirect(response)


def _confirm_and_open(client, slug, *, key=None):
    params = {"key": key} if key else None
    confirm = client.get(f"/{slug}", params=params)
    assert confirm.status_code == 200, confirm.text
    data = {"csrf_token": extract_csrf_token(confirm.text)}
    if key:
        data["key"] = key
    opened = client.post(f"/open/{slug}", data=data, follow_redirects=False)
    return opened, confirm


def test_burn_confirm_page_does_not_reveal_or_consume(client):
    marker = "burn-confirm-secret-1a2b"
    title = "Burn Confirm Title"
    slug = _publish(client, content=marker, title=title, expires="burn")

    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert marker not in confirm.text
    assert title not in confirm.text
    assert "og:" not in confirm.text
    assert f'action="/open/{slug}"' in confirm.text
    assert 'name="csrf_token"' in confirm.text
    assert "no-store" in confirm.headers.get("cache-control", "")
    assert confirm.headers.get("x-robots-tag") == "noindex, nofollow"
    assert get_paste_row(slug).view_count == 0

    head = client.head(f"/{slug}")
    assert head.status_code in (200, 405)
    assert marker not in head.text
    assert get_paste_row(slug).view_count == 0

    preview = client.get(
        f"/{slug}",
        headers={"user-agent": "TelegramBot (like TwitterBot)"},
    )
    assert preview.status_code == 200
    assert marker not in preview.text
    assert title not in preview.text
    assert get_paste_row(slug).view_count == 0

    raw = client.get(f"/raw/{slug}")
    assert raw.status_code == 403
    assert marker not in raw.text
    assert client.get(f"/raw/{slug}/pdf").status_code == 403
    assert get_paste_row(slug).view_count == 0


def test_burn_open_consumes_once_and_grants_reading_session(client, clients):
    marker = "burn-open-secret-3c4d"
    title = "Burn Open Title"
    slug = _publish(client, content=marker, title=title, expires="burn")
    row = get_paste_row(slug)

    confirm = client.get(f"/{slug}")
    csrf = extract_csrf_token(confirm.text)
    missing_csrf = client.post(f"/open/{slug}", data={}, follow_redirects=False)
    assert missing_csrf.status_code == 403
    wrong_csrf = client.post(f"/open/{slug}", data={"csrf_token": "wrong"}, follow_redirects=False)
    assert wrong_csrf.status_code == 403
    assert get_paste_row(slug).view_count == 0

    opened = client.post(f"/open/{slug}", data={"csrf_token": csrf}, follow_redirects=False)
    assert opened.status_code == 303
    assert opened.headers["location"] == f"/{slug}"
    assert "no-store" in opened.headers.get("cache-control", "")
    set_cookie = opened.headers.get("set-cookie", "").lower()
    assert "httponly" in set_cookie
    assert "samesite=lax" in set_cookie
    assert client.cookies.get(_reveal_cookie_name(row))
    assert get_paste_row(slug).view_count == 1

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert marker in view.text
    assert title in view.text
    assert "no-store" in view.headers.get("cache-control", "")
    assert view.headers.get("x-robots-tag") == "noindex, nofollow"
    assert get_paste_row(slug).view_count == 1

    raw = client.get(f"/raw/{slug}")
    assert raw.status_code == 200
    assert raw.text == marker
    assert "no-store" in raw.headers.get("cache-control", "")
    assert client.get(f"/raw/{slug}/pdf").status_code == 200
    assert get_paste_row(slug).view_count == 1

    repeat_open = client.post(f"/open/{slug}", data={"csrf_token": csrf}, follow_redirects=False)
    assert repeat_open.status_code == 303
    assert get_paste_row(slug).view_count == 1

    other = clients()
    other_view = other.get(f"/{slug}")
    assert other_view.status_code == 410
    assert marker not in other_view.text
    assert title not in other_view.text
    assert "no-store" in other_view.headers.get("cache-control", "")
    assert other_view.headers.get("x-robots-tag") == "noindex, nofollow"
    assert other.get(f"/raw/{slug}").status_code == 404
    assert other.get(f"/raw/{slug}/pdf").status_code == 404

    other_csrf = extract_csrf_token(other.get("/").text)
    other_open = other.post(f"/open/{slug}", data={"csrf_token": other_csrf}, follow_redirects=False)
    assert other_open.status_code == 410
    assert marker not in other_open.text
    assert get_paste_row(slug).view_count == 1
    assert get_paste_row(slug) is not None

    with SessionLocal() as session:
        row = session.query(Paste).filter_by(slug=slug).one()
        row.last_viewed_at = datetime.now(timezone.utc) - timedelta(
            seconds=REVEAL_GRANT_TTL_SECONDS + 5
        )
        session.commit()

    expired = other.get(f"/{slug}")
    assert expired.status_code == 410
    assert get_paste_row(slug) is None


def test_reveal_grant_expires_and_tampering_rejected(client):
    settings = get_settings()
    marker = "grant-tamper-secret-5e6f"
    slug = _publish(client, content=marker, expires="burn")
    row = get_paste_row(slug)
    assert row is not None

    expired_token, _ = _issue_reveal_token(
        row,
        settings,
        now=datetime.now(timezone.utc) - timedelta(seconds=REVEAL_GRANT_TTL_SECONDS + 10),
    )
    assert not _verify_reveal_token(row, expired_token, settings)
    client.cookies.set(_reveal_cookie_name(row), expired_token, path="/")
    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert marker not in confirm.text

    valid_token, _ = _issue_reveal_token(row, settings)
    assert _verify_reveal_token(row, valid_token, settings)
    tampered = valid_token[:-1] + ("0" if valid_token[-1] != "0" else "1")
    assert not _verify_reveal_token(row, tampered, settings)
    client.cookies.set(_reveal_cookie_name(row), tampered, path="/")

    opened, _ = _confirm_and_open(client, slug)
    assert opened.status_code == 303
    assert get_paste_row(slug).view_count == 1

    assert client.get(f"/{slug}").status_code == 410
    assert client.get(f"/raw/{slug}").status_code == 404
    assert marker not in client.get(f"/{slug}").text


def test_reveal_grant_is_bound_to_paste(client):
    settings = get_settings()
    first = _publish(client, content="first paste marker", custom_slug="grant-paste-one", expires="burn")
    second = _publish(client, content="second paste marker", custom_slug="grant-paste-two", expires="burn")
    first_row = get_paste_row(first)
    second_row = get_paste_row(second)
    assert first_row is not None and second_row is not None

    foreign_token, _ = _issue_reveal_token(first_row, settings)
    assert not _verify_reveal_token(second_row, foreign_token, settings)

    client.cookies.set(_reveal_cookie_name(second_row), foreign_token, path="/")
    confirm = client.get(f"/{second}")
    assert confirm.status_code == 200
    assert "second paste marker" not in confirm.text


def test_views_limit_consumes_per_reveal_and_grant_does_not_consume(client, clients):
    marker = "views-limit-secret-7a8b"
    slug = _publish(client, content=marker, expires="views10")
    first = client

    confirm = first.get(f"/{slug}")
    assert confirm.status_code == 200
    assert marker not in confirm.text
    assert "10 more times" in confirm.text
    opened, _ = _confirm_and_open(first, slug)
    assert opened.status_code == 303
    assert get_paste_row(slug).view_count == 1
    assert marker in first.get(f"/{slug}").text
    assert first.get(f"/raw/{slug}").text == marker
    assert get_paste_row(slug).view_count == 1
    repeat = first.post(
        f"/open/{slug}",
        data={"csrf_token": extract_csrf_token(first.get("/").text)},
        follow_redirects=False,
    )
    assert repeat.status_code == 303
    assert get_paste_row(slug).view_count == 1

    second = clients()
    second_confirm = second.get(f"/{slug}")
    assert second_confirm.status_code == 200
    assert marker not in second_confirm.text
    assert "9 more times" in second_confirm.text
    opened_second, _ = _confirm_and_open(second, slug)
    assert opened_second.status_code == 303
    assert get_paste_row(slug).view_count == 2
    assert marker in second.get(f"/{slug}").text
    assert second.get(f"/raw/{slug}").text == marker
    assert get_paste_row(slug).view_count == 2

    set_view_count(slug, 9)
    third = clients()
    third_confirm = third.get(f"/{slug}")
    assert third_confirm.status_code == 200
    assert marker not in third_confirm.text
    opened_third, _ = _confirm_and_open(third, slug)
    assert opened_third.status_code == 303
    assert get_paste_row(slug).view_count == 10
    assert marker in third.get(f"/{slug}").text
    assert third.get(f"/raw/{slug}").text == marker
    assert get_paste_row(slug).view_count == 10

    fourth = clients()
    expired = fourth.get(f"/{slug}")
    assert expired.status_code == 410
    assert marker not in expired.text
    assert fourth.get(f"/raw/{slug}").status_code == 404


def test_private_limited_requires_key_and_grant(client, clients):
    marker = "private-burn-secret-9c0d"
    title = "Private Burn Title"
    slug = _publish(client, content=marker, title=title, visibility="private", expires="burn")
    row = get_paste_row(slug)
    assert row is not None
    key = row.edit_key

    visitor = clients()
    denied = visitor.get(f"/{slug}")
    assert denied.status_code == 403
    assert marker not in denied.text
    assert title not in denied.text
    assert visitor.get(f"/raw/{slug}").status_code == 403
    assert visitor.get(f"/raw/{slug}", params={"key": key}).status_code == 403
    assert get_paste_row(slug).view_count == 0

    confirm = visitor.get(f"/{slug}", params={"key": key})
    assert confirm.status_code == 200
    assert marker not in confirm.text
    assert title not in confirm.text
    assert f'name="key" value="{key}"' in confirm.text
    csrf = extract_csrf_token(confirm.text)

    no_key_open = visitor.post(f"/open/{slug}", data={"csrf_token": csrf}, follow_redirects=False)
    assert no_key_open.status_code == 403
    assert get_paste_row(slug).view_count == 0

    opened = visitor.post(
        f"/open/{slug}",
        data={"csrf_token": csrf, "key": key},
        follow_redirects=False,
    )
    assert opened.status_code == 303
    assert opened.headers["location"] == f"/{slug}?key={key}"
    assert get_paste_row(slug).view_count == 1

    view = visitor.get(f"/{slug}", params={"key": key})
    assert view.status_code == 200
    assert marker in view.text
    assert visitor.get(f"/raw/{slug}", params={"key": key}).text == marker
    assert visitor.get(f"/raw/{slug}/pdf", params={"key": key}).status_code == 200
    assert get_paste_row(slug).view_count == 1

    other = clients()
    other_view = other.get(f"/{slug}", params={"key": key})
    assert other_view.status_code == 410
    assert marker not in other_view.text
    other_no_key = other.get(f"/{slug}")
    assert other_no_key.status_code in (403, 410)
    assert marker not in other_no_key.text
    assert other.get(f"/raw/{slug}").status_code in (403, 404)


def test_encrypted_limited_does_not_leak_ciphertext_on_confirm(client, clients):
    ciphertext = base64.b64encode(b"encrypted-burn-secret-11ee").decode("ascii")
    title = "Encrypted Burn Title"
    slug = _publish(
        client,
        content=ciphertext,
        title=title,
        encrypted="true",
        expires="burn",
    )

    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert ciphertext not in confirm.text
    assert title not in confirm.text
    assert "og:" not in confirm.text
    assert get_paste_row(slug).view_count == 0

    opened, _ = _confirm_and_open(client, slug)
    assert opened.status_code == 303
    assert get_paste_row(slug).view_count == 1

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert ciphertext in view.text
    assert "data-encrypted-view" in view.text
    assert client.get(f"/raw/{slug}").text == ciphertext
    assert client.get(f"/raw/{slug}/pdf").status_code == 200
    assert get_paste_row(slug).view_count == 1

    other = clients()
    expired = other.get(f"/{slug}")
    assert expired.status_code == 410
    assert ciphertext not in expired.text
    assert other.get(f"/raw/{slug}").status_code == 404


def test_limited_short_link_confirm_then_redirect(client, clients):
    target = "https://example.com/limited-target-5a6b"
    title = "Limited Link Title"
    slug = _publish(
        client,
        content=target,
        title=title,
        mode="link",
        syntax="text",
        expires="burn",
    )

    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert target not in confirm.text
    assert title not in confirm.text
    assert f'action="/open/{slug}"' in confirm.text
    assert get_paste_row(slug).view_count == 0

    raw_before = client.get(f"/raw/{slug}")
    assert raw_before.status_code == 403
    assert target not in raw_before.text
    assert get_paste_row(slug).view_count == 0

    opened, _ = _confirm_and_open(client, slug)
    assert opened.status_code == 303
    assert get_paste_row(slug).view_count == 1

    redirect = client.get(f"/{slug}", follow_redirects=False)
    assert redirect.status_code == 307
    assert redirect.headers["location"] == target
    assert get_paste_row(slug).view_count == 1
    assert client.get(f"/raw/{slug}").text == target

    other = clients()
    expired = other.get(f"/{slug}")
    assert expired.status_code == 410
    assert target not in expired.text
    assert title not in expired.text
    assert other.get(f"/raw/{slug}").status_code == 404


def test_time_expired_open_returns_gone_without_consume(client):
    marker = "time-expired-open-secret-12ff"
    slug = _publish(client, content=marker, expires="1h")
    set_expire_at(slug, past=True)
    csrf = extract_csrf_token(client.get("/").text)
    opened = client.post(f"/open/{slug}", data={"csrf_token": csrf}, follow_redirects=False)
    assert opened.status_code == 410
    assert marker not in opened.text
    assert get_paste_row(slug) is None


def test_unlimited_paste_skips_confirmation_and_raw_stays_available(client):
    marker = "unlimited-paste-secret-13aa"
    slug = _publish(client, content=marker)

    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert marker in view.text
    assert f'action="/open/{slug}"' not in view.text
    assert get_paste_row(slug).view_count == 1

    raw = client.get(f"/raw/{slug}")
    assert raw.status_code == 200
    assert raw.text == marker
    assert client.get(f"/raw/{slug}/pdf").status_code == 200
    assert get_paste_row(slug).view_count == 1


def test_limited_success_page_hides_title_without_edit_access(client, clients):
    marker = "limited-success-marker-15cc"
    title = "Limited Success Title"
    response = publish_paste(client, content=marker, title=title, expires="burn")
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    key = row.edit_key

    visitor = clients()
    denied = visitor.get(f"/success/{slug}")
    assert denied.status_code == 403
    assert title not in denied.text
    assert marker not in denied.text
    assert get_paste_row(slug).view_count == 0

    allowed = visitor.get(f"/success/{slug}", params={"key": key})
    assert allowed.status_code == 200
    assert title in allowed.text
    assert get_paste_row(slug).view_count == 0


def test_reveal_grant_invalid_after_paste_id_reuse(client, clients):
    settings = get_settings()
    marker_one = "id-reuse-first-burn-16dd"
    response = publish_paste(client, content=marker_one, expires="burn")
    slug_one = slug_from_success_redirect(response)
    row_one = get_paste_row(slug_one)
    assert row_one is not None
    first_id = row_one.id
    first_key = row_one.edit_key
    opened, _ = _confirm_and_open(client, slug_one)
    assert opened.status_code == 303
    old_token = client.cookies.get(_reveal_cookie_name(row_one))
    assert old_token

    csrf = extract_csrf_token(client.get("/").text)
    deleted = client.post(
        f"/edit/{slug_one}/delete",
        data={"key": first_key, "csrf_token": csrf},
        follow_redirects=False,
    )
    assert deleted.status_code == 303
    assert get_paste_row(slug_one) is None

    marker_two = "id-reuse-second-private-27ee"
    title_two = "Replacement Private Title"
    response_two = publish_paste(
        client,
        content=marker_two,
        title=title_two,
        visibility="private",
        expires="burn",
    )
    slug_two = slug_from_success_redirect(response_two)
    row_two = get_paste_row(slug_two)
    assert row_two is not None
    if row_two.id == first_id:
        assert not _verify_reveal_token(row_two, old_token, settings)
    else:
        # PostgreSQL sequences never reuse ids; exercise the same id+edit_key binding directly.
        reuse_candidate = Paste(id=first_id, edit_key=row_two.edit_key)
        assert not _verify_reveal_token(reuse_candidate, old_token, settings)
        assert not _verify_reveal_token(row_two, old_token, settings)
    assert row_two.edit_key != first_key

    denied = client.get(f"/{slug_two}")
    assert denied.status_code == 403
    assert marker_two not in denied.text
    assert title_two not in denied.text
    raw_denied = client.get(f"/raw/{slug_two}")
    assert raw_denied.status_code == 403
    assert marker_two not in raw_denied.text
    assert get_paste_row(slug_two).view_count == 0


def test_encrypted_confirm_preserves_fragment_client_side(client):
    ciphertext = base64.b64encode(b"encrypted-fragment-secret-19aa").decode("ascii")
    slug = _publish(
        client,
        content=ciphertext,
        encrypted="true",
        expires="burn",
        title="Encrypted Fragment Title",
    )
    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert "data-reveal-form" in confirm.text
    assert f'data-reveal-slug="{slug}"' in confirm.text
    assert ciphertext not in confirm.text

    script = client.get("/static/app.js")
    assert script.status_code == 200
    assert "rivulet-reveal-key" in script.text
    assert "data-reveal-form" in script.text
    assert "takeStoredRevealKey" in script.text


def test_static_prefixed_custom_slug_still_gets_no_store(client):
    marker = "static-prefix-marker-18ff"
    slug = _publish(
        client,
        content=marker,
        custom_slug="static-prefix-slug",
        expires="burn",
    )
    assert slug == "static-prefix-slug"

    confirm = client.get(f"/{slug}")
    assert confirm.status_code == 200
    assert "no-store" in confirm.headers.get("cache-control", "")
    assert "no-cache" in confirm.headers.get("pragma", "")

    opened, _ = _confirm_and_open(client, slug)
    assert opened.status_code == 303
    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert marker in view.text
    assert "no-store" in view.headers.get("cache-control", "")

    static = client.get("/static/styles.css")
    assert static.status_code == 200
    assert "no-store" not in static.headers.get("cache-control", "")


def test_account_tag_cleanup_preserves_active_reveal_session(client, clients):
    owner = clients()
    assert register_user(owner, "tagowner") == owner
    marker = "tag-grace-marker-20aa"
    slug = "tag-grace-slug"
    response = publish_paste(
        owner,
        content=marker,
        custom_slug=slug,
        expires="burn",
    )
    assert slug_from_success_redirect(response) == slug
    row = get_paste_row(slug)
    assert row is not None
    assert row.owner_id is not None

    reader = clients()
    opened, _ = _confirm_and_open(reader, slug)
    assert opened.status_code == 303
    assert get_paste_row(slug).view_count == 1

    csrf = csrf_for(owner, "/account")
    expired_tag_update = owner.post(
        f"/account/tags/{slug}",
        data={"tags": "#later", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert expired_tag_update.status_code == 404
    assert get_paste_row(slug) is not None
    reader_view = reader.get(f"/{slug}")
    assert reader_view.status_code == 200
    assert marker in reader_view.text
    assert reader.get(f"/raw/{slug}").text == marker

    with SessionLocal() as session:
        paste = session.query(Paste).filter_by(slug=slug).one()
        paste.last_viewed_at = datetime.now(timezone.utc) - timedelta(
            seconds=REVEAL_GRANT_TTL_SECONDS + 5
        )
        session.commit()

    expired_after_grace = owner.post(
        f"/account/tags/{slug}",
        data={"tags": "#later", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert expired_after_grace.status_code == 404
    assert get_paste_row(slug) is None


def test_no_store_headers_on_sensitive_responses_and_static_stays_cacheable(client):
    marker = "no-store-marker-14bb"
    slug = _publish(client, content=marker, visibility="public")
    row = get_paste_row(slug)
    assert row is not None
    key = row.edit_key

    responses = [
        client.get(f"/{slug}"),
        client.get(f"/raw/{slug}"),
        client.get(f"/raw/{slug}/pdf"),
        client.get(f"/edit/{slug}", params={"key": key}),
        client.get(f"/revisions/{slug}", params={"key": key}),
        client.get(f"/success/{slug}", params={"key": key}),
        client.get("/"),
        client.get("/search"),
    ]
    for response in responses:
        assert response.status_code == 200
        assert "no-store" in response.headers.get("cache-control", ""), response.request.url

    static = client.get("/static/styles.css")
    assert static.status_code == 200
    assert "no-store" not in static.headers.get("cache-control", "")
