from __future__ import annotations

import json

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import (
    Bookmark,
    Note,
    Paste,
    PasteCollaborator,
    PasteLink,
    PasteRevision,
    Sticker,
)
from app.services import _purge_expired_pastes
from tests.access_utils import get_paste_row, new_client, register_user, set_expire_at
from tests.helpers import publish_paste, slug_from_success_redirect


def test_purge_expired_paste_cascades_revisions_stickers_collaborators_and_links():
    alice = new_client()
    bob = new_client()
    try:
        register_user(alice, "alice")
        register_user(bob, "bob")

        other = slug_from_success_redirect(
            publish_paste(alice, content="other paste body", title="Other", visibility="public")
        )
        target = slug_from_success_redirect(
            publish_paste(
                alice,
                content=f"Target body [[{other}|Other]]",
                title="Target",
                visibility="public",
                syntax="markdown",
                mode="markdown",
                stickers=json.dumps(["sticker note"]),
            )
        )
        source = slug_from_success_redirect(
            publish_paste(
                alice,
                content=f"Source body [[{target}|Target]]",
                title="Source",
                visibility="public",
                syntax="markdown",
                mode="markdown",
            )
        )
        target_row = get_paste_row(target)
        key = target_row.edit_key
        assert bob.get(f"/edit/{target}", params={"key": key}).status_code == 200

        token = alice.get("/").text
        import re

        csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', token).group(1)
        edit = alice.post(
            f"/edit/{target}",
            data={
                "key": key,
                "title": "Target",
                "tags": "",
                "content": f"Target body edited [[{other}|Other]]",
                "custom_slug": target,
                "syntax": "markdown",
                "mode": "markdown",
                "visibility": "public",
                "stickers": json.dumps(["sticker note updated"]),
                "csrf_token": csrf,
            },
            follow_redirects=False,
        )
        assert edit.status_code == 303

        with SessionLocal() as session:
            session.add(Bookmark(user_id=target_row.owner_id, title="Keep bookmark", url="https://example.com"))
            session.add(Note(user_id=target_row.owner_id, title="Keep note", content="keep note body"))
            session.commit()

        with SessionLocal() as session:
            target_db = session.scalar(select(Paste).where(Paste.slug == target))
            assert target_db is not None
            assert session.scalar(
                select(func.count(PasteRevision.id)).where(PasteRevision.paste_id == target_db.id)
            ) >= 2
            assert session.scalar(
                select(func.count(Sticker.id)).where(Sticker.paste_id == target_db.id)
            ) == 1
            assert session.scalar(
                select(func.count(PasteCollaborator.id)).where(PasteCollaborator.paste_id == target_db.id)
            ) == 1
            assert session.scalar(
                select(func.count(PasteLink.id)).where(PasteLink.source_paste_id == target_db.id)
            ) >= 1
            assert session.scalar(
                select(func.count(PasteLink.id)).where(PasteLink.target_slug == target)
            ) >= 1

        set_expire_at(target, past=True)
        with SessionLocal() as session:
            purged = _purge_expired_pastes(session)
        assert purged == 1

        with SessionLocal() as session:
            assert session.scalar(select(Paste).where(Paste.slug == target)) is None
            assert session.scalar(select(Paste).where(Paste.slug == other)) is not None
            assert session.scalar(select(Paste).where(Paste.slug == source)) is not None
            assert session.scalar(select(func.count(PasteRevision.id)).where(PasteRevision.paste_id == target_row.id)) == 0
            assert session.scalar(select(func.count(Sticker.id)).where(Sticker.paste_id == target_row.id)) == 0
            assert session.scalar(
                select(func.count(PasteCollaborator.id)).where(PasteCollaborator.paste_id == target_row.id)
            ) == 0
            assert session.scalar(select(func.count(PasteLink.id)).where(PasteLink.target_slug == target)) == 0
            assert session.scalar(select(func.count(Bookmark.id))) == 1
            assert session.scalar(select(func.count(Note.id))) == 1
    finally:
        alice.close()
        bob.close()
