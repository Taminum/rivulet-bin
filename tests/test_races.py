from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

import app.routers.paste_routes as paste_routes
from app.database import SessionLocal
from app.models import Paste, PasteRevision
from app.security import reveal_cookie_name
from tests.access_utils import csrf_for, get_paste_row, new_client
from tests.helpers import extract_csrf_token, publish_paste, slug_from_success_redirect


def _concurrently(*funcs):
    barrier = threading.Barrier(len(funcs))

    def run(func):
        barrier.wait(timeout=10)
        return func()

    with ThreadPoolExecutor(max_workers=len(funcs)) as pool:
        futures = [pool.submit(run, func) for func in funcs]
        return [future.result(timeout=30) for future in futures]


def _publish_payload(csrf_token: str, *, content: str, custom_slug: str) -> dict[str, str]:
    return {
        "title": "",
        "tags": "",
        "content": content,
        "custom_slug": custom_slug,
        "syntax": "text",
        "mode": "code",
        "expires": "never",
        "visibility": "unlisted",
        "csrf_token": csrf_token,
    }


def _edit_payload(csrf_token: str, *, key: str, content: str, custom_slug: str) -> dict[str, str]:
    return {
        "key": key,
        "title": "",
        "tags": "",
        "content": content,
        "custom_slug": custom_slug,
        "syntax": "text",
        "mode": "code",
        "visibility": "unlisted",
        "csrf_token": csrf_token,
    }


def test_concurrent_burn_open_exactly_one_winner():
    clients = [new_client() for _ in range(2)]
    try:
        for round_index in range(3):
            marker = f"burn-race-marker-{round_index}-91ab"
            published = publish_paste(clients[0], content=marker, expires="burn")
            slug = slug_from_success_redirect(published)

            tokens = []
            for client in clients:
                confirm = client.get(f"/{slug}")
                assert confirm.status_code == 200
                assert marker not in confirm.text
                tokens.append(extract_csrf_token(confirm.text))
            assert get_paste_row(slug).view_count == 0

            responses = _concurrently(
                *[
                    lambda c=client, t=token, s=slug: c.post(
                        f"/open/{s}",
                        data={"csrf_token": t},
                        follow_redirects=False,
                    )
                    for client, token in zip(clients, tokens, strict=True)
                ]
            )
            statuses = sorted(response.status_code for response in responses)
            assert statuses == [303, 410], [response.text for response in responses]

            row = get_paste_row(slug)
            assert row is not None
            assert row.view_count == 1
            cookie_name = reveal_cookie_name(row)
            winners = [i for i, response in enumerate(responses) if response.status_code == 303]
            assert len(winners) == 1
            winner_index = winners[0]
            loser_index = 1 - winner_index
            assert clients[winner_index].cookies.get(cookie_name)
            assert not clients[loser_index].cookies.get(cookie_name)

            winner_view = clients[winner_index].get(f"/{slug}")
            assert winner_view.status_code == 200
            assert marker in winner_view.text
            assert clients[winner_index].get(f"/raw/{slug}").text == marker

            loser_view = clients[loser_index].get(f"/{slug}")
            assert loser_view.status_code == 410
            assert marker not in loser_view.text
            assert clients[loser_index].get(f"/raw/{slug}").status_code == 404
    finally:
        for client in clients:
            client.close()


def test_concurrent_burn_get_requests_never_leak_content():
    clients = [new_client() for _ in range(2)]
    try:
        marker = "burn-get-race-marker-82cd"
        slug = slug_from_success_redirect(
            publish_paste(clients[0], content=marker, expires="burn")
        )

        responses = _concurrently(
            *[lambda c=client: c.get(f"/{slug}") for client in clients]
        )
        for response in responses:
            assert response.status_code == 200
            assert marker not in response.text
            assert f'action="/open/{slug}"' in response.text
        assert get_paste_row(slug).view_count == 0
    finally:
        for client in clients:
            client.close()


def test_concurrent_unlimited_views_increment_atomically():
    clients = [new_client() for _ in range(4)]
    try:
        marker = "unlimited-race-marker-73ef"
        slug = slug_from_success_redirect(
            publish_paste(clients[0], content=marker)
        )

        responses = _concurrently(
            *[lambda c=client: c.get(f"/{slug}") for client in clients]
        )
        for response in responses:
            assert response.status_code == 200
            assert marker in response.text
        assert get_paste_row(slug).view_count == 4
    finally:
        for client in clients:
            client.close()


def test_concurrent_publish_same_custom_slug_one_wins():
    clients = [new_client() for _ in range(2)]
    try:
        tokens = [csrf_for(client, "/") for client in clients]
        markers = ["slug-race-content-one-4a1b", "slug-race-content-two-5b2c"]
        custom_slug = "race-custom-slug-6c3d"
        responses = _concurrently(
            *[
                lambda c=client, t=token, m=marker: c.post(
                    "/publish",
                    data=_publish_payload(t, content=m, custom_slug=custom_slug),
                    follow_redirects=False,
                )
                for client, token, marker in zip(clients, tokens, markers, strict=True)
            ]
        )
        statuses = sorted(response.status_code for response in responses)
        assert statuses == [303, 400], [response.text for response in responses]

        loser_response = next(response for response in responses if response.status_code == 400)
        assert "custom URL is unavailable" in loser_response.text
        assert any(marker in loser_response.text for marker in markers)
        assert custom_slug in loser_response.text

        with SessionLocal() as session:
            pastes = session.scalars(select(Paste).where(Paste.slug == custom_slug)).all()
            assert len(pastes) == 1
            assert pastes[0].content in markers
            revision_count = session.scalar(
                select(func.count(PasteRevision.id)).where(PasteRevision.paste_id == pastes[0].id)
            )
            assert revision_count == 1
    finally:
        for client in clients:
            client.close()


def test_generated_slug_retries_after_integrity_conflict(client, monkeypatch):
    existing_slug = "taken-slug-7d4e"
    assert publish_paste(
        client,
        content="existing content",
        custom_slug=existing_slug,
    ).status_code == 303

    calls = {"count": 0}
    fresh_slug = "fresh-slug-8e5f"

    def fake_claim(session, settings, custom_slug):
        calls["count"] += 1
        return existing_slug if calls["count"] == 1 else fresh_slug

    monkeypatch.setattr(paste_routes, "claim_slug", fake_claim)
    response = publish_paste(client, content="fresh content")
    assert response.status_code == 303
    assert slug_from_success_redirect(response) == fresh_slug
    assert calls["count"] == 2
    assert get_paste_row(fresh_slug).content == "fresh content"


def test_generated_slug_exhausted_conflict_returns_error_page(client, monkeypatch):
    existing_slug = "taken-slug-9f6a"
    assert publish_paste(
        client,
        content="existing content",
        custom_slug=existing_slug,
    ).status_code == 303

    calls = {"count": 0}

    def fake_claim(session, settings, custom_slug):
        calls["count"] += 1
        return existing_slug

    monkeypatch.setattr(paste_routes, "claim_slug", fake_claim)
    response = publish_paste(client, content="cannot save marker")
    assert response.status_code == 400
    assert "Could not allocate a unique URL" in response.text
    assert "cannot save marker" in response.text
    assert calls["count"] == paste_routes.WRITE_RETRY_ATTEMPTS
    with SessionLocal() as session:
        assert session.scalar(select(func.count(Paste.id)).where(Paste.slug == existing_slug)) == 1


def test_concurrent_edit_same_custom_slug_one_wins():
    clients = [new_client() for _ in range(2)]
    try:
        first_slug = "race-edit-source-a"
        second_slug = "race-edit-source-b"
        target_slug = "race-edit-shared-c"
        publish_paste(clients[0], content="first original body", custom_slug=first_slug)
        publish_paste(clients[1], content="second original body", custom_slug=second_slug)
        keys = [get_paste_row(first_slug).edit_key, get_paste_row(second_slug).edit_key]
        slugs = [first_slug, second_slug]
        contents = ["first updated body", "second updated body"]

        tokens = [csrf_for(client, "/") for client in clients]
        responses = _concurrently(
            *[
                lambda c=client, t=token, s=slug, k=key, body=content: c.post(
                    f"/edit/{s}",
                    data=_edit_payload(t, key=k, content=body, custom_slug=target_slug),
                    follow_redirects=False,
                )
                for client, token, slug, key, content in zip(clients, tokens, slugs, keys, contents, strict=True)
            ]
        )
        statuses = sorted(response.status_code for response in responses)
        assert statuses == [303, 400], [response.text for response in responses]

        loser_response = next(response for response in responses if response.status_code == 400)
        assert "custom URL is unavailable" in loser_response.text
        assert any(content in loser_response.text for content in contents)

        with SessionLocal() as session:
            shared = session.scalars(select(Paste).where(Paste.slug == target_slug)).all()
            assert len(shared) == 1
            assert session.scalar(select(func.count(Paste.id))) == 2
    finally:
        for client in clients:
            client.close()


def test_concurrent_edits_record_distinct_revisions_without_loss():
    clients = [new_client() for _ in range(2)]
    try:
        slug = "race-revisions-slug"
        publish_paste(clients[0], content="base revision content", custom_slug=slug)
        row = get_paste_row(slug)
        assert row is not None
        key = row.edit_key
        contents = ["edit from worker one", "edit from worker two"]
        tokens = [csrf_for(client, f"/edit/{slug}?key={key}") for client in clients]

        responses = _concurrently(
            *[
                lambda c=client, t=token, body=content: c.post(
                    f"/edit/{slug}",
                    data=_edit_payload(t, key=key, content=body, custom_slug=slug),
                    follow_redirects=False,
                )
                for client, token, content in zip(clients, tokens, contents, strict=True)
            ]
        )
        assert [response.status_code for response in responses] == [303, 303], [
            response.text for response in responses
        ]

        with SessionLocal() as session:
            paste = session.scalar(select(Paste).where(Paste.slug == slug))
            assert paste is not None
            revisions = session.scalars(
                select(PasteRevision)
                .where(PasteRevision.paste_id == paste.id)
                .order_by(PasteRevision.revision_number)
            ).all()
            assert [revision.revision_number for revision in revisions] == [1, 2, 3]
            assert revisions[0].content == "base revision content"
            assert {revision.content for revision in revisions[1:]} == set(contents)
            assert paste.content == revisions[-1].content
            assert paste.content in contents
    finally:
        for client in clients:
            client.close()


def test_revision_snapshot_does_not_change_current_content(client):
    slug = "revision-snapshot-slug"
    publish_paste(client, content="original snapshot body", custom_slug=slug)
    row = get_paste_row(slug)
    assert row is not None
    key = row.edit_key
    csrf = csrf_for(client, "/")
    saved = client.post(
        f"/edit/{slug}",
        data=_edit_payload(csrf, key=key, content="current body version two", custom_slug=slug),
        follow_redirects=False,
    )
    assert saved.status_code == 303

    snapshot = client.get(f"/revisions/{slug}/1", params={"key": key})
    assert snapshot.status_code == 200
    assert "original snapshot body" in snapshot.text
    assert "current body version two" not in snapshot.text

    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        assert paste.content == "current body version two"


def test_toggle_records_revision(client):
    slug = "toggle-revision-slug"
    content = "- [ ] first task\n- [ ] second task"
    publish_paste(
        client,
        content=content,
        custom_slug=slug,
        syntax="markdown",
        mode="markdown",
    )
    row = get_paste_row(slug)
    assert row is not None
    key = row.edit_key
    csrf = csrf_for(client, "/")

    toggled = client.post(
        f"/toggle/{slug}",
        data={"task_index": 0, "key": key, "csrf_token": csrf},
    )
    assert toggled.status_code == 200
    assert toggled.json() == {"checked": True}

    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        assert "- [x] first task" in paste.content
        revisions = session.scalars(
            select(PasteRevision)
            .where(PasteRevision.paste_id == paste.id)
            .order_by(PasteRevision.revision_number)
        ).all()
        assert [revision.revision_number for revision in revisions] == [1, 2]
        assert revisions[-1].event == "toggled"
        assert revisions[-1].content == paste.content

    changes = client.get(f"/revisions/{slug}", params={"key": key})
    assert changes.status_code == 200
    assert "Checklist updated" in changes.text


def test_concurrent_toggles_record_distinct_revisions():
    clients = [new_client() for _ in range(2)]
    try:
        slug = "race-toggle-slug"
        content = "- [ ] race task one\n- [ ] race task two"
        publish_paste(
            clients[0],
            content=content,
            custom_slug=slug,
            syntax="markdown",
            mode="markdown",
        )
        row = get_paste_row(slug)
        assert row is not None
        key = row.edit_key
        tokens = [csrf_for(client, "/") for client in clients]

        responses = _concurrently(
            *[
                lambda c=client, t=token: c.post(
                    f"/toggle/{slug}",
                    data={"task_index": 0, "key": key, "csrf_token": t},
                )
                for client, token in zip(clients, tokens, strict=True)
            ]
        )
        assert [response.status_code for response in responses] == [200, 200], [
            response.text for response in responses
        ]

        with SessionLocal() as session:
            paste = session.scalar(select(Paste).where(Paste.slug == slug))
            assert paste is not None
            revisions = session.scalars(
                select(PasteRevision)
                .where(PasteRevision.paste_id == paste.id)
                .order_by(PasteRevision.revision_number)
            ).all()
            assert [revision.revision_number for revision in revisions] == [1, 2, 3]
            assert [revision.event for revision in revisions] == ["created", "toggled", "toggled"]
            assert paste.content == revisions[-1].content
    finally:
        for client in clients:
            client.close()
