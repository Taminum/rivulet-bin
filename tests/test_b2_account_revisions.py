from __future__ import annotations

import base64
import html
import json
import re
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Bookmark, Note, Paste, PasteRevision, User
from tests.access_utils import new_client, register_user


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
    content: str = "body",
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


def _add_paste_with_revisions(
    user_id: int,
    slug: str,
    *,
    title: str,
    revisions: list[tuple[str, str]],
    view_mode: str = "code",
    syntax: str = "text",
) -> None:
    base = datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc)
    with SessionLocal() as session:
        paste = Paste(
            slug=slug,
            title=title,
            tags_json=json.dumps(["diff"]),
            content=revisions[-1][1],
            syntax=syntax,
            view_mode=view_mode,
            is_url=False,
            is_encrypted=False,
            visibility="unlisted",
            edit_key=f"key-{slug}",
            owner_id=user_id,
            creator_id=user_id,
            last_editor_id=user_id,
            created_at=base,
            updated_at=base + timedelta(minutes=len(revisions)),
        )
        session.add(paste)
        session.flush()
        for index, (event, content) in enumerate(revisions, start=1):
            session.add(
                PasteRevision(
                    paste_id=paste.id,
                    revision_number=index,
                    event=event,
                    title=title,
                    content=content,
                    syntax=syntax,
                    view_mode=view_mode,
                    editor_id=user_id,
                    created_at=base + timedelta(minutes=index),
                )
            )
        session.commit()


def _add_bookmark(user_id: int, title: str, url: str, *, tags: list[str] | None = None) -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as session:
        session.add(
            Bookmark(
                user_id=user_id,
                title=title,
                url=url,
                description="Notes",
                tags_json=json.dumps(tags or []),
                created_at=now,
                updated_at=now,
            )
        )
        session.commit()


def _add_note(user_id: int, title: str, content: str, *, tags: list[str] | None = None) -> None:
    now = datetime.now(timezone.utc)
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


def _card_slugs(page_html: str) -> list[str]:
    return re.findall(r'<article class="account-card" data-kind="paste" data-slug="([^"]+)"', page_html)


def test_account_shell_markup_and_sorting(client):
    register_user(client, "b2_sort")
    user_id = _user_id("b2_sort")
    base = datetime(2026, 1, 1, 9, 0, tzinfo=timezone.utc)
    _add_paste(user_id, "sort-b", title="Bravo", tags=["one"], created_at=base, updated_at=base + timedelta(days=2))
    _add_paste(user_id, "sort-a", title="Alpha", tags=["one"], created_at=base + timedelta(days=1), updated_at=base)
    _add_paste(user_id, "sort-c", title="Charlie", tags=["two"], created_at=base + timedelta(days=2), updated_at=base + timedelta(days=1))

    page = client.get("/account?tab=saved")
    assert page.status_code == 200
    assert 'class="seg-tabs" role="tablist"' in page.text
    assert 'role="tab"' in page.text
    assert 'data-account-view-toggle data-view="cards"' in page.text
    assert 'data-account-view-toggle data-view="compact"' in page.text
    assert "data-inspector-toggle" in page.text
    assert "data-inspector-data='" in page.text
    assert page.text.count('class="acc-row"') == 3
    assert "data-menu-toggle" in page.text
    assert "data-account-sort" in page.text
    assert _card_slugs(page.text) == ["sort-b", "sort-c", "sort-a"]

    by_created = client.get("/account?tab=saved&sort=created")
    assert by_created.status_code == 200
    assert _card_slugs(by_created.text) == ["sort-c", "sort-a", "sort-b"]
    assert '<option value="created" selected' in by_created.text
    assert 'name="filter_sort" value="created"' in by_created.text

    by_title = client.get("/account?tab=saved&sort=title&tag=one")
    assert by_title.status_code == 200
    assert _card_slugs(by_title.text) == ["sort-a", "sort-b"]
    assert "sort=title" in by_title.text

    match = re.search(r"data-inspector-data='([^']*)'", page.text)
    assert match is not None
    inspector = json.loads(html.unescape(match.group(1)))
    assert set(inspector) == {"sort-a", "sort-b", "sort-c"}
    assert "content" not in inspector["sort-a"]
    assert inspector["sort-a"]["openUrl"].startswith("/sort-a")
    assert inspector["sort-a"]["share"]["slug"] == "sort-a"


def test_account_inspector_data_excludes_encrypted_ciphertext(client):
    register_user(client, "b2_enc")
    user_id = _user_id("b2_enc")
    with SessionLocal() as session:
        session.add(
            Paste(
                slug="enc-secret",
                title="Encrypted sheet",
                tags_json="[]",
                content="CIPHERTEXT-MARKER-123456",
                syntax="text",
                view_mode="code",
                is_url=False,
                is_encrypted=True,
                visibility="unlisted",
                edit_key="key-enc",
                owner_id=user_id,
                creator_id=user_id,
                last_editor_id=user_id,
            )
        )
        session.commit()
    page = client.get("/account?tab=saved")
    assert page.status_code == 200
    assert "Encrypted content" in page.text
    match = re.search(r"data-inspector-data='([^']*)'", page.text)
    assert match is not None
    assert "CIPHERTEXT-MARKER-123456" not in match.group(1)
    assert "CIPHERTEXT-MARKER-123456" not in page.text


def test_account_compact_rows_and_special_tabs(client):
    register_user(client, "b2_tabs")
    user_id = _user_id("b2_tabs")
    _add_paste(user_id, "saved-one", title="Saved one", tags=["alpha"])
    _add_paste(user_id, "short-one", title="Short link", content="https://example.com/target", is_url=True, view_mode="link", tags=["links"])
    _add_bookmark(user_id, "Docs bookmark", "https://example.com/docs", tags=["docs"])
    _add_note(user_id, "Note one", "- [ ] task", tags=["notes"])

    saved = client.get("/account?tab=saved")
    assert saved.status_code == 200
    assert saved.text.count('class="acc-row"') == 1
    assert saved.text.count('<article class="account-card"') == 1

    bookmarks = client.get("/account?tab=bookmarks")
    assert bookmarks.status_code == 200
    assert bookmarks.text.count('<article class="account-card"') == 1
    assert bookmarks.text.count('class="acc-row"') == 1
    assert "data-bookmark-value-url" in bookmarks.text

    notes = client.get("/account?tab=notes")
    assert notes.status_code == 200
    assert notes.text.count('<article class="account-card"') == 1
    assert notes.text.count('class="acc-row"') == 1
    assert 'data-note-preview-payload' in notes.text

    links = client.get("/account?tab=links")
    assert links.status_code == 200
    assert 'class="linkrow"' in links.text
    assert "data-share-open" in links.text
    assert "https://example.com/target" in links.text

    empty = client.get("/account?tab=saved&q=zzz-no-match")
    assert empty.status_code == 200
    assert "No matching documents" in empty.text
    assert "Reset filters" in empty.text
    assert 'class="empty-state is-on"' in empty.text


def test_account_settings_b2_cards_keep_form_contract(client):
    register_user(client, "b2_settings")
    page = client.get("/account?tab=settings")
    assert page.status_code == 200
    assert 'class="settings-grid"' in page.text
    assert "data-preferences-form" in page.text
    assert 'action="/account/settings/preferences"' in page.text
    assert 'action="/account/import"' in page.text
    assert 'action="/account/settings/password"' in page.text
    assert 'action="/account/settings/delete"' in page.text
    assert "data-pygments-theme-select" in page.text
    assert "data-delete-form" in page.text
    assert 'name="section"' in page.text
    assert 'name="archive"' in page.text
    assert 'name="confirm_delete"' in page.text


def _decode_payload(page_html: str) -> dict:
    match = re.search(r'data-diff-payload="([^"]*)"', page_html)
    assert match is not None, "diff payload missing"
    raw = base64.b64decode(match.group(1)).decode("utf-8")
    return json.loads(raw)


def test_revisions_workbench_markup_and_payload(client):
    register_user(client, "b2_rev")
    user_id = _user_id("b2_rev")
    _add_paste_with_revisions(
        user_id,
        "rev-demo",
        title="Revision demo",
        revisions=[
            ("created", "alpha\nbeta\ngamma\ndelta\nepsilon"),
            ("saved", "alpha\nbeta changed\ngamma\ndelta\nepsilon"),
            ("saved", "alpha\nbeta changed\ngamma\ndelta\nepsilon\nzeta"),
        ],
    )
    page = client.get("/revisions/rev-demo")
    assert page.status_code == 200
    assert 'class="rev-items" role="listbox"' in page.text
    assert page.text.count('role="option"') == 3
    assert 'aria-selected="true"' in page.text
    assert "data-rev-target-select" in page.text
    assert "data-rev-diff" in page.text
    assert 'data-diff-toggle="split"' in page.text
    assert 'data-diff-toggle="inline"' in page.text
    assert "data-diff-split" in page.text
    assert "data-diff-inline" in page.text
    assert "zeta" not in page.text
    payload = _decode_payload(page.text)
    assert payload["has_changes"] is True
    assert payload["stats"] == {"added": 1, "removed": 0, "modified": 0}
    add_rows = [row for row in payload["rows"] if row["k"] == "add"]
    assert any(row["t"] == "zeta" for row in add_rows)
    assert "v2" in page.text
    assert 'aria-label="Base"' in page.text or 'aria-label="База"' in page.text

    single = client.get("/revisions/rev-demo/2/compare")
    assert single.status_code == 200
    assert "Current vs v2" in single.text
    assert "Snapshot v2" in single.text
    single_payload = _decode_payload(single.text)
    assert single_payload["has_changes"] is True
    assert single_payload["stats"] == {"added": 1, "removed": 0, "modified": 0}

    unchanged = client.get("/revisions/rev-demo/2/compare?with=2")
    assert unchanged.status_code == 200
    unchanged_payload = _decode_payload(unchanged.text)
    assert unchanged_payload["has_changes"] is False
    assert "data-diff-empty" in unchanged.text
    assert "No changes" in unchanged.text


def test_revision_compare_with_target_and_base_redirect(client):
    register_user(client, "b2_cmp")
    user_id = _user_id("b2_cmp")
    _add_paste_with_revisions(
        user_id,
        "cmp-demo",
        title="Compare demo",
        revisions=[
            ("created", "one\ntwo\n"),
            ("saved", "one\nTWO\n"),
            ("saved", "one\nTWO\nthree\n"),
        ],
    )
    default_compare = client.get("/revisions/cmp-demo/1/compare")
    assert default_compare.status_code == 200
    assert "Current vs v1" in default_compare.text
    assert 'value="current"' in default_compare.text
    assert 'value="2"' in default_compare.text
    payload = _decode_payload(default_compare.text)
    assert payload["stats"] == {"added": 2, "removed": 1, "modified": 1}

    with_previous = client.get("/revisions/cmp-demo/1/compare?with=2")
    assert with_previous.status_code == 200
    assert "v1 → v2" in with_previous.text
    assert '<option value="2" data-url="/revisions/cmp-demo/1/compare?with=2" selected' in with_previous.text
    with_payload = _decode_payload(with_previous.text)
    assert with_payload["stats"] == {"added": 1, "removed": 1, "modified": 1}
    assert "three" not in with_previous.text

    redirect = client.get("/revisions/cmp-demo/compare?base=2&with=1", follow_redirects=False)
    assert redirect.status_code == 303
    assert redirect.headers["location"] == "/revisions/cmp-demo/2/compare?with=1"
    plain_redirect = client.get("/revisions/cmp-demo/compare?base=1", follow_redirects=False)
    assert plain_redirect.status_code == 303
    assert plain_redirect.headers["location"] == "/revisions/cmp-demo/1/compare"

    guest = new_client()
    assert guest.get("/revisions/cmp-demo").status_code == 403
    assert guest.get("/revisions/cmp-demo/compare?base=1").status_code == 403
    assert guest.get("/revisions/cmp-demo/1/compare?with=2").status_code == 403


def test_revision_snapshot_is_readonly_and_renders_lines(client):
    register_user(client, "b2_snap")
    user_id = _user_id("b2_snap")
    _add_paste_with_revisions(
        user_id,
        "snap-demo",
        title="Snapshot demo",
        revisions=[
            ("created", "alpha\nbeta\n"),
            ("saved", "alpha\nbeta\n"),
        ],
    )
    page = client.get("/revisions/snap-demo/1")
    assert page.status_code == 200
    assert "read-only" in page.text.lower()
    assert "Snapshot v1" in page.text
    assert "All changes" in page.text
    assert "Edit current" in page.text
    assert 'class="code-view"' in page.text
    assert "data-note-form" not in page.text
    assert 'name="content"' not in page.text
    assert "data-share-dialog" in page.text
