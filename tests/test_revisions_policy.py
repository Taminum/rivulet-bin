from __future__ import annotations

import json

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Paste, PasteRevision
from app.revision_metrics import collect_revision_metrics
from tests.access_utils import csrf_for, get_paste_row, new_client
from tests.helpers import extract_csrf_token, publish_paste
from tests.session_helpers import edit_key_from_success


def _edit(client, slug: str, key: str, content: str) -> None:
    csrf = csrf_for(client, "/")
    response = client.post(
        f"/edit/{slug}",
        data={
            "key": key,
            "title": "Policy paste",
            "tags": "",
            "content": content,
            "custom_slug": slug,
            "syntax": "markdown",
            "mode": "markdown",
            "visibility": "unlisted",
            "csrf_token": csrf,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text


def test_history_is_not_pruned_and_metrics_report_volume(client):
    published = publish_paste(
        client,
        content="- [ ] first",
        title="Policy paste",
        custom_slug="policy-paste",
        syntax="markdown",
        mode="markdown",
    )
    slug, key = edit_key_from_success(published)
    contents = ["- [ ] first", "- [x] second", "- [ ] third", "- [x] fourth"]
    for content in contents[1:]:
        _edit(client, slug, key, content)

    csrf = csrf_for(client, "/")
    toggled = client.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "key": key, "csrf_token": csrf},
    )
    assert toggled.status_code == 200

    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        revisions = session.scalars(
            select(PasteRevision)
            .where(PasteRevision.paste_id == paste.id)
            .order_by(PasteRevision.revision_number)
        ).all()
        assert [revision.revision_number for revision in revisions] == [1, 2, 3, 4, 5]
        assert [revision.event for revision in revisions] == ["created", "saved", "saved", "saved", "toggled"]
        assert [revision.content for revision in revisions[:4]] == contents
        assert revisions[4].content == "- [ ] fourth"

        metrics = collect_revision_metrics(session)
        assert metrics.total_revisions == 5
        expected_bytes = [len(content.encode("utf-8")) for content in [*contents, revisions[4].content]]
        assert metrics.total_content_bytes == sum(expected_bytes)
        assert metrics.max_content_bytes == max(expected_bytes)
        assert metrics.average_content_bytes == metrics.total_content_bytes / 5
        assert metrics.by_event == {"created": 1, "saved": 3, "toggled": 1}
        assert metrics.top_pastes[0]["slug"] == slug
        assert metrics.top_pastes[0]["revisions"] == 5
        assert sum(day["revisions"] for day in metrics.growth_by_day) == 5
        assert sum(day["content_bytes"] for day in metrics.growth_by_day) == metrics.total_content_bytes
        payload = metrics.to_dict()
        json.dumps(payload)

    # Every revision snapshot remains reachable and current content is unchanged by viewing history.
    for number in range(1, 6):
        snapshot = client.get(f"/revisions/{slug}/{number}", params={"key": key})
        assert snapshot.status_code == 200
    assert get_paste_row(slug).content == "- [ ] fourth"


def test_revision_metrics_count_utf8_bytes(client):
    content = "Привет"
    published = publish_paste(
        client,
        content=content,
        title="Bytes paste",
        custom_slug="bytes-paste",
        syntax="markdown",
        mode="markdown",
    )
    assert edit_key_from_success(published)
    expected = len(content.encode("utf-8"))
    assert expected == 12

    with SessionLocal() as session:
        metrics = collect_revision_metrics(session)
    assert metrics.total_revisions == 1
    assert metrics.total_content_bytes == expected
    assert metrics.max_content_bytes == expected
    assert metrics.average_content_bytes == float(expected)
    assert metrics.top_pastes[0]["content_bytes"] == expected
    assert metrics.growth_by_day[0]["content_bytes"] == expected
