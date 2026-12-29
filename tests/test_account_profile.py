from __future__ import annotations

import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Bookmark, Note, Paste, User
from tests.access_utils import csrf_for, register_user
from tests.helpers import extract_csrf_token

APP_JS = Path(__file__).resolve().parent.parent / "app" / "static" / "app.js"


def _user_id(username: str) -> int:
    with SessionLocal() as session:
        user = session.scalar(select(User).where(User.username == username))
        assert user is not None
        return user.id


def _add_paste(
    user_id: int,
    slug: str,
    *,
    title: str | None = None,
    content: str = "paste body",
    tags: list[str] | None = None,
    created_at: datetime | None = None,
    updated_at: datetime | None = None,
    syntax: str = "text",
    view_mode: str = "code",
    is_url: bool = False,
) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as session:
        session.add(
            Paste(
                slug=slug,
                title=title if title is not None else slug,
                tags_json=json.dumps(tags or []),
                content=content,
                syntax=syntax,
                view_mode=view_mode,
                is_url=is_url,
                is_encrypted=False,
                visibility="unlisted",
                edit_key=f"key-{slug}",
                owner_id=user_id,
                creator_id=user_id,
                last_editor_id=user_id,
                created_at=created_at or now,
                updated_at=updated_at or created_at or now,
            )
        )
        session.commit()


def _add_bookmark(user_id: int, title: str, url: str, *, description: str = "", tags: list[str] | None = None, updated_at: datetime | None = None) -> None:
    now = updated_at or datetime.now(timezone.utc)
    with SessionLocal() as session:
        session.add(
            Bookmark(
                user_id=user_id,
                title=title,
                url=url,
                description=description,
                tags_json=json.dumps(tags or []),
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()


def _add_note(user_id: int, title: str, content: str, *, tags: list[str] | None = None, updated_at: datetime | None = None) -> None:
    now = updated_at or datetime.now(timezone.utc)
    with SessionLocal() as session:
        session.add(
            Note(
                user_id=user_id,
                title=title,
                content=content,
                tags_json=json.dumps(tags or []),
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()


def _card_count(html_text: str) -> int:
    return len(re.findall(r'<article class="account-card"', html_text))


def test_pagination_limits_items_and_preserves_filters(client):
    register_user(client, "pager")
    user_id = _user_id("pager")
    base = datetime(2026, 2, 10, 12, 0, tzinfo=timezone.utc)
    for index in range(30):
        _add_paste(
            user_id,
            f"page-{index:02d}",
            title=f"Page paste {index:02d}",
            content=f"body {index:02d}",
            tags=["alpha", "common"],
            created_at=base + timedelta(minutes=index),
            updated_at=base + timedelta(minutes=index),
        )

    first = client.get("/account?tab=saved")
    assert first.status_code == 200
    assert _card_count(first.text) == 24
    assert "Page paste 29" in first.text
    assert "Page paste 05" not in first.text
    assert "Page 1 of 2" in first.text
    assert "account-pagination" in first.text
    assert "page=2" in first.text

    second = client.get("/account?tab=saved&page=2")
    assert second.status_code == 200
    assert _card_count(second.text) == 6
    assert "Page paste 05" in second.text
    assert "Page paste 29" not in second.text
    assert "Page 2 of 2" in second.text
    assert 'name="filter_page" value="2"' in second.text

    clamped = client.get("/account?tab=saved&page=999")
    assert clamped.status_code == 200
    assert _card_count(clamped.text) == 6
    assert "Page 2 of 2" in clamped.text

    filtered = client.get(
        "/account?tab=saved&tag=alpha&q=page&created=2026-02-10&month=2026-02"
    )
    assert filtered.status_code == 200
    assert _card_count(filtered.text) == 24
    decoded = html.unescape(filtered.text)
    pagination_links = re.findall(r'href="([^"]*page=2[^"]*)"', decoded)
    assert pagination_links, "next-page link missing"
    assert all("tag=alpha" in link and "q=page" in link for link in pagination_links)
    assert all("created=2026-02-10" in link and "month=2026-02" in link for link in pagination_links)

    tag_hrefs = re.findall(r'class="tag-pill tag-pill-link[^"]*" href="([^"]+)"', decoded)
    assert tag_hrefs
    for href in tag_hrefs:
        assert "q=page" in href
        assert "created=2026-02-10" in href
        assert "month=2026-02" in href
        assert "tag=" in href
    assert 'name="tag" value="alpha"' in filtered.text
    assert 'name="created" value="2026-02-10"' in filtered.text
    assert 'name="month" value="2026-02"' in filtered.text
    assert 'name="q" value="page"' in filtered.text


def test_account_search_tag_date_and_empty_states(client):
    register_user(client, "filter_user")
    user_id = _user_id("filter_user")
    day_one = datetime(2026, 1, 15, 9, 0, tzinfo=timezone.utc)
    day_two = datetime(2026, 1, 20, 9, 0, tzinfo=timezone.utc)
    _add_paste(user_id, "needle-one", title="Needle one", content="alpha needle", tags=["needle"], created_at=day_one)
    _add_paste(user_id, "plain-two", title="Plain two", content="plain body", tags=["plain"], created_at=day_two)
    _add_paste(user_id, "needle-three", title="Needle three", content="beta", tags=["plain"], created_at=day_two)
    _add_bookmark(user_id, "Docs bookmark", "https://example.com/docs", description="team handbook", tags=["docs"])
    _add_note(user_id, "Shopping note", "buy milk", tags=["home"])

    by_search = client.get("/account?tab=saved&q=needle")
    assert by_search.status_code == 200
    assert _card_count(by_search.text) == 2
    assert "Needle one" in by_search.text
    assert "Needle three" in by_search.text
    assert "Plain two" not in by_search.text

    by_tag = client.get("/account?tab=saved&tag=needle")
    assert by_tag.status_code == 200
    assert _card_count(by_tag.text) == 1
    assert "Needle one" in by_tag.text

    by_date = client.get("/account?tab=saved&created=2026-01-20")
    assert by_date.status_code == 200
    assert _card_count(by_date.text) == 2
    assert "Plain two" in by_date.text
    assert "Needle one" not in by_date.text

    combined = client.get("/account?tab=saved&q=needle&tag=plain&created=2026-01-20")
    assert combined.status_code == 200
    assert _card_count(combined.text) == 1
    assert "Needle three" in combined.text

    wildcard = client.get("/account?tab=saved&q=%25")
    assert wildcard.status_code == 200
    assert _card_count(wildcard.text) == 0
    assert "No matching documents" in wildcard.text

    bookmark_search = client.get("/account?tab=bookmarks&q=handbook")
    assert bookmark_search.status_code == 200
    assert "Docs bookmark" in bookmark_search.text
    assert "No matching documents" not in bookmark_search.text

    bookmark_tag = client.get("/account?tab=bookmarks&tag=docs")
    assert bookmark_tag.status_code == 200
    assert "Docs bookmark" in bookmark_tag.text

    note_search = client.get("/account?tab=notes&q=milk")
    assert note_search.status_code == 200
    assert "Shopping note" in note_search.text

    note_tag = client.get("/account?tab=notes&tag=home")
    assert note_tag.status_code == 200
    assert "Shopping note" in note_tag.text

    from tests.access_utils import new_client

    empty_client = new_client()
    register_user(empty_client, "empty_user")
    empty = empty_client.get("/account?tab=saved")
    assert empty.status_code == 200
    assert "No files saved to your profile yet" in empty.text
    assert _card_count(empty.text) == 0


def test_recent_strip_shows_latest_items(client):
    register_user(client, "recent_user")
    user_id = _user_id("recent_user")
    base = datetime(2026, 3, 1, 10, 0, tzinfo=timezone.utc)
    _add_paste(user_id, "recent-paste", title="Recent Paste Item", created_at=base, updated_at=base)
    _add_bookmark(user_id, "Recent Bookmark Item", "https://example.com/r", updated_at=base + timedelta(minutes=1))
    _add_note(user_id, "Recent Note Item", "note body", updated_at=base + timedelta(minutes=2))

    page = client.get("/account?tab=saved")
    assert page.status_code == 200
    assert "account-recent" in page.text
    assert "Recent" in page.text
    assert "Recent Paste Item" in page.text
    assert "Recent Bookmark Item" in page.text
    assert "Recent Note Item" in page.text
    assert "note_edit=" in page.text


def test_preview_rendering_is_bounded_to_current_page(client, monkeypatch):
    register_user(client, "preview_bound")
    user_id = _user_id("preview_bound")
    base = datetime(2026, 4, 1, 8, 0, tzinfo=timezone.utc)
    for index in range(30):
        _add_paste(
            user_id,
            f"preview-{index:02d}",
            title=f"Preview {index:02d}",
            content=f"def fn_{index}():\n    return {index}\n",
            syntax="python",
            created_at=base + timedelta(minutes=index),
            updated_at=base + timedelta(minutes=index),
        )

    calls = {"count": 0}
    from app import services

    original = services.render_preview_html

    def counting_preview(content: str, syntax: str):
        calls["count"] += 1
        return original(content, syntax)

    monkeypatch.setattr(services, "render_preview_html", counting_preview)

    first = client.get("/account?tab=saved")
    assert first.status_code == 200
    assert calls["count"] == 24

    calls["count"] = 0
    second = client.get("/account?tab=saved&page=2")
    assert second.status_code == 200
    assert calls["count"] == 6


def test_bookmark_url_normalization_and_form_contract(client):
    register_user(client, "bookmark_user")
    page = client.get("/account?tab=bookmarks")
    assert page.status_code == 200
    assert "Links without a scheme are saved with https://." in page.text
    url_input = re.search(r'<input[^>]*name="url"[^>]*>', page.text)
    assert url_input is not None
    assert 'type="text"' in url_input.group(0)
    assert 'inputmode="url"' in url_input.group(0)
    assert 'type="url"' not in url_input.group(0)

    token = extract_csrf_token(page.text)
    created = client.post(
        "/account/bookmarks",
        data={
            "title": "Example",
            "url": "example.com/docs",
            "description": "Docs",
            "tags": "#docs",
            "filter_tag": "",
            "filter_search": "",
            "filter_created": "",
            "filter_month": "",
            "filter_page": "",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert created.status_code == 303, created.text
    with SessionLocal() as session:
        bookmark = session.scalar(select(Bookmark).where(Bookmark.title == "Example"))
        assert bookmark is not None
        assert bookmark.url == "https://example.com/docs"

    bad = client.post(
        "/account/bookmarks",
        data={
            "title": "Bad",
            "url": "javascript:alert(1)",
            "description": "",
            "tags": "",
            "filter_tag": "",
            "filter_search": "",
            "filter_created": "",
            "filter_month": "",
            "filter_page": "",
            "csrf_token": token,
        },
        follow_redirects=False,
    )
    assert bad.status_code == 200
    assert "Bookmark URL must be a valid" in bad.text
    assert "javascript:alert(1)" in bad.text
    with SessionLocal() as session:
        assert session.scalar(select(Bookmark).where(Bookmark.title == "Bad")) is None


def test_notes_dialog_data_and_js_ui_fixes(client):
    register_user(client, "note_ui_user")
    user_id = _user_id("note_ui_user")
    _add_note(user_id, "Saved note title", "- [ ] task one", tags=["alpha"])
    page = client.get("/account?tab=notes&tag=alpha")
    assert page.status_code == 200
    assert 'data-note-value-title="Saved note title"' in page.text
    assert 'data-note-filter="alpha"' in page.text
    assert 'name="filter_page"' in page.text

    script = APP_JS.read_text(encoding="utf-8")
    assert "hiddenTitleInput.value = noteTitle" in script
    assert "setNoteDialogOpen(false)" in script
    assert "setNotePreviewDialogOpen(false)" in script
    assert "copyTextToClipboard" in script
    assert "normalizeBookmarkUrl" in script
    assert "rememberDialogOrigin" in script
    assert "restoreDialogFocus" in script
    assert 'register(swUrl, { scope: "/" })' in script
    assert 'scriptUrl.endsWith("/static/sw.js")' in script


def test_account_search_matches_all_words_across_fields(client):
    register_user(client, "multi_word")
    user_id = _user_id("multi_word")
    _add_paste(user_id, "alpha-beta", title="Alpha", content="body", tags=["beta"])
    _add_paste(user_id, "alpha-gamma", title="Alpha", content="body", tags=["gamma"])
    _add_bookmark(user_id, "Rust Guide", "https://example.com/rust", description="async runtime", tags=["docs"])
    _add_note(user_id, "Shopping list", "buy milk and bread", tags=["home"])

    for query in ("alpha beta", "beta alpha"):
        page = client.get("/account", params={"tab": "saved", "q": query})
        assert page.status_code == 200
        assert _card_count(page.text) == 1
        assert "alpha-beta" in page.text
        assert "alpha-gamma" not in page.text

    missing = client.get("/account", params={"tab": "saved", "q": "alpha delta"})
    assert missing.status_code == 200
    assert _card_count(missing.text) == 0

    bookmark_page = client.get("/account", params={"tab": "bookmarks", "q": "rust runtime"})
    assert bookmark_page.status_code == 200
    assert _card_count(bookmark_page.text) == 1
    assert "Rust Guide" in bookmark_page.text

    note_page = client.get("/account", params={"tab": "notes", "q": "shopping bread"})
    assert note_page.status_code == 200
    assert _card_count(note_page.text) == 1
    assert "Shopping list" in note_page.text


def test_account_search_is_unicode_case_insensitive(client):
    register_user(client, "cyr_user")
    user_id = _user_id("cyr_user")
    _add_paste(user_id, "cyr-paste", title="Привет мир", content="тело", tags=["заметка"])
    _add_bookmark(user_id, "Книга", "https://example.com/книга", description="Описание")
    _add_note(user_id, "Список", "Купить молоко")

    for query in ("привет", "ПРИВЕТ"):
        page = client.get("/account", params={"tab": "saved", "q": query})
        assert page.status_code == 200
        assert _card_count(page.text) == 1
        assert "Привет мир" in page.text

    bookmark_page = client.get("/account", params={"tab": "bookmarks", "q": "КНИГА"})
    assert bookmark_page.status_code == 200
    assert _card_count(bookmark_page.text) == 1
    assert "Книга" in bookmark_page.text

    note_page = client.get("/account", params={"tab": "notes", "q": "МОЛОКО"})
    assert note_page.status_code == 200
    assert _card_count(note_page.text) == 1
    assert "Список" in note_page.text


def test_tag_pills_render_once_per_tag(client):
    register_user(client, "tag_dup")
    user_id = _user_id("tag_dup")
    _add_paste(user_id, "tagged-paste", title="Tagged paste", tags=["alpha", "beta", "gamma"])
    _add_bookmark(user_id, "Tagged bookmark", "https://example.com/t", tags=["one", "two", "three"])
    _add_note(user_id, "Tagged note", "body", tags=["red", "green", "blue"])

    cases = (
        ("saved", ["alpha", "beta", "gamma"]),
        ("bookmarks", ["one", "two", "three"]),
        ("notes", ["red", "green", "blue"]),
    )
    for tab, tags in cases:
        page = client.get("/account", params={"tab": tab})
        assert page.status_code == 200
        card = re.search(r'<article class="account-card".*?</article>', page.text, re.S)
        assert card is not None
        for tag in tags:
            assert card.group(0).count(f">#{tag}</a>") == 1, (tab, tag)
