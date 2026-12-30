from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import is_paste_expired, is_time_expired, is_view_limited
from app.config import Settings
from app.models import Paste, PasteLink, PasteRevision, User
from app.rendering import generate_slug, normalize_slug, validate_slug
from app.security import REVEAL_GRANT_TTL_SECONDS, as_utc


def reveal_grace_active(paste: Paste, now: datetime | None = None) -> bool:
    if not is_view_limited(paste) or is_time_expired(paste, now):
        return False
    last_viewed_at = as_utc(paste.last_viewed_at)
    if last_viewed_at is None:
        return False
    reference = as_utc(now) or datetime.now(timezone.utc)
    return (reference - last_viewed_at).total_seconds() < REVEAL_GRANT_TTL_SECONDS


def should_delete_expired_paste(paste: Paste, now: datetime | None = None) -> bool:
    if not is_paste_expired(paste, now):
        return False
    if is_time_expired(paste, now):
        return True
    return not reveal_grace_active(paste, now)


def claim_slug(session: Session, settings: Settings, custom_slug: str) -> str | None:
    normalized = normalize_slug(custom_slug)
    if normalized:
        if normalized in settings.reserved_slugs or not validate_slug(normalized):
            return None
        existing = session.scalar(select(Paste).where(Paste.slug == normalized))
        return None if existing else normalized

    for _ in range(20):
        generated = generate_slug()
        if generated in settings.reserved_slugs:
            continue
        existing = session.scalar(select(Paste).where(Paste.slug == generated))
        if not existing:
            return generated
    return None


def delete_paste_with_links(session: Session, paste: Paste, *, commit: bool = True) -> None:
    slug = paste.slug
    session.delete(paste)
    session.flush()
    session.query(PasteLink).filter(PasteLink.target_slug == slug).delete(synchronize_session=False)
    if commit:
        session.commit()


def record_revision(session: Session, paste: Paste, editor: User | None, *, event: str) -> None:
    latest_revision_number = session.scalar(
        select(PasteRevision.revision_number)
        .where(PasteRevision.paste_id == paste.id)
        .order_by(PasteRevision.revision_number.desc())
        .limit(1)
    )
    session.add(
        PasteRevision(
            paste_id=paste.id,
            revision_number=(latest_revision_number or 0) + 1,
            event=event,
            title=paste.title,
            content=paste.content,
            syntax=paste.syntax,
            view_mode=paste.view_mode,
            editor_id=editor.id if editor else None,
        )
    )


__all__ = [
    "claim_slug",
    "delete_paste_with_links",
    "record_revision",
    "reveal_grace_active",
    "should_delete_expired_paste",
]
