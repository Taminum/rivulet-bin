from __future__ import annotations

import hmac
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import false, or_

from app.models import Paste, User


VISIBILITY_UNLISTED = "unlisted"
VISIBILITY_PUBLIC = "public"
VISIBILITY_PRIVATE = "private"
VISIBILITY_VALUES = (VISIBILITY_UNLISTED, VISIBILITY_PUBLIC, VISIBILITY_PRIVATE)
DEFAULT_VISIBILITY = VISIBILITY_UNLISTED


def normalize_visibility(value: str | None, fallback: str = DEFAULT_VISIBILITY) -> str:
    candidate = (value or "").strip().lower()
    if candidate in VISIBILITY_VALUES:
        return candidate
    normalized_fallback = (fallback or "").strip().lower()
    return normalized_fallback if normalized_fallback in VISIBILITY_VALUES else DEFAULT_VISIBILITY


def paste_visibility(paste: Paste) -> str:
    return normalize_visibility(getattr(paste, "visibility", DEFAULT_VISIBILITY))


def is_time_expired(paste: Paste, now: datetime | None = None) -> bool:
    if paste.expire_at is None:
        return False
    reference = now or datetime.now(timezone.utc)
    expire_at = paste.expire_at
    if expire_at.tzinfo is None:
        expire_at = expire_at.replace(tzinfo=timezone.utc)
    return reference >= expire_at


def is_view_limited(paste: Paste) -> bool:
    return paste.expire_after_views is not None


def remaining_views(paste: Paste) -> int | None:
    if paste.expire_after_views is None:
        return None
    return max(paste.expire_after_views - paste.view_count, 0)


def is_paste_expired(paste: Paste, now: datetime | None = None) -> bool:
    if is_time_expired(paste, now):
        return True
    if paste.expire_after_views is not None and paste.view_count >= paste.expire_after_views:
        return True
    return False


def active_paste_conditions(now: datetime | None = None) -> tuple:
    reference = now or datetime.now(timezone.utc)
    return (
        or_(Paste.expire_at.is_(None), Paste.expire_at > reference),
        or_(
            Paste.expire_after_views.is_(None),
            Paste.view_count < Paste.expire_after_views,
        ),
    )


def is_owner(paste: Paste, user: User | None) -> bool:
    return user is not None and paste.owner_id == user.id


def is_collaborator(paste: Paste, user: User | None) -> bool:
    if user is None:
        return False
    return any(collaborator.user_id == user.id for collaborator in paste.collaborators)


def has_valid_edit_key(paste: Paste, key: str | None) -> bool:
    if not key or not paste.edit_key:
        return False
    return hmac.compare_digest(str(key), str(paste.edit_key))


def has_edit_access(paste: Paste, user: User | None = None, key: str | None = None) -> bool:
    return is_owner(paste, user) or is_collaborator(paste, user) or has_valid_edit_key(paste, key)


def is_privileged_reader(paste: Paste, user: User | None = None, key: str | None = None) -> bool:
    return has_edit_access(paste, user, key)


@dataclass(frozen=True)
class PasteAccess:
    can_read: bool
    expired: bool
    reason: str
    is_privileged: bool
    is_owner: bool


def get_paste_access(
    paste: Paste,
    user: User | None = None,
    key: str | None = None,
    *,
    now: datetime | None = None,
) -> PasteAccess:
    privileged = is_privileged_reader(paste, user, key)
    owner = is_owner(paste, user)
    if is_paste_expired(paste, now):
        return PasteAccess(
            can_read=False,
            expired=True,
            reason="expired",
            is_privileged=privileged,
            is_owner=owner,
        )
    if paste_visibility(paste) == VISIBILITY_PRIVATE and not privileged:
        return PasteAccess(
            can_read=False,
            expired=False,
            reason="private",
            is_privileged=False,
            is_owner=False,
        )
    return PasteAccess(
        can_read=True,
        expired=False,
        reason="ok",
        is_privileged=privileged,
        is_owner=owner,
    )


def can_read_paste(
    paste: Paste,
    user: User | None = None,
    key: str | None = None,
    *,
    now: datetime | None = None,
) -> bool:
    return get_paste_access(paste, user, key, now=now).can_read


def can_edit_paste(
    paste: Paste,
    user: User | None = None,
    key: str | None = None,
    *,
    now: datetime | None = None,
) -> bool:
    return not is_paste_expired(paste, now) and has_edit_access(paste, user, key)


def can_manage_paste(paste: Paste, user: User | None = None) -> bool:
    return is_owner(paste, user) or is_collaborator(paste, user)


def can_delete_paste(paste: Paste, user: User | None = None) -> bool:
    if is_owner(paste, user):
        return True
    return paste.owner_id is None and is_collaborator(paste, user)


def public_search_conditions(now: datetime | None = None) -> tuple:
    return (
        Paste.visibility == VISIBILITY_PUBLIC,
        Paste.is_encrypted == false(),
        Paste.expire_after_views.is_(None),
        *active_paste_conditions(now),
    )


def is_publicly_indexable(paste: Paste, *, now: datetime | None = None) -> bool:
    return (
        paste_visibility(paste) == VISIBILITY_PUBLIC
        and not bool(paste.is_encrypted)
        and paste.expire_after_views is None
        and not is_paste_expired(paste, now)
    )
