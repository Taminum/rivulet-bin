from __future__ import annotations

from sqlalchemy import create_engine, inspect, text

from app.access import (
    DEFAULT_VISIBILITY,
    VISIBILITY_PRIVATE,
    VISIBILITY_PUBLIC,
    VISIBILITY_UNLISTED,
    normalize_visibility,
)
from app.i18n import translate
from tests.access_utils import csrf_for, get_paste_row, new_client, register_user
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect
from tests.migration_helpers import upgrade_database


def test_publish_defaults_to_unlisted_when_field_omitted():
    client = new_client()
    page = client.get("/")
    token = extract_csrf_token(page.text)
    assert 'name="visibility"' in page.text
    assert "Unlisted (link only)" in page.text

    response = client.post(
        "/publish",
        data={
            "title": "Default visibility",
            "tags": "",
            "content": "default visibility body",
            "custom_slug": "",
            "syntax": "text",
            "mode": "code",
            "expires": "never",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert row.visibility == VISIBILITY_UNLISTED
    assert DEFAULT_VISIBILITY == VISIBILITY_UNLISTED


def test_publish_all_visibility_modes_and_view_indicator():
    client = new_client()
    register_user(client, "alice")
    for visibility, label in (
        ("unlisted", "Unlisted (link only)"),
        ("public", "Public (searchable)"),
        ("private", "Private (owner only)"),
    ):
        response = publish_paste(
            client,
            content=f"{visibility} body",
            title=f"{visibility} title",
            visibility=visibility,
        )
        slug = slug_from_success_redirect(response)
        row = get_paste_row(slug)
        assert row is not None
        assert row.visibility == visibility

        view = client.get(f"/{slug}")
        assert view.status_code == 200
        assert f'data-visibility="{visibility}"' in view.text
        assert label in view.text

    response = publish_paste(client, content="expiring body", visibility="public", expires="1h")
    slug = slug_from_success_redirect(response)
    view = client.get(f"/{slug}")
    assert "Expires" in view.text


def test_invalid_visibility_values_are_safe():
    client = new_client()
    register_user(client, "alice")
    response = publish_paste(client, content="invalid visibility", visibility="secret-public")
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert row.visibility == VISIBILITY_UNLISTED

    key = row.edit_key
    token = csrf_for(client, f"/edit/{slug}?key={key}")
    edit = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "updated",
            "tags": "",
            "content": "updated body",
            "custom_slug": slug,
            "syntax": "text",
            "mode": "code",
            "visibility": "public",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edit.status_code == 303
    assert get_paste_row(slug).visibility == VISIBILITY_PUBLIC

    token = csrf_for(client, f"/edit/{slug}?key={key}")
    edit = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "updated",
            "tags": "",
            "content": "updated body",
            "custom_slug": slug,
            "syntax": "text",
            "mode": "code",
            "visibility": "not-a-mode",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edit.status_code == 303
    assert get_paste_row(slug).visibility == VISIBILITY_PUBLIC

    token = csrf_for(client, f"/edit/{slug}?key={key}")
    edit = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "updated again",
            "tags": "",
            "content": "updated body",
            "custom_slug": slug,
            "syntax": "text",
            "mode": "code",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert edit.status_code == 303
    assert get_paste_row(slug).visibility == VISIBILITY_PUBLIC


def test_edit_form_shows_current_visibility():
    client = new_client()
    register_user(client, "alice")
    response = publish_paste(client, content="private form", visibility="private")
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    page = client.get(f"/edit/{slug}?key={row.edit_key}")
    assert page.status_code == 200
    assert 'name="visibility"' in page.text
    assert 'value="private"' in page.text


def test_legacy_schema_migration_sets_unlisted(tmp_path):
    db_path = tmp_path / "legacy.db"
    url = f"sqlite:///{db_path.as_posix()}"
    legacy_engine = create_engine(url)
    with legacy_engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE users ("
                "id INTEGER PRIMARY KEY, username VARCHAR(32) UNIQUE, "
                "password_hash VARCHAR(255), created_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE pastes ("
                "id INTEGER PRIMARY KEY, slug VARCHAR(64) UNIQUE, title VARCHAR(120), "
                "content TEXT, syntax VARCHAR(40), view_mode VARCHAR(20), "
                "is_url BOOLEAN, edit_key VARCHAR(64), view_count INTEGER, "
                "last_viewed_at DATETIME, created_at DATETIME, updated_at DATETIME)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO users (id, username, password_hash) "
                "VALUES (1, 'legacy', 'hash')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO pastes (id, slug, title, content, syntax, view_mode, "
                "is_url, edit_key, view_count) VALUES "
                "(1, 'legacy-slug', 'Legacy title', 'legacy secret', 'text', 'code', "
                "0, 'legacy-key', 0)"
            )
        )
    legacy_engine.dispose()

    upgrade_database(url, "head")
    legacy_engine = create_engine(url)

    columns = {column["name"] for column in inspect(legacy_engine).get_columns("pastes")}
    assert "visibility" in columns
    with legacy_engine.connect() as connection:
        row = connection.execute(
            text("SELECT visibility, is_encrypted, tags_json FROM pastes WHERE slug = 'legacy-slug'")
        ).one()
    assert row.visibility == "unlisted"
    assert row.is_encrypted in (0, False)
    assert row.tags_json == "[]"
    legacy_engine.dispose()

    upgrade_database(url, "head")
    legacy_engine = create_engine(url)
    with legacy_engine.connect() as connection:
        row = connection.execute(
            text("SELECT visibility FROM pastes WHERE slug = 'legacy-slug'")
        ).one()
        count = connection.execute(text("SELECT COUNT(*) FROM pastes")).scalar_one()
    assert row.visibility == "unlisted"
    assert count == 1
    legacy_engine.dispose()


def test_visibility_ui_is_localized_in_russian():
    client = new_client()
    client.cookies.set("rivulet_lang", "ru")
    home = client.get("/")
    assert home.status_code == 200
    assert "Видимость" in home.text
    assert "Скрытый (только по ссылке)" in home.text
    response = publish_paste(client, content="ru view body", title="RU Doc", visibility="public")
    slug = slug_from_success_redirect(response)
    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert "Публичный (в поиске)" in view.text


def test_normalize_visibility_helpers():
    assert normalize_visibility(None) == VISIBILITY_UNLISTED
    assert normalize_visibility(" PUBLIC ") == VISIBILITY_PUBLIC
    assert normalize_visibility("private") == VISIBILITY_PRIVATE
    assert normalize_visibility("bogus", fallback="private") == VISIBILITY_PRIVATE
    assert normalize_visibility("bogus", fallback="bogus") == VISIBILITY_UNLISTED


def test_visibility_i18n_keys_exist_in_both_languages():
    keys = [
        "home.field_visibility",
        "visibility.unlisted",
        "visibility.public",
        "visibility.private",
        "visibility.hint",
        "visibility.unlisted_hint",
        "visibility.public_hint",
        "visibility.private_hint",
        "access.private_eyebrow",
        "access.private_title",
        "access.private_message",
        "account.encrypted_preview",
        "expired.reason_time_generic",
        "search.title",
        "search.placeholder",
        "search.button",
        "search.result_count",
        "search.views",
        "search.no_results",
        "search.public_only",
        "common.new_paste",
        "edit.shared_notice",
    ]
    for language in ("en", "ru"):
        for key in keys:
            assert translate(language, key) != key, (language, key)
