from __future__ import annotations

import re
from pathlib import Path

from app.i18n import TRANSLATIONS, client_messages, translate
from tests.access_utils import csrf_for, register_user
from tests.helpers import publish_paste, slug_from_success_redirect

APP_DIR = Path(__file__).resolve().parent.parent / "app"
TEMPLATES_DIR = APP_DIR / "templates"
PLACEHOLDER_RE = re.compile(r"\{(\w+)\}")
DYNAMIC_KEY_PREFIXES = ("visibility.", "theme.", "mode.", "language.")


def _template_keys() -> dict[str, set[str]]:
    keys: dict[str, set[str]] = {}
    for path in sorted(TEMPLATES_DIR.glob("*.html")):
        text = path.read_text(encoding="utf-8")
        found = {
            match.group(2)
            for match in re.finditer(r"\bt\(\s*(['\"])([^'\"]+)\1", text)
            if not match.group(2).endswith(".")
        }
        keys[path.name] = found
    return keys


def _python_keys() -> set[str]:
    keys: set[str] = set()
    for path in sorted(APP_DIR.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        keys.update(re.findall(r"translate\([^,\n]+,\s*['\"]([a-z][a-z0-9_]*\.[a-z0-9_.]+)['\"]", text))
        keys.update(re.findall(r"\btr\(\s*['\"]([a-z][a-z0-9_]*\.[a-z0-9_.]+)['\"]", text))
        keys.update(re.findall(r"(?:title_key|message_key)\s*=\s*['\"]([a-z][a-z0-9_]*\.[a-z0-9_.]+)['\"]", text))
    return keys


def test_en_ru_key_parity_and_placeholders():
    en = TRANSLATIONS["en"]
    ru = TRANSLATIONS["ru"]
    assert set(en) == set(ru)
    for key in sorted(en):
        assert en[key].strip(), key
        assert ru[key].strip(), key
        assert set(PLACEHOLDER_RE.findall(en[key])) == set(PLACEHOLDER_RE.findall(ru[key])), key


def test_template_translation_keys_exist_in_both_languages():
    missing: list[tuple[str, str]] = []
    for template, keys in _template_keys().items():
        for key in sorted(keys):
            for language in ("en", "ru"):
                if key not in TRANSLATIONS[language]:
                    missing.append((template, key))
    assert not missing, missing

    dynamic_keys = [
        "visibility.unlisted",
        "visibility.public",
        "visibility.private",
        "visibility.unlisted_hint",
        "visibility.public_hint",
        "visibility.private_hint",
        "theme.dark",
        "theme.light",
        "theme.auto",
        "language.en",
        "language.ru",
        "mode.auto",
        "mode.code",
        "mode.markdown",
        "mode.link",
        "mode.code_short",
        "mode.link_short",
    ]
    for key in dynamic_keys:
        for language in ("en", "ru"):
            assert key in TRANSLATIONS[language], key


def test_python_translation_keys_exist_in_both_languages():
    keys = _python_keys()
    assert "error.slug_unavailable" in keys
    assert "revisions.event_saved" in keys
    assert "raw.not_found" in keys
    assert "success.title" in keys
    missing = [
        (key, language)
        for key in sorted(keys)
        for language in ("en", "ru")
        if key not in TRANSLATIONS[language]
    ]
    assert not missing, missing


def test_js_client_messages_cover_used_keys():
    app_js = (APP_DIR / "static" / "app.js").read_text(encoding="utf-8")
    used_keys = set(re.findall(r"UI_MESSAGES\.([A-Za-z0-9_]+)", app_js))
    assert {"stickerEmpty", "copyFailed", "updatedAt", "newBookmark", "newNote"}.issubset(used_keys)
    for language in ("en", "ru"):
        messages = client_messages(language)
        missing = sorted(key for key in used_keys if key not in messages)
        assert not missing, (language, missing)
        for key, value in messages.items():
            if key == "themeLabels":
                assert set(value) == {"dark", "light", "auto"}
                assert all(str(item).strip() for item in value.values())
            elif key == "paletteLabels":
                assert set(value) == {"classic", "workbench"}
                assert all(str(item).strip() for item in value.values())
            else:
                assert isinstance(value, str) and value.strip(), (language, key)
                assert value != key, (language, key)


def test_required_keys_present_and_not_raw():
    required = [
        "search.title",
        "search.placeholder",
        "search.button",
        "search.result_count",
        "search.views",
        "search.no_results",
        "common.new_paste",
        "edit.shared_notice",
        "account.reserved_slug_warning",
        "account.recent_title",
        "revisions.no_revisions",
        "view.backlinks_title",
        "sticker.empty",
    ]
    for key in required:
        for language in ("en", "ru"):
            assert translate(language, key) != key, (language, key)


def _set_user_language(username: str, language: str) -> None:
    from sqlalchemy import select

    from app.database import SessionLocal
    from app.models import User

    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.username == username))
        assert user is not None
        user.preferred_language = language
        session.commit()


def _assert_no_raw_keys(html: str, context: str) -> None:
    for key in TRANSLATIONS["en"]:
        assert key not in html, f"raw translation key {key!r} rendered on {context}"


def test_rendered_pages_have_no_raw_keys_and_are_localized(client):
    client.cookies.set("rivulet_lang", "ru")
    register_user(client, "locale_user")
    _set_user_language("locale_user", "ru")

    home = client.get("/")
    assert home.status_code == 200
    _assert_no_raw_keys(home.text, "/")
    assert "Новый документ" in home.text
    assert "Предпросмотр" in home.text
    assert "Ссылка на другой документ" in home.text
    assert "Toggle markdown preview" not in home.text

    search = client.get("/search", params={"q": "anything"})
    assert search.status_code == 200
    _assert_no_raw_keys(search.text, "/search")
    assert "Поиск публичных документов" in search.text
    assert "Найти" in search.text

    about = client.get("/about")
    assert about.status_code == 200
    _assert_no_raw_keys(about.text, "/about")
    assert "Рабочее пространство" in about.text

    target_response = publish_paste(client, content="target body", title="Target RU", visibility="public")
    target_slug = slug_from_success_redirect(target_response)
    source_response = publish_paste(
        client,
        content=f"# Source\n\nSee [[{target_slug}|target]] and [[missing-link]].",
        title="Source RU",
        syntax="markdown",
        mode="markdown",
        visibility="public",
    )
    source_slug = slug_from_success_redirect(source_response)
    source_view = client.get(f"/{source_slug}")
    assert source_view.status_code == 200
    _assert_no_raw_keys(source_view.text, "/{slug}")
    assert "Строк:" in source_view.text
    assert "Символов:" in source_view.text
    assert "Создано" in source_view.text
    assert "Просмотров:" in source_view.text
    assert "New paste" not in source_view.text

    target_view = client.get(f"/{target_slug}")
    assert target_view.status_code == 200
    _assert_no_raw_keys(target_view.text, "/{target_slug}")
    assert "Ссылаются на этот документ" in target_view.text
    assert "Referenced by" not in target_view.text

    client.get(f"/edit/{source_slug}")
    # Create another owned paste to inspect the editor in RU.
    owned = publish_paste(client, content="print('hello')\n", title="Owned RU", syntax="python", mode="code")
    owned_slug = slug_from_success_redirect(owned)
    edit_page = client.get(f"/edit/{owned_slug}")
    assert edit_page.status_code == 200
    _assert_no_raw_keys(edit_page.text, "/edit/{slug}")
    assert "Предпросмотр" in edit_page.text
    assert "Ссылка на другой документ" in edit_page.text
    assert "Toggle markdown preview" not in edit_page.text

    edit_token = csrf_for(client, f"/edit/{owned_slug}")
    edited = client.post(
        f"/edit/{owned_slug}",
        data={
            "key": "",
            "title": "Owned RU",
            "tags": "",
            "content": "print('hello')\nprint('world')\n",
            "custom_slug": owned_slug,
            "syntax": "python",
            "mode": "code",
            "visibility": "unlisted",
            "csrf_token": edit_token,
        },
        follow_redirects=False,
    )
    assert edited.status_code == 303, edited.text

    success = client.get(f"/success/{owned_slug}")
    assert success.status_code == 200
    _assert_no_raw_keys(success.text, "/success/{slug}")
    assert "Документ сохранен" in success.text

    revisions = client.get(f"/revisions/{owned_slug}")
    assert revisions.status_code == 200
    _assert_no_raw_keys(revisions.text, "/revisions/{slug}")
    assert "Ревизий:" in revisions.text
    assert "Открыть снапшот" in revisions.text
    assert "No revisions yet" not in revisions.text
    assert "Open snapshot" not in revisions.text

    revision_view = client.get(f"/revisions/{owned_slug}/1")
    assert revision_view.status_code == 200
    _assert_no_raw_keys(revision_view.text, "/revisions/{slug}/{n}")
    assert "Все изменения" in revision_view.text
    assert "Изменить текущую" in revision_view.text
    assert "Строк:" in revision_view.text
    assert "All changes" not in revision_view.text

    revision_compare = client.get(f"/revisions/{owned_slug}/1/compare")
    assert revision_compare.status_code == 200
    _assert_no_raw_keys(revision_compare.text, "/revisions/{slug}/{n}/compare")
    assert "Текущая версия против v1" in revision_compare.text
    assert "Снапшот v1" in revision_compare.text
    assert "Current vs v1" not in revision_compare.text

    account = client.get("/account?tab=saved")
    assert account.status_code == 200
    _assert_no_raw_keys(account.text, "/account")
    assert "Недавние" in account.text
    assert "Новый документ" in account.text
    assert "Saved" not in account.text or "Сохраненное" in account.text

    bookmarks = client.get("/account?tab=bookmarks")
    assert bookmarks.status_code == 200
    _assert_no_raw_keys(bookmarks.text, "/account?tab=bookmarks")
    assert "Новая закладка" in bookmarks.text
    assert "Описание" in bookmarks.text
    assert "Close bookmark dialog" not in bookmarks.text

    from tests.access_utils import new_client

    guest = new_client()
    guest.cookies.set("rivulet_lang", "ru")
    login = guest.get("/login")
    assert login.status_code == 200
    _assert_no_raw_keys(login.text, "/login")
    assert "Войти" in login.text


def test_default_tagline_is_localized_and_env_override_is_preserved(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.delenv("SITE_TAGLINE", raising=False)
    get_settings.cache_clear()
    try:
        client.cookies.set("rivulet_lang", "ru")
        ru_page = client.get("/")
        assert ru_page.status_code == 200
        assert translate("ru", "site.tagline") in ru_page.text
        assert translate("en", "site.tagline") not in ru_page.text

        client.cookies.set("rivulet_lang", "en")
        en_page = client.get("/")
        assert translate("en", "site.tagline") in en_page.text

        client.cookies.set("rivulet_lang", "ru")
        burn = publish_paste(client, content="burn tagline body", expires="burn")
        burn_slug = slug_from_success_redirect(burn)
        confirm = client.get(f"/{burn_slug}")
        assert confirm.status_code == 200
        assert translate("ru", "site.tagline") in confirm.text
        assert translate("en", "site.tagline") not in confirm.text
        assert f'<meta name="description" content="{translate("ru", "site.tagline")}">' in confirm.text

        monkeypatch.setenv("SITE_TAGLINE", "Custom launch tagline")
        get_settings.cache_clear()
        custom_ru = client.get("/")
        assert "Custom launch tagline" in custom_ru.text
        assert translate("ru", "site.tagline") not in custom_ru.text
        client.cookies.set("rivulet_lang", "en")
        custom_en = client.get("/")
        assert "Custom launch tagline" in custom_en.text
    finally:
        get_settings.cache_clear()


def test_empty_revisions_state_is_localized(client):
    client.cookies.set("rivulet_lang", "ru")
    register_user(client, "empty_rev_user")
    _set_user_language("empty_rev_user", "ru")
    response = publish_paste(client, content="no revision body", title="No revision")
    slug = slug_from_success_redirect(response)
    from sqlalchemy import delete

    from app.database import SessionLocal
    from app.models import Paste, PasteRevision

    with SessionLocal() as session:
        paste = session.query(Paste).filter(Paste.slug == slug).one()
        session.execute(delete(PasteRevision).where(PasteRevision.paste_id == paste.id))
        session.commit()

    revisions = client.get(f"/revisions/{slug}")
    assert revisions.status_code == 200
    assert "Ревизий пока нет." in revisions.text
    assert "No revisions yet." not in revisions.text
