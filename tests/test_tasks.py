from __future__ import annotations

import re

import pytest
from sqlalchemy import select

from app.database import SessionLocal
from app.models import Note, Paste, PasteRevision
from app.rendering import render_markdown, toggle_task_item
from app.markdown_features import apply_task_lists
from app.services import _note_preview_html, _note_rich_html
from app.task_lists import parse_task_items
from tests.access_utils import csrf_for, get_paste_row, register_user
from tests.helpers import extract_csrf_token, publish_paste
from tests.session_helpers import edit_key_from_success

CHECKBOX_RE = re.compile(
    r'<input type="checkbox" class="task-checkbox" data-task-index="(\d+)"( checked)?( disabled)?(?: aria-label="[^"]*")?>'
)

TASK_CASES = {
    "nested": "- [ ] parent\n    - [ ] child",
    "loose_nested_ordered": "- [ ] a\n\n    - [ ] deep\n\n1. [ ] ordered",
    "ordered": "1. [ ] first\n2. [x] second\n3. [ ] third",
    "loose": "- [ ] a\n\n- [x] b",
    "paragraph_in_li": "- [ ] a\n\n  continuation paragraph\n\n- [ ] b",
    "fence_ignored": "```\n- [ ] in code\n```\n- [ ] real",
    "blockquote": "> - [ ] quoted\n\n- [ ] plain",
    "indented_code_ignored": "    - [ ] code\n\n- [ ] real",
    "two_space_nested": "- [ ] parent\n  - [ ] child\n    - [ ] grandchild\n- [x] sibling",
    "crlf": "- [ ] a\r\n- [x] b\r\n",
    "no_space_after_marker": "- [x]done\n- [ ] real",
    "ordered_paren_not_list": "1) [ ] paren\n2) [ ] second",
    "html_pre_ignored": "<pre>\n- [ ] example\n</pre>\n\n- [ ] real",
    "html_code_ignored": "<code>\n- [ ] example\n</code>\n\n- [ ] real",
    "inline_code_html_tag": "Use `<pre>` for code\n\n- [ ] real",
    "unclosed_html_code_tag": "Use <code> for code\n\n- [ ] real",
    "unclosed_html_pre_tag": "Use <pre> in prose\n\n- [ ] real",
}


def _checkbox_states(html: str) -> list[tuple[int, bool, bool]]:
    return [
        (int(match.group(1)), bool(match.group(2)), bool(match.group(3)))
        for match in CHECKBOX_RE.finditer(html)
    ]


@pytest.mark.parametrize("name", list(TASK_CASES))
def test_parse_render_toggle_share_one_index_model(name):
    content = TASK_CASES[name]
    items = parse_task_items(content)
    rendered = str(render_markdown(content))
    states = _checkbox_states(rendered)
    assert [index for index, _, _ in states] == [item.index for item in items]
    assert [checked for _, checked, _ in states] == [item.checked for item in items]
    assert all(disabled for _, _, disabled in states)

    editable = str(apply_task_lists(render_markdown(content), True))
    editable_states = _checkbox_states(editable)
    assert [index for index, _, _ in editable_states] == [item.index for item in items]
    assert all(not disabled for _, _, disabled in editable_states)

    if name == "fence_ignored":
        assert len(items) == 1
        assert "<pre><code>- [ ] in code" in rendered
    if name == "indented_code_ignored":
        assert len(items) == 1
        assert "<pre><code>- [ ] code" in rendered
    if name == "no_space_after_marker":
        assert len(items) == 1
    if name == "ordered_paren_not_list":
        assert len(items) == 0
    if name in {"html_pre_ignored", "html_code_ignored"}:
        assert len(items) == 1
        assert rendered.count("task-checkbox") == 1
        assert "- [ ] example" in rendered
    if name == "inline_code_html_tag":
        assert len(items) == 1
    if name in {"unclosed_html_code_tag", "unclosed_html_pre_tag"}:
        assert len(items) == 1
        assert items[0].line_index == 2

    for item in items:
        result = toggle_task_item(content, item.index)
        assert result is not None
        toggled_content, new_checked = result
        assert new_checked is (not item.checked)
        assert toggled_content != content
        changed_lines = [
            (old, new)
            for old, new in zip(content.split("\n"), toggled_content.split("\n"), strict=True)
            if old != new
        ]
        assert len(changed_lines) == 1
        assert changed_lines[0][0] == content.split("\n")[item.line_index]
        restored = toggle_task_item(toggled_content, item.index)
        assert restored is not None
        assert restored[0] == content
        assert restored[1] is item.checked

        toggled_states = _checkbox_states(str(render_markdown(toggled_content)))
        assert [index for index, _, _ in toggled_states] == [entry.index for entry in items]
        assert toggled_states[item.index][1] is new_checked
        for other in items:
            if other.index != item.index:
                assert toggled_states[other.index][1] is other.checked

    assert toggle_task_item(content, len(items)) is None
    assert toggle_task_item(content, -1) is None


def test_raw_html_code_blocks_are_not_toggled(client):
    content = "<pre>\n- [ ] example\n</pre>\n\n- [ ] real"
    items = parse_task_items(content)
    assert len(items) == 1
    assert items[0].line_index == 4
    assert items[0].checked is False
    toggled, checked = toggle_task_item(content, 0)
    assert checked is True
    assert toggled == "<pre>\n- [ ] example\n</pre>\n\n- [x] real"
    assert toggle_task_item(content, 1) is None

    published = publish_paste(
        client,
        content=content,
        custom_slug="html-pre-tasks",
        syntax="markdown",
        mode="markdown",
    )
    slug, key = edit_key_from_success(published)
    view = client.get(f"/{slug}", params={"key": key})
    assert view.status_code == 200
    assert view.text.count("task-checkbox") == 1
    assert "- [ ] example" in view.text
    csrf = csrf_for(client, "/")
    response = client.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "key": key, "csrf_token": csrf},
    )
    assert response.status_code == 200
    assert response.json() == {"checked": True}
    row = get_paste_row(slug)
    assert row is not None
    assert row.content == "<pre>\n- [ ] example\n</pre>\n\n- [x] real"


@pytest.mark.parametrize(
    "content",
    [
        "Use <code> for code\n\n- [ ] real",
        "Use <pre> in prose\n\n- [ ] real",
    ],
)
def test_unclosed_inline_html_tag_does_not_hide_later_checklists(client, content):
    items = parse_task_items(content)
    assert len(items) == 1
    assert items[0].line_index == 2
    rendered = str(render_markdown(content))
    assert [(index, checked) for index, checked, _ in _checkbox_states(rendered)] == [(0, False)]
    note_html = str(_note_rich_html(content))
    assert [(index, checked) for index, checked, _ in _checkbox_states(note_html)] == [(0, False)]
    toggled, checked = toggle_task_item(content, 0)
    assert checked is True
    assert toggled.endswith("- [x] real")
    restored, checked = toggle_task_item(toggled, 0)
    assert restored == content
    assert checked is False

    published = publish_paste(
        client,
        content=content,
        custom_slug="unclosed-inline-html-tasks",
        syntax="markdown",
        mode="markdown",
    )
    slug, key = edit_key_from_success(published)
    view = client.get(f"/{slug}", params={"key": key})
    assert view.status_code == 200
    assert [index for index, _, _ in _checkbox_states(view.text)] == [0]
    csrf = csrf_for(client, "/")
    response = client.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "key": key, "csrf_token": csrf},
    )
    assert response.status_code == 200
    assert response.json() == {"checked": True}
    row = get_paste_row(slug)
    assert row is not None
    assert row.content == content.replace("- [ ] real", "- [x] real")


def test_truncated_note_preview_uses_full_note_task_indices():
    content = "- [ ] real\n<pre>\n- [ ] example\nline\nline\nline\n</pre>\n- [ ] after"
    full_items = parse_task_items(content)
    assert [(item.index, item.line_index) for item in full_items] == [(0, 0), (1, 7)]
    full_html = str(_note_rich_html(content))
    assert [(index, checked) for index, checked, _ in _checkbox_states(full_html)] == [
        (0, False),
        (1, False),
    ]

    preview_html = str(_note_preview_html(content))
    assert [(index, checked) for index, checked, _ in _checkbox_states(preview_html)] == [(0, False)]
    assert "example" in preview_html
    assert "data-task-index=\"1\"" not in preview_html


def test_bare_cr_line_endings_keep_task_indices_in_sync(client):
    content = "- [ ] a\r- [ ] b"
    items = parse_task_items(content)
    assert [(item.line_index, item.checked) for item in items] == [(0, False), (1, False)]
    assert toggle_task_item(content, 1) == ("- [ ] a\r- [x] b", True)

    rendered = str(render_markdown(content))
    assert [(index, checked) for index, checked, _ in _checkbox_states(rendered)] == [
        (0, False),
        (1, False),
    ]
    note_html = str(_note_rich_html(content))
    assert [(index, checked) for index, checked, _ in _checkbox_states(note_html)] == [
        (0, False),
        (1, False),
    ]

    toggled, checked = toggle_task_item(content, 1)
    assert checked is True
    assert [(index, checked) for index, checked, _ in _checkbox_states(str(render_markdown(toggled)))] == [
        (0, False),
        (1, True),
    ]
    assert [(index, checked) for index, checked, _ in _checkbox_states(str(_note_rich_html(toggled)))] == [
        (0, False),
        (1, True),
    ]

    mixed = "- [ ] a\r\n- [x] b\r- [ ] c\n- [ ] d"
    assert [(item.line_index, item.checked) for item in parse_task_items(mixed)] == [
        (0, False),
        (1, True),
        (2, False),
        (3, False),
    ]
    assert toggle_task_item(mixed, 2) == ("- [ ] a\r\n- [x] b\r- [x] c\n- [ ] d", True)

    register_user(client, "crnoteuser")
    csrf = csrf_for(client, "/")
    created = client.post(
        "/account/notes",
        data={"title": "CR Tasks", "content": content, "tags": "", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert created.status_code == 303
    with SessionLocal() as session:
        note = session.scalar(select(Note).where(Note.content == content))
        assert note is not None
        note_id = note.id
    account = client.get("/account?tab=notes")
    assert account.status_code == 200
    assert [index for index, _, _ in _checkbox_states(account.text)] == [0, 1, 0, 1]
    response = client.post(
        f"/account/notes/{note_id}/toggle",
        data={"task_index": 1, "csrf_token": csrf},
    )
    assert response.status_code == 200
    assert response.json() == {"checked": True}
    with SessionLocal() as session:
        note = session.get(Note, note_id)
        assert note is not None
        assert note.content == "- [ ] a\r- [x] b"


def test_nested_checklist_toggle_does_not_touch_neighbours():
    content = "- [ ] parent\n    - [ ] child\n1. [ ] ordered"
    toggled_child, checked = toggle_task_item(content, 1)
    assert checked is True
    assert toggled_child == "- [ ] parent\n    - [x] child\n1. [ ] ordered"
    toggled_ordered, checked = toggle_task_item(content, 2)
    assert checked is True
    assert toggled_ordered == "- [ ] parent\n    - [ ] child\n1. [x] ordered"


def test_note_rich_html_uses_same_task_index_and_preserves_indent():
    content = "  indented first line\n- [ ] parent\n    - [ ] child\n\n1. [x] ordered"
    html = str(_note_rich_html(content))
    assert html.startswith("  indented first line")
    states = _checkbox_states(html)
    assert [(index, checked) for index, checked, _ in states] == [(0, False), (1, False), (2, True)]
    items = parse_task_items(content)
    assert [item.index for item in items] == [0, 1, 2]
    for item in items:
        toggled, new_checked = toggle_task_item(content, item.index)
        assert new_checked is (not item.checked)
        assert str(_note_rich_html(toggled)).count("task-checkbox") == 3

    preview = str(_note_preview_html("  indented first line\n- [ ] a"))
    assert preview.startswith("  indented first line")
    assert "data-task-index=\"0\"" in preview


def test_preview_endpoint_renders_nested_and_ordered_indices_disabled(client):
    content = "- [ ] a\n\n    - [ ] deep\n\n1. [x] ordered"
    token = extract_csrf_token(client.get("/").text)
    response = client.post("/preview", data={"content": content, "csrf_token": token})
    assert response.status_code == 200
    states = _checkbox_states(response.text)
    assert [(index, checked, disabled) for index, checked, disabled in states] == [
        (0, False, True),
        (1, False, True),
        (2, True, True),
    ]


def test_http_toggle_nested_ordered_records_revision_and_history_is_read_only(client):
    content = "- [ ] parent\n    - [ ] child\n\n1. [ ] ordered"
    published = publish_paste(
        client,
        content=content,
        custom_slug="nested-tasks",
        syntax="markdown",
        mode="markdown",
    )
    slug, key = edit_key_from_success(published)
    csrf = csrf_for(client, "/")

    first = client.post(
        f"/toggle/{slug}",
        data={"task_index": 1, "key": key, "csrf_token": csrf},
    )
    assert first.status_code == 200
    assert first.json() == {"checked": True}
    row = get_paste_row(slug)
    assert row is not None
    assert row.content == "- [ ] parent\n    - [x] child\n\n1. [ ] ordered"

    second = client.post(
        f"/toggle/{slug}",
        data={"task_index": 2, "key": key, "csrf_token": csrf},
    )
    assert second.status_code == 200
    assert second.json() == {"checked": True}
    assert get_paste_row(slug).content == "- [ ] parent\n    - [x] child\n\n1. [x] ordered"

    invalid = client.post(
        f"/toggle/{slug}",
        data={"task_index": 9, "key": key, "csrf_token": csrf},
    )
    assert invalid.status_code == 400

    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        revisions = session.scalars(
            select(PasteRevision)
            .where(PasteRevision.paste_id == paste.id)
            .order_by(PasteRevision.revision_number)
        ).all()
        assert [revision.revision_number for revision in revisions] == [1, 2, 3]
        assert [revision.event for revision in revisions] == ["created", "toggled", "toggled"]
        assert revisions[0].content == content
        assert revisions[1].content == "- [ ] parent\n    - [x] child\n\n1. [ ] ordered"
        assert revisions[2].content == paste.content

    view = client.get(f"/{slug}", params={"key": key})
    assert view.status_code == 200
    view_states = _checkbox_states(view.text)
    assert [(index, checked, disabled) for index, checked, disabled in view_states] == [
        (0, False, False),
        (1, True, False),
        (2, True, False),
    ]

    snapshot = client.get(f"/revisions/{slug}/1", params={"key": key})
    assert snapshot.status_code == 200
    snapshot_states = _checkbox_states(snapshot.text)
    assert [(index, checked, disabled) for index, checked, disabled in snapshot_states] == [
        (0, False, True),
        (1, False, True),
        (2, False, True),
    ]
    assert get_paste_row(slug).content == "- [ ] parent\n    - [x] child\n\n1. [x] ordered"

    compare = client.get(f"/revisions/{slug}/1/compare", params={"key": key})
    assert compare.status_code == 200
    compare_states = _checkbox_states(compare.text)
    assert len(compare_states) == 6
    assert all(disabled for _, _, disabled in compare_states)

    preview_token = csrf_for(client, "/")
    preview = client.post(
        "/preview",
        data={"content": get_paste_row(slug).content, "csrf_token": preview_token},
    )
    assert preview.status_code == 200
    assert [(index, checked, disabled) for index, checked, disabled in _checkbox_states(preview.text)] == [
        (0, False, True),
        (1, True, True),
        (2, True, True),
    ]


def test_note_toggle_http_matches_rendered_indices(client):
    register_user(client, "noteuser")
    csrf = csrf_for(client, "/")
    content = "- [ ] parent\n    - [ ] child\n\n1. [ ] ordered"
    created = client.post(
        "/account/notes",
        data={"title": "Tasks", "content": content, "tags": "", "csrf_token": csrf},
        follow_redirects=False,
    )
    assert created.status_code == 303
    with SessionLocal() as session:
        note = session.scalar(select(Note).where(Note.content == content))
        assert note is not None
        note_id = note.id

    account = client.get("/account?tab=notes")
    assert account.status_code == 200
    states = _checkbox_states(account.text)
    assert [index for index, _, _ in states] == [0, 1, 2, 0, 1, 2]
    assert all(not disabled for _, _, disabled in states)

    toggled = client.post(
        f"/account/notes/{note_id}/toggle",
        data={"task_index": 1, "csrf_token": csrf},
    )
    assert toggled.status_code == 200
    assert toggled.json() == {"checked": True}
    with SessionLocal() as session:
        note = session.get(Note, note_id)
        assert note is not None
        assert note.content == "- [ ] parent\n    - [x] child\n\n1. [ ] ordered"


def test_task_checkboxes_have_accessible_labels():
    content = "- [ ] Rotate staging keys\n- [x] Archive backups\n    - [ ] Nested step\n"
    rendered = str(apply_task_lists(render_markdown(content), True))
    labels = re.findall(r'class="task-checkbox"[^>]*aria-label="([^"]*)"', rendered)
    assert labels == ["Rotate staging keys", "Archive backups", "Nested step"]
    assert 'aria-label="Rotate staging keys"' in rendered
