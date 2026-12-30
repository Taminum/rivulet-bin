from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.access import (
    active_paste_conditions,
    is_collaborator,
    is_owner,
    is_paste_expired,
    normalize_visibility,
    paste_visibility,
)
from app.config import Settings
from app.i18n import (
    SUPPORTED_LANGUAGES,
    SUPPORTED_THEME_PREFERENCES,
    normalize_language,
    normalize_theme_preference,
    translate,
)
from app.lifecycle import (
    claim_slug,
    delete_paste_with_links,
    record_revision,
    should_delete_expired_paste,
)
from app.markdown_features import (
    MAX_STICKERS_PER_PASTE,
    MAX_STICKER_LENGTH,
    sync_stickers,
    sync_wiki_links,
)
from app.models import (
    Bookmark,
    Note,
    Paste,
    PasteCollaborator,
    PasteRevision,
    User,
)
from app.rendering import (
    PYGMENTS_THEMES,
    extract_wiki_links,
    generate_edit_key,
    normalize_pygments_theme,
    normalize_slug,
    validate_slug,
)
from app.syntaxes import VALID_MODE_VALUES, VALID_SYNTAX_VALUES
from app.tags import (
    bookmark_tags,
    normalize_tags,
    note_tags,
    paste_tags,
    serialize_tags,
)
from app.urls import BOOKMARK_URL_LIMIT, normalize_external_url

logger = logging.getLogger(__name__)

PROFILE_IMPORT_LIMIT = 25_000_000
PROFILE_ARCHIVE_VERSION = 2
PROFILE_SUPPORTED_ARCHIVE_VERSIONS = (1, 2)
PROFILE_IMPORT_MAX_ITEMS_PER_SECTION = 1000
PROFILE_IMPORT_MAX_REVISIONS_PER_PASTE = 200
PROFILE_IMPORT_MAX_TOTAL_REVISIONS = 5000
PROFILE_IMPORT_MAX_EXPIRE_VIEWS = 1_000_000
PROFILE_EXPORT_SECTIONS = ("all", "saved", "shared", "bookmarks", "notes", "links")
PROFILE_EXPORT_EXCLUDED_FIELDS = (
    "edit_key",
    "encryption_key",
    "view_count",
    "last_viewed_at",
    "owner_id",
    "collaborator_memberships",
)


@dataclass
class ProfileImportReport:
    imported: int = 0
    skipped: int = 0
    duplicates: int = 0
    conflicts: int = 0


def normalize_profile_transfer_section(value: str | None) -> str | None:
    candidate = (value or "").strip().lower()
    return candidate if candidate in PROFILE_EXPORT_SECTIONS else None

def _serialize_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()

def _parse_archive_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    try:
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None

def _is_int_value(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)

def _parse_optional_text(value: object, *, max_length: int | None = None) -> tuple[bool, str | None]:
    if value is None:
        return True, None
    if not isinstance(value, str):
        return False, None
    cleaned = value.strip()
    if max_length is not None:
        cleaned = cleaned[:max_length]
    return True, cleaned or None

def _parse_required_text(value: object) -> tuple[bool, str]:
    if not isinstance(value, str):
        return False, ""
    return True, value

def _parse_import_tags(value: object) -> tuple[bool, list[str]]:
    if value is None:
        return True, []
    if isinstance(value, str):
        return True, normalize_tags(value)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return True, normalize_tags(" ".join(value))
    return False, []

def _parse_import_bool(value: object) -> tuple[bool, bool]:
    if value is None:
        return True, False
    if isinstance(value, bool):
        return True, value
    return False, False

def _parse_expire_at(value: object) -> tuple[bool, datetime | None]:
    if value is None or value == "":
        return True, None
    if not isinstance(value, str):
        return False, None
    parsed = _parse_archive_datetime(value)
    if parsed is None:
        return False, None
    return True, parsed

def _parse_expire_after_views(value: object) -> tuple[bool, int | None]:
    if value is None:
        return True, None
    if not _is_int_value(value) or value < 1 or value > PROFILE_IMPORT_MAX_EXPIRE_VIEWS:
        return False, None
    return True, value

def _parse_import_stickers(value: object) -> tuple[bool, list[str]]:
    if value is None:
        return True, []
    if not isinstance(value, list):
        return False, []
    cleaned: list[str] = []
    for item in value:
        if not isinstance(item, str):
            return False, []
        text = item.strip()[:MAX_STICKER_LENGTH]
        if text:
            cleaned.append(text)
        if len(cleaned) >= MAX_STICKERS_PER_PASTE:
            break
    return True, cleaned

def _parse_revision_number(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            number = int(stripped)
            return number if number > 0 else None
    return None

def _export_revision_data(revision: PasteRevision) -> dict[str, object]:
    return {
        "revision_number": revision.revision_number,
        "event": revision.event,
        "title": revision.title,
        "content": revision.content,
        "syntax": revision.syntax,
        "view_mode": revision.view_mode,
        "editor_username": revision.editor.username if revision.editor else None,
        "created_at": _serialize_datetime(revision.created_at),
    }

def _export_paste_links(paste: Paste) -> list[str]:
    if bool(paste.is_encrypted) or paste.view_mode != "markdown":
        return []
    return extract_wiki_links(paste.content)

def _export_paste_stickers(paste: Paste) -> list[str]:
    if bool(paste.is_encrypted):
        return []
    return [sticker.text for sticker in paste.stickers]

def _export_paste_data(paste: Paste) -> dict[str, object]:
    revisions = sorted(paste.revisions, key=lambda item: item.revision_number)
    return {
        "slug": paste.slug,
        "title": paste.title,
        "content": paste.content,
        "syntax": paste.syntax,
        "view_mode": paste.view_mode,
        "is_url": paste.is_url,
        "is_encrypted": bool(paste.is_encrypted),
        "visibility": paste_visibility(paste),
        "tags": paste_tags(paste),
        "stickers": _export_paste_stickers(paste),
        "links": _export_paste_links(paste),
        "expire_at": _serialize_datetime(paste.expire_at),
        "expire_after_views": paste.expire_after_views,
        "creator_username": paste.creator.username if paste.creator else None,
        "last_editor_username": paste.last_editor.username if paste.last_editor else None,
        "created_at": _serialize_datetime(paste.created_at),
        "updated_at": _serialize_datetime(paste.updated_at),
        "revisions": [_export_revision_data(revision) for revision in revisions],
    }

def _export_bookmark_data(bookmark: Bookmark) -> dict[str, object]:
    return {
        "title": bookmark.title,
        "url": bookmark.url,
        "description": bookmark.description,
        "tags": bookmark_tags(bookmark),
        "created_at": _serialize_datetime(bookmark.created_at),
        "updated_at": _serialize_datetime(bookmark.updated_at),
    }

def _export_note_data(note: Note) -> dict[str, object]:
    return {
        "title": note.title,
        "content": note.content,
        "tags": note_tags(note),
        "created_at": _serialize_datetime(note.created_at),
        "updated_at": _serialize_datetime(note.updated_at),
    }

def build_profile_export_payload(session: Session, current_user: User, section: str) -> dict[str, object]:
    owned_pastes = session.scalars(
        select(Paste)
        .options(
            joinedload(Paste.creator),
            joinedload(Paste.last_editor),
            selectinload(Paste.revisions).joinedload(PasteRevision.editor),
            selectinload(Paste.stickers),
        )
        .where(Paste.owner_id == current_user.id, *active_paste_conditions())
        .order_by(Paste.updated_at.desc(), Paste.created_at.desc())
    ).all()
    shared_memberships = session.scalars(
        select(PasteCollaborator)
        .options(
            joinedload(PasteCollaborator.paste).joinedload(Paste.creator),
            joinedload(PasteCollaborator.paste).joinedload(Paste.last_editor),
            joinedload(PasteCollaborator.paste).selectinload(Paste.revisions).joinedload(PasteRevision.editor),
            joinedload(PasteCollaborator.paste).selectinload(Paste.stickers),
        )
        .where(PasteCollaborator.user_id == current_user.id)
        .order_by(PasteCollaborator.joined_at.desc())
    ).all()
    shared_pastes = [
        membership.paste
        for membership in shared_memberships
        if membership.paste is not None
        and membership.paste.owner_id != current_user.id
        and not is_paste_expired(membership.paste)
    ]
    bookmarks = session.scalars(
        select(Bookmark)
        .where(Bookmark.user_id == current_user.id)
        .order_by(Bookmark.updated_at.desc(), Bookmark.created_at.desc())
    ).all()
    notes = session.scalars(
        select(Note)
        .where(Note.user_id == current_user.id)
        .order_by(Note.updated_at.desc(), Note.created_at.desc())
    ).all()

    saved_pastes = [paste for paste in owned_pastes if not paste.is_url and paste.view_mode != "link"]
    link_pastes = [paste for paste in owned_pastes if paste.is_url or paste.view_mode == "link"]
    sections = {
        "saved": [_export_paste_data(paste) for paste in saved_pastes],
        "shared": [_export_paste_data(paste) for paste in shared_pastes],
        "bookmarks": [_export_bookmark_data(bookmark) for bookmark in bookmarks],
        "notes": [_export_note_data(note) for note in notes],
        "links": [_export_paste_data(paste) for paste in link_pastes],
    }
    exported_sections = sections if section == "all" else {section: sections.get(section, [])}
    return {
        "app": "rivulet-bin",
        "version": PROFILE_ARCHIVE_VERSION,
        "section": section,
        "exported_at": _serialize_datetime(datetime.now(timezone.utc)),
        "user": {
            "username": current_user.username,
            "preferred_language": normalize_language(current_user.preferred_language),
            "theme_preference": normalize_theme_preference(current_user.theme_preference),
            "pygments_theme": normalize_pygments_theme(current_user.pygments_theme),
        },
        "sections": exported_sections,
        "manifest": {
            "excluded": list(PROFILE_EXPORT_EXCLUDED_FIELDS),
            "notes": {
                "encryption_key": (
                    "Encrypted pastes are exported as ciphertext only. The AES-GCM key lives in the "
                    "URL fragment, is never stored on the server, and is not part of this archive."
                ),
                "edit_key": (
                    "Edit keys are secrets and are not exported. Restored items receive new edit keys."
                ),
                "shared": (
                    "Shared pastes are restored as shared copies without transferring ownership."
                ),
                "view_state": (
                    "View counts and last-viewed timestamps are not exported; imported pastes start at "
                    "view_count 0. expire_at and expire_after_views are restored, and entries with "
                    "invalid or already elapsed expiry are skipped."
                ),
                "duplicates": (
                    "Re-importing skips items that already exist for you (same paste slug, bookmark URL, "
                    "or note title and content). Slugs owned by another user are imported under a new slug."
                ),
            },
        },
    }

def _restore_paste_revisions(
    session: Session,
    paste: Paste,
    revisions_payload: object,
    current_user: User,
    settings: Settings,
    report: ProfileImportReport,
    revision_budget: dict[str, int],
) -> None:
    def _record_initial_revision() -> None:
        if revision_budget["remaining"] <= 0:
            report.skipped += 1
            return
        record_revision(session, paste, current_user, event="created")
        revision_budget["remaining"] -= 1

    if not isinstance(revisions_payload, list):
        _record_initial_revision()
        return

    candidates: list[tuple[int, dict]] = []
    for raw_revision in revisions_payload:
        if not isinstance(raw_revision, dict):
            report.skipped += 1
            continue
        revision_number = _parse_revision_number(raw_revision.get("revision_number"))
        if revision_number is None:
            report.skipped += 1
            continue
        candidates.append((revision_number, raw_revision))
    candidates.sort(key=lambda item: item[0])

    seen_numbers: set[int] = set()
    restored = 0
    for revision_number, raw_revision in candidates:
        if revision_number in seen_numbers:
            report.skipped += 1
            continue
        if restored >= PROFILE_IMPORT_MAX_REVISIONS_PER_PASTE or revision_budget["remaining"] <= 0:
            report.skipped += 1
            continue
        raw_content = raw_revision.get("content")
        if raw_content is None:
            content = paste.content
        elif isinstance(raw_content, str):
            content = raw_content
        else:
            report.skipped += 1
            continue
        if len(content) > settings.max_content_size:
            report.skipped += 1
            continue
        title_ok, title = _parse_optional_text(raw_revision.get("title"), max_length=120)
        if not title_ok:
            report.skipped += 1
            continue
        raw_event = raw_revision.get("event")
        if isinstance(raw_event, str) and raw_event.strip().lower() in {"created", "saved", "toggled"}:
            event = raw_event.strip().lower()
        else:
            event = "saved"
        syntax = paste.syntax
        raw_syntax = raw_revision.get("syntax")
        if isinstance(raw_syntax, str):
            candidate_syntax = raw_syntax.strip().lower()
            if candidate_syntax in VALID_SYNTAX_VALUES:
                syntax = candidate_syntax
        view_mode = paste.view_mode
        raw_view_mode = raw_revision.get("view_mode")
        if isinstance(raw_view_mode, str):
            candidate_view_mode = raw_view_mode.strip().lower()
            if candidate_view_mode in VALID_MODE_VALUES:
                view_mode = candidate_view_mode
        raw_editor = raw_revision.get("editor_username")
        editor_id = (
            current_user.id
            if isinstance(raw_editor, str) and raw_editor.strip().lower() == current_user.username
            else None
        )
        revision_created_at = _parse_archive_datetime(raw_revision.get("created_at")) or paste.created_at
        session.add(
            PasteRevision(
                paste_id=paste.id,
                revision_number=revision_number,
                event=event,
                title=title,
                content=content,
                syntax=syntax,
                view_mode=view_mode,
                editor_id=editor_id,
                created_at=revision_created_at,
            )
        )
        seen_numbers.add(revision_number)
        restored += 1
        revision_budget["remaining"] -= 1

    if restored == 0:
        _record_initial_revision()

def _import_paste_items(
    session: Session,
    settings: Settings,
    current_user: User,
    items_payload: object,
    *,
    shared: bool,
    report: ProfileImportReport,
    revision_budget: dict[str, int],
) -> None:
    if not isinstance(items_payload, list):
        return

    for raw_item in items_payload:
        if not isinstance(raw_item, dict):
            report.skipped += 1
            continue

        content_ok, content = _parse_required_text(raw_item.get("content"))
        if not content_ok or not content.strip():
            report.skipped += 1
            continue
        if len(content) > settings.max_content_size:
            report.skipped += 1
            continue

        title_ok, title = _parse_optional_text(raw_item.get("title"), max_length=120)
        if not title_ok:
            report.skipped += 1
            continue
        tags_ok, tags = _parse_import_tags(raw_item.get("tags"))
        if not tags_ok:
            report.skipped += 1
            continue
        encrypted_ok, is_encrypted = _parse_import_bool(raw_item.get("is_encrypted"))
        if not encrypted_ok:
            report.skipped += 1
            continue
        is_url_flag_ok, is_url_flag = _parse_import_bool(raw_item.get("is_url"))
        if not is_url_flag_ok:
            report.skipped += 1
            continue
        raw_links = raw_item.get("links")
        if raw_links is not None and (
            not isinstance(raw_links, list) or not all(isinstance(item, str) for item in raw_links)
        ):
            report.skipped += 1
            continue

        syntax = "auto"
        raw_syntax = raw_item.get("syntax")
        if raw_syntax is not None:
            if not isinstance(raw_syntax, str):
                report.skipped += 1
                continue
            candidate_syntax = raw_syntax.strip().lower()
            syntax = candidate_syntax if candidate_syntax in VALID_SYNTAX_VALUES else "auto"

        view_mode = "link" if is_url_flag else "code"
        raw_view_mode = raw_item.get("view_mode")
        if raw_view_mode is not None:
            if not isinstance(raw_view_mode, str):
                report.skipped += 1
                continue
            candidate_view_mode = raw_view_mode.strip().lower()
            if candidate_view_mode in VALID_MODE_VALUES and candidate_view_mode != "auto":
                view_mode = candidate_view_mode

        if is_encrypted:
            syntax = "text"
            view_mode = "code"
            is_url = False
        elif is_url_flag or view_mode == "link":
            normalized_url = normalize_external_url(content)
            if normalized_url is None:
                report.skipped += 1
                continue
            content = normalized_url
            is_url = True
            view_mode = "link"
        else:
            is_url = False
            if view_mode not in {"code", "markdown"}:
                view_mode = "code"

        expire_ok, expire_at = _parse_expire_at(raw_item.get("expire_at"))
        if not expire_ok:
            report.skipped += 1
            continue
        if expire_at is not None and expire_at <= datetime.now(timezone.utc):
            report.skipped += 1
            continue
        views_ok, expire_after_views = _parse_expire_after_views(raw_item.get("expire_after_views"))
        if not views_ok:
            report.skipped += 1
            continue
        stickers_ok, stickers = _parse_import_stickers(raw_item.get("stickers"))
        if not stickers_ok:
            report.skipped += 1
            continue
        if is_encrypted:
            stickers = []

        raw_visibility = raw_item.get("visibility")
        if raw_visibility is not None and not isinstance(raw_visibility, str):
            report.skipped += 1
            continue
        visibility = normalize_visibility(raw_visibility)

        raw_slug = raw_item.get("slug")
        if raw_slug is not None and not isinstance(raw_slug, str):
            report.skipped += 1
            continue
        desired_slug = normalize_slug(raw_slug or "")
        slug: str | None = None
        slug_conflict = False
        if desired_slug and validate_slug(desired_slug) and desired_slug not in settings.reserved_slugs:
            existing = session.scalar(select(Paste).where(Paste.slug == desired_slug))
            if existing is None:
                slug = desired_slug
            elif is_paste_expired(existing):
                if should_delete_expired_paste(existing):
                    delete_paste_with_links(session, existing, commit=False)
                    slug = desired_slug
                else:
                    slug_conflict = True
            elif is_owner(existing, current_user) or is_collaborator(existing, current_user):
                report.duplicates += 1
                continue
            else:
                slug_conflict = True
        elif desired_slug:
            slug_conflict = True

        if slug is None:
            slug = claim_slug(session, settings, "")
            if slug is None:
                report.skipped += 1
                continue
            if slug_conflict:
                report.conflicts += 1

        created_at = _parse_archive_datetime(raw_item.get("created_at")) or datetime.now(timezone.utc)
        updated_at = _parse_archive_datetime(raw_item.get("updated_at")) or created_at
        paste = Paste(
            slug=slug,
            title=title,
            tags_json=serialize_tags(tags),
            content=content,
            syntax=syntax,
            view_mode=view_mode,
            is_url=is_url,
            is_encrypted=is_encrypted,
            visibility=visibility,
            edit_key=generate_edit_key(),
            view_count=0,
            expire_at=expire_at,
            expire_after_views=expire_after_views,
            owner_id=None if shared else current_user.id,
            creator_id=current_user.id,
            last_editor_id=current_user.id,
            created_at=created_at,
            updated_at=updated_at,
        )
        session.add(paste)
        session.flush()

        if shared:
            session.add(PasteCollaborator(paste_id=paste.id, user_id=current_user.id))
        if view_mode == "markdown" and not is_encrypted:
            sync_wiki_links(session, paste, content)
        if stickers:
            sync_stickers(session, paste, json.dumps(stickers, ensure_ascii=False))
        _restore_paste_revisions(
            session,
            paste,
            raw_item.get("revisions"),
            current_user,
            settings,
            report,
            revision_budget,
        )
        session.flush()
        report.imported += 1

def _import_bookmark_items(
    session: Session,
    current_user: User,
    items_payload: object,
    report: ProfileImportReport,
) -> None:
    if not isinstance(items_payload, list):
        return

    for raw_item in items_payload:
        if not isinstance(raw_item, dict):
            report.skipped += 1
            continue
        raw_url = raw_item.get("url")
        if not isinstance(raw_url, str):
            report.skipped += 1
            continue
        normalized_url = normalize_external_url(raw_url)
        if normalized_url is None or len(normalized_url) > BOOKMARK_URL_LIMIT:
            report.skipped += 1
            continue
        title_ok, title = _parse_optional_text(raw_item.get("title"), max_length=120)
        if not title_ok:
            report.skipped += 1
            continue
        description_ok, description = _parse_optional_text(raw_item.get("description"), max_length=4000)
        if not description_ok:
            report.skipped += 1
            continue
        tags_ok, tags = _parse_import_tags(raw_item.get("tags"))
        if not tags_ok:
            report.skipped += 1
            continue

        existing = session.scalar(
            select(Bookmark).where(
                Bookmark.user_id == current_user.id,
                Bookmark.url == normalized_url,
            )
        )
        if existing is not None:
            report.duplicates += 1
            continue

        created_at = _parse_archive_datetime(raw_item.get("created_at")) or datetime.now(timezone.utc)
        updated_at = _parse_archive_datetime(raw_item.get("updated_at")) or created_at
        session.add(
            Bookmark(
                user_id=current_user.id,
                title=title,
                url=normalized_url,
                description=description,
                tags_json=serialize_tags(tags),
                created_at=created_at,
                updated_at=updated_at,
            )
        )
        session.flush()
        report.imported += 1

def _import_note_items(
    session: Session,
    settings: Settings,
    current_user: User,
    items_payload: object,
    report: ProfileImportReport,
) -> None:
    if not isinstance(items_payload, list):
        return

    for raw_item in items_payload:
        if not isinstance(raw_item, dict):
            report.skipped += 1
            continue
        content_ok, content = _parse_required_text(raw_item.get("content"))
        if not content_ok or not content.strip():
            report.skipped += 1
            continue
        if len(content) > settings.max_content_size:
            report.skipped += 1
            continue
        title_ok, title = _parse_optional_text(raw_item.get("title"), max_length=120)
        if not title_ok:
            report.skipped += 1
            continue
        tags_ok, tags = _parse_import_tags(raw_item.get("tags"))
        if not tags_ok:
            report.skipped += 1
            continue

        existing = session.scalar(
            select(Note).where(
                Note.user_id == current_user.id,
                Note.title == title,
                Note.content == content,
            )
        )
        if existing is not None:
            report.duplicates += 1
            continue

        created_at = _parse_archive_datetime(raw_item.get("created_at")) or datetime.now(timezone.utc)
        updated_at = _parse_archive_datetime(raw_item.get("updated_at")) or created_at
        session.add(
            Note(
                user_id=current_user.id,
                title=title,
                content=content,
                tags_json=serialize_tags(tags),
                created_at=created_at,
                updated_at=updated_at,
            )
        )
        session.flush()
        report.imported += 1

def _validate_archive_envelope(payload: object, language: str) -> tuple[int, dict]:
    if not isinstance(payload, dict):
        raise ValueError(translate(language, "settings.error_file_shape"))
    app_name = payload.get("app")
    if app_name is not None and app_name != "rivulet-bin":
        raise ValueError(translate(language, "settings.error_file_shape"))
    version = payload.get("version", 1)
    if isinstance(version, str) and version.strip().isdigit():
        version = int(version.strip())
    if not _is_int_value(version) or version not in PROFILE_SUPPORTED_ARCHIVE_VERSIONS:
        raise ValueError(translate(language, "settings.error_file_version"))
    sections_payload = payload.get("sections")
    if not isinstance(sections_payload, dict):
        raise ValueError(translate(language, "settings.error_file_shape"))
    for section_name in PROFILE_EXPORT_SECTIONS:
        if section_name == "all" or section_name not in sections_payload:
            continue
        section_value = sections_payload[section_name]
        if not isinstance(section_value, list):
            raise ValueError(translate(language, "settings.error_file_shape"))
        if len(section_value) > PROFILE_IMPORT_MAX_ITEMS_PER_SECTION:
            raise ValueError(translate(language, "settings.error_import_too_many"))
    archive_section = payload.get("section")
    if archive_section is not None and archive_section not in PROFILE_EXPORT_SECTIONS:
        raise ValueError(translate(language, "settings.error_file_shape"))
    user_payload = payload.get("user")
    if user_payload is not None and not isinstance(user_payload, dict):
        raise ValueError(translate(language, "settings.error_file_shape"))
    return version, sections_payload

def import_profile_payload(
    session: Session,
    settings: Settings,
    current_user: User,
    payload: object,
    selected_section: str,
) -> ProfileImportReport:
    language = normalize_language(current_user.preferred_language)
    report = ProfileImportReport()
    try:
        _version, sections_payload = _validate_archive_envelope(payload, language)
        available_sections = (
            [section for section in ("saved", "shared", "bookmarks", "notes", "links") if section in sections_payload]
            if selected_section == "all"
            else [selected_section]
        )
        revision_budget = {"remaining": PROFILE_IMPORT_MAX_TOTAL_REVISIONS}
        for section_name in available_sections:
            raw_section = sections_payload.get(section_name)
            if section_name in {"saved", "links"}:
                _import_paste_items(
                    session,
                    settings,
                    current_user,
                    raw_section,
                    shared=False,
                    report=report,
                    revision_budget=revision_budget,
                )
            elif section_name == "shared":
                _import_paste_items(
                    session,
                    settings,
                    current_user,
                    raw_section,
                    shared=True,
                    report=report,
                    revision_budget=revision_budget,
                )
            elif section_name == "bookmarks":
                _import_bookmark_items(session, current_user, raw_section, report)
            elif section_name == "notes":
                _import_note_items(session, settings, current_user, raw_section, report)

        if selected_section == "all":
            user_payload = payload.get("user") if isinstance(payload, dict) else None
            if isinstance(user_payload, dict):
                preferred_language = user_payload.get("preferred_language")
                if isinstance(preferred_language, str) and preferred_language.strip().lower() in SUPPORTED_LANGUAGES:
                    current_user.preferred_language = preferred_language.strip().lower()
                theme_preference = user_payload.get("theme_preference")
                if isinstance(theme_preference, str) and theme_preference.strip().lower() in SUPPORTED_THEME_PREFERENCES:
                    current_user.theme_preference = theme_preference.strip().lower()
                pygments_theme = user_payload.get("pygments_theme")
                if isinstance(pygments_theme, str) and pygments_theme.strip() in PYGMENTS_THEMES:
                    current_user.pygments_theme = pygments_theme.strip()
                session.add(current_user)

        if report.imported <= 0:
            session.rollback()
            return report

        session.flush()
        session.commit()
    except ValueError:
        session.rollback()
        raise
    except Exception as exc:
        session.rollback()
        logger.exception("Profile import failed")
        raise ValueError(translate(language, "settings.error_import_failed")) from exc
    return report


_normalize_profile_transfer_section = normalize_profile_transfer_section
_build_profile_export_payload = build_profile_export_payload
_import_profile_payload = import_profile_payload

__all__ = [
    "BOOKMARK_URL_LIMIT",
    "PROFILE_ARCHIVE_VERSION",
    "PROFILE_EXPORT_EXCLUDED_FIELDS",
    "PROFILE_EXPORT_SECTIONS",
    "PROFILE_IMPORT_LIMIT",
    "PROFILE_IMPORT_MAX_EXPIRE_VIEWS",
    "PROFILE_IMPORT_MAX_ITEMS_PER_SECTION",
    "PROFILE_IMPORT_MAX_REVISIONS_PER_PASTE",
    "PROFILE_IMPORT_MAX_TOTAL_REVISIONS",
    "PROFILE_SUPPORTED_ARCHIVE_VERSIONS",
    "ProfileImportReport",
    "_build_profile_export_payload",
    "_import_bookmark_items",
    "_import_note_items",
    "_import_paste_items",
    "_import_profile_payload",
    "_normalize_profile_transfer_section",
    "_parse_archive_datetime",
    "_parse_expire_after_views",
    "_parse_expire_at",
    "_parse_import_bool",
    "_parse_import_stickers",
    "_parse_import_tags",
    "_parse_optional_text",
    "_parse_required_text",
    "_parse_revision_number",
    "_restore_paste_revisions",
    "_serialize_datetime",
    "_validate_archive_envelope",
    "build_profile_export_payload",
    "import_profile_payload",
    "normalize_profile_transfer_section",
]
