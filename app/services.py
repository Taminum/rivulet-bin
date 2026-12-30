from __future__ import annotations

import calendar
import hashlib
import logging
import re
import secrets
import time
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode, urlparse

from fastapi import HTTPException, Request, status
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape
from sqlalchemy import and_, delete, event, false, func, not_, or_, select, true, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session, joinedload

from app.access import (
    DEFAULT_VISIBILITY,
    active_paste_conditions,
    can_delete_paste,
    can_read_paste,
    has_edit_access,
    has_valid_edit_key,
    is_collaborator,
    is_owner,
    is_paste_expired,
    is_privileged_reader,
    is_time_expired,
    normalize_visibility,
    paste_visibility,
    remaining_views,
)
from app.config import Settings
from app.database import engine as _database_engine
from app.i18n import (
    calendar_label,
    calendar_weekdays,
    client_messages,
    expire_options as translated_expire_options,
    language_options,
    mode_options as translated_mode_options,
    normalize_language,
    normalize_theme_preference,
    syntax_options as translated_syntax_options,
    theme_options as translated_theme_options,
    translate,
    visibility_options as translated_visibility_options,
)
from app.lifecycle import (
    delete_paste_with_links as _delete_paste_with_links,
    should_delete_expired_paste as _should_delete_expired_paste,
)
from app.models import (
    Bookmark,
    Note,
    Paste,
    PasteCollaborator,
    PasteLink,
    PasteRevision,
    User,
)
from app.paths import STATIC_DIRECTORY, TEMPLATES_DIRECTORY
from app.rendering import (
    DEFAULT_PYGMENTS_THEME,
    PYGMENTS_THEMES,
    normalize_pygments_theme,
    normalize_slug,
    pygments_theme_css,
    render_code_lines,
    render_markdown,
    render_preview_html,
)
from app.security import (
    LANGUAGE_COOKIE_NAME,
    THEME_COOKIE_NAME,
    as_utc as _as_utc,
    current_user as _current_user,
    public_url as _public_url,
    read_history_cookie as _read_history_cookie,
)
from app.syntaxes import VALID_MODE_VALUES, VALID_SYNTAX_VALUES
from app.tags import (
    bookmark_tags as _bookmark_tags,
    deserialize_tags as _deserialize_tags,
    format_tags_input as _format_tags_input,
    normalize_tag as _normalize_tag,
    note_tags as _note_tags,
    paste_tags as _paste_tags,
)
from app.task_lists import parse_task_items
from app.urls import normalize_external_url
from app.validation import (
    ValidationIssue,
    detect_syntax,
)

logger = logging.getLogger(__name__)

templates = Jinja2Templates(directory=str(TEMPLATES_DIRECTORY))

PROFILE_PAGE_SIZE = 24

ACCOUNT_SORT_VALUES = ("updated", "created", "title")
DEFAULT_ACCOUNT_SORT = "updated"

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,32}$")

PUBLIC_SEARCH_QUERY_MAX_LENGTH = 200

PUBLIC_SEARCH_RESULT_LIMIT = 50

NOTE_INLINE_TOKEN_RE = re.compile(
    r"https?://[^\s<]+|(?<![\w/])/(?:[A-Za-z0-9][\w-]*)(?:/(?:[A-Za-z0-9][\w-]*))*"
)

ACCOUNT_NOTICE_KEYS = {
    "bookmark_created": "notice.bookmark_created",
    "bookmark_updated": "notice.bookmark_updated",
    "bookmark_deleted": "notice.bookmark_deleted",
    "bookmark_tags_updated": "notice.bookmark_tags_updated",
    "note_created": "notice.note_created",
    "note_updated": "notice.note_updated",
    "note_deleted": "notice.note_deleted",
    "note_tags_updated": "notice.note_tags_updated",
    "settings_updated": "notice.settings_updated",
    "import_completed": "notice.import_completed",
    "password_updated": "notice.password_updated",
}

WRITE_RETRY_ATTEMPTS = 5
WRITE_RETRY_BASE_DELAY = 0.03


def compute_asset_version(static_directory: Path | None = None) -> str:
    """Content fingerprint of the static bundle.

    Workers started at different times (or restarted) compute the same value
    for the same files, so cache-busting URLs and the service worker cache
    name stay stable across the whole deployment until an asset changes.
    """
    root = static_directory or STATIC_DIRECTORY
    digest = hashlib.sha256()
    if root.is_dir():
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root).as_posix()
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()[:12]


@lru_cache(maxsize=1)
def _default_asset_version() -> str:
    return compute_asset_version()


ASSET_VERSION = _default_asset_version()


def _base_context(request: Request, settings: Settings, current_user: User | None = None, **extra):
    language = _resolve_language(request, current_user)
    theme_preference = _resolve_theme_preference(request, current_user)

    def t(key: str, **kwargs: object) -> str:
        return translate(language, key, **kwargs)

    csrf_token = getattr(request.state, "csrf_token", None) or request.cookies.get("csrf_token")
    if not csrf_token:
        csrf_token = secrets.token_hex(32)
        request.state.csrf_token = csrf_token

    return {
        "request": request,
        "site_name": settings.site_name,
        "tagline": settings.tagline or translate(language, "site.tagline"),
        "asset_version": ASSET_VERSION,
        "current_user": current_user,
        "current_language": language,
        "default_theme_preference": theme_preference,
        "default_palette": "classic",
        "language_options": language_options(),
        "theme_options": translated_theme_options(language),
        "syntax_options": translated_syntax_options(language),
        "mode_options": translated_mode_options(language),
        "expire_options": translated_expire_options(language),
        "visibility_options": translated_visibility_options(language),
        "client_texts": client_messages(language),
        "csrf_token": csrf_token,
        "t": t,
        **extra,
    }


def _render_error_page(
    request: Request,
    settings: Settings,
    *,
    status_code: int,
    title_key: str,
    message_key: str,
) -> HTMLResponse:
    language = _resolve_language(request)
    title = translate(language, title_key)
    return templates.TemplateResponse(
        request=request,
        name="error.html",
        context=_base_context(
            request,
            settings,
            title=title,
            current_user=None,
            error_message=translate(language, message_key),
        ),
        status_code=status_code,
    )


def _resolve_effective_syntax(content: str, syntax: str, mode: str) -> str:
    if syntax != "auto":
        return syntax
    if mode in {"markdown", "link"}:
        return syntax
    detected = detect_syntax(content)
    return detected if detected in VALID_SYNTAX_VALUES else syntax

def _resolve_view_syntax(content: str, syntax: str, mode: str) -> str:
    if mode != "code" or syntax in {"markdown", "text"}:
        return syntax

    if syntax != "auto":
        return syntax

    detected = detect_syntax(content)
    if detected not in VALID_SYNTAX_VALUES:
        return syntax
    return detected

def _viewer_mode_label(view_mode: str, language: str = "en") -> str:
    labels = {
        "code": "mode.code_short",
        "markdown": "mode.markdown",
        "link": "mode.link_short",
    }
    key = labels.get(view_mode)
    if key:
        return translate(language, key)
    return view_mode.capitalize()

def _viewer_syntax_label(syntax: str, resolved_view_syntax: str, view_mode: str) -> str:
    if view_mode == "markdown":
        return "MARKDOWN"
    if view_mode == "link":
        return "TEXT"

    label = resolved_view_syntax if resolved_view_syntax in VALID_SYNTAX_VALUES else syntax
    return (label or "text").upper()

def _build_content_view(
    content: str,
    syntax: str,
    view_mode: str,
    pygments_theme: str = DEFAULT_PYGMENTS_THEME,
    language: str = "en",
) -> dict[str, object]:
    if view_mode == "markdown":
        rendered_markdown = render_markdown(content)
        resolved_view_syntax = "markdown"
        lines = None
    else:
        rendered_markdown = None
        resolved_view_syntax = "text" if view_mode == "link" else _resolve_view_syntax(content, syntax, view_mode)
        lines = render_code_lines(content, resolved_view_syntax, style=pygments_theme)

    return {
        "rendered_markdown": rendered_markdown,
        "lines": lines,
        "resolved_view_syntax": resolved_view_syntax,
        "line_count": max(1, content.count("\n") + 1),
        "content_length": len(content),
        "view_mode_label": _viewer_mode_label(view_mode, language),
        "display_syntax": _viewer_syntax_label(syntax, resolved_view_syntax, view_mode),
    }

_PYGMENTS_PREVIEW_SNIPPET = 'def hello():\n    # the answer\n    return "42"'
_pygments_preview_cache: list[dict[str, object]] | None = None

def _pygments_preview_blocks() -> list[dict[str, object]]:
    global _pygments_preview_cache
    if _pygments_preview_cache is None:
        blocks: list[dict[str, object]] = []
        for name in PYGMENTS_THEMES:
            blocks.append(
                {
                    "name": name,
                    "css": pygments_theme_css(name, scope=f"#pyg-preview-{name}"),
                    "lines": render_code_lines(_PYGMENTS_PREVIEW_SNIPPET, "python", style=name),
                }
            )
        _pygments_preview_cache = blocks
    return _pygments_preview_cache

def _resolve_pygments_theme(current_user: User | None) -> str:
    if current_user is None:
        return DEFAULT_PYGMENTS_THEME
    return normalize_pygments_theme(getattr(current_user, "pygments_theme", None))

def _normalize_account_search(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.split())[:120]


def _normalize_account_sort(value: str | None) -> str:
    candidate = (value or "").strip().lower()
    return candidate if candidate in ACCOUNT_SORT_VALUES else DEFAULT_ACCOUNT_SORT

def _normalize_account_date(value: str | date | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(value.strip(), "%Y-%m-%d").date()
    except ValueError:
        return None

def _normalize_account_month(value: str | date | None, fallback: date | None = None) -> date:
    if isinstance(value, date):
        return value.replace(day=1)
    if isinstance(value, str) and value.strip():
        try:
            return datetime.strptime(value.strip(), "%Y-%m").date().replace(day=1)
        except ValueError:
            pass
    base = fallback or datetime.now(timezone.utc).date()
    return base.replace(day=1)

def _format_account_date(value: date | None) -> str | None:
    return value.isoformat() if value else None

def _format_account_month(value: date | None) -> str | None:
    return value.strftime("%Y-%m") if value else None

def _shift_account_month(month_start: date, delta: int) -> date:
    total_months = month_start.year * 12 + month_start.month - 1 + delta
    year, month_index = divmod(total_months, 12)
    return date(year, month_index + 1, 1)

def _filter_profile_items_by_tag(items: list[dict[str, object]], tag: str | None) -> list[dict[str, object]]:
    if not tag:
        return items
    return [item for item in items if tag in item.get("tags", [])]

def _filter_profile_items_by_search(items: list[dict[str, object]], search_query: str) -> list[dict[str, object]]:
    normalized_search = _normalize_account_search(search_query)
    if not normalized_search:
        return items

    tokens = [token.lower() for token in normalized_search.split()]
    if not tokens:
        return items

    filtered_items: list[dict[str, object]] = []
    for item in items:
        haystack = str(item.get("search_text", "")).lower()
        if all(token in haystack for token in tokens):
            filtered_items.append(item)
    return filtered_items

def _filter_profile_items_by_created_date(items: list[dict[str, object]], created_on: date | None) -> list[dict[str, object]]:
    if created_on is None:
        return items
    return [item for item in items if item.get("created_date") == created_on]

def _validate_editor_options(syntax: str, mode: str, language: str) -> str | None:
    if syntax not in VALID_SYNTAX_VALUES:
        return translate(language, "error.options")
    if mode not in VALID_MODE_VALUES:
        return translate(language, "error.options")
    return None

def _resolve_language(request: Request, current_user: User | None = None) -> str:
    if current_user is not None:
        return normalize_language(getattr(current_user, "preferred_language", None))
    return normalize_language(request.cookies.get(LANGUAGE_COOKIE_NAME))

def _resolve_theme_preference(request: Request, current_user: User | None = None) -> str:
    if current_user is not None:
        return normalize_theme_preference(getattr(current_user, "theme_preference", None))
    return normalize_theme_preference(request.cookies.get(THEME_COOKIE_NAME))

def _normalize_username(value: str) -> str:
    return value.strip().lower()

def _validate_registration_form(username: str, password: str, confirm_password: str, language: str) -> str | None:
    if not USERNAME_RE.fullmatch(username):
        return translate(language, "auth.error_username")
    if len(password) < 8:
        return translate(language, "auth.error_password_length")
    if password != confirm_password:
        return translate(language, "auth.error_password_mismatch")
    return None

def _render_auth_page(
    request: Request,
    settings: Settings,
    title: str,
    auth_mode: str,
    form_values: dict[str, str],
    next_path: str,
    error: str | None = None,
    current_user: User | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="auth.html",
        context=_base_context(
            request,
            settings,
            title=title,
            current_user=current_user,
            auth_mode=auth_mode,
            form_values=form_values,
            next_path=next_path,
            error=error,
        ),
        status_code=status_code,
    )

LIKE_ESCAPE_CHAR = "!"

if _database_engine.dialect.name == "sqlite":

    @event.listens_for(_database_engine, "connect")
    def _configure_sqlite_unicode_lower(dbapi_connection, _connection_record) -> None:
        dbapi_connection.create_function(
            "lower",
            1,
            lambda value: value.casefold() if isinstance(value, str) else value,
            deterministic=True,
        )


def _like_escape(value: str) -> str:
    return (
        value.replace(LIKE_ESCAPE_CHAR, LIKE_ESCAPE_CHAR * 2)
        .replace("%", f"{LIKE_ESCAPE_CHAR}%")
        .replace("_", f"{LIKE_ESCAPE_CHAR}_")
    )


def _like_contains(value: str) -> str:
    return f"%{_like_escape(value)}%"


def _account_tab_model(tab: str):
    if tab == "bookmarks":
        return Bookmark
    if tab == "notes":
        return Note
    return Paste


def _account_sort_columns(tab: str, model, sort: str):
    normalized_sort = _normalize_account_sort(sort)
    if tab == "bookmarks":
        if normalized_sort == "created":
            return (Bookmark.created_at.desc(), Bookmark.updated_at.desc())
        if normalized_sort == "title":
            return (func.lower(func.coalesce(Bookmark.title, Bookmark.url)).asc(), Bookmark.created_at.desc())
        return (Bookmark.updated_at.desc(), Bookmark.created_at.desc())
    if tab == "notes":
        if normalized_sort == "created":
            return (Note.created_at.desc(), Note.updated_at.desc())
        if normalized_sort == "title":
            return (func.lower(func.coalesce(Note.title, Note.content)).asc(), Note.created_at.desc())
        return (Note.updated_at.desc(), Note.created_at.desc())
    if tab == "shared":
        if normalized_sort == "created":
            return (Paste.created_at.desc(), Paste.updated_at.desc())
        if normalized_sort == "title":
            return (func.lower(func.coalesce(Paste.title, Paste.slug)).asc(), Paste.created_at.desc())
        return (PasteCollaborator.joined_at.desc(),)
    if normalized_sort == "created":
        return (Paste.created_at.desc(), Paste.updated_at.desc())
    if normalized_sort == "title":
        return (func.lower(func.coalesce(Paste.title, Paste.slug)).asc(), Paste.created_at.desc())
    return (Paste.updated_at.desc(), Paste.created_at.desc())


def _account_tab_select(tab: str, user_id: int, *, columns=None, sort: str = DEFAULT_ACCOUNT_SORT):
    if tab == "bookmarks":
        stmt = select(*(columns or [Bookmark])).where(Bookmark.user_id == user_id)
        return stmt, _account_sort_columns(tab, Bookmark, sort), Bookmark
    if tab == "notes":
        stmt = select(*(columns or [Note])).where(Note.user_id == user_id)
        return stmt, _account_sort_columns(tab, Note, sort), Note
    link_condition = or_(Paste.is_url == true(), Paste.view_mode == "link")
    saved_condition = and_(
        or_(Paste.is_url.is_(None), Paste.is_url == false()),
        or_(Paste.view_mode.is_(None), Paste.view_mode != "link"),
    )
    if tab == "links":
        stmt = select(*(columns or [Paste])).where(
            Paste.owner_id == user_id,
            *active_paste_conditions(),
            link_condition,
        )
        return stmt, _account_sort_columns(tab, Paste, sort), Paste
    if tab == "shared":
        stmt = (
            select(*(columns or [Paste]))
            .join(PasteCollaborator, PasteCollaborator.paste_id == Paste.id)
            .where(
                PasteCollaborator.user_id == user_id,
                or_(Paste.owner_id.is_(None), Paste.owner_id != user_id),
                *active_paste_conditions(),
            )
        )
        return stmt, _account_sort_columns(tab, Paste, sort), Paste
    stmt = select(*(columns or [Paste])).where(
        Paste.owner_id == user_id,
        *active_paste_conditions(),
        saved_condition,
    )
    return stmt, _account_sort_columns(tab, Paste, sort), Paste


def _account_search_token_condition(tab: str, token: str):
    pattern = _like_contains(token)
    if tab in {"saved", "links", "shared"}:
        return or_(
            Paste.title.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
            Paste.slug.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
            Paste.tags_json.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
            Paste.creator.has(User.username.ilike(pattern, escape=LIKE_ESCAPE_CHAR)),
            Paste.last_editor.has(User.username.ilike(pattern, escape=LIKE_ESCAPE_CHAR)),
            and_(
                or_(Paste.is_encrypted.is_(None), Paste.is_encrypted == false()),
                Paste.content.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
            ),
        )
    if tab == "bookmarks":
        return or_(
            Bookmark.title.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
            Bookmark.url.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
            Bookmark.description.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
            Bookmark.tags_json.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
        )
    return or_(
        Note.title.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
        Note.content.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
        Note.tags_json.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
    )


def _account_search_condition(tab: str, query: str):
    tokens = [token for token in query.split() if token]
    if not tokens:
        return true()
    return and_(*[_account_search_token_condition(tab, token) for token in tokens])


def _account_tag_condition(model, tag: str):
    pattern = f'%"{_like_escape(tag)}"%'
    return model.tags_json.ilike(pattern, escape=LIKE_ESCAPE_CHAR)


def _account_date_conditions(model, day: date) -> tuple:
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    return (model.created_at >= start, model.created_at < end)


def _count_account_tab(session: Session, tab: str, user_id: int) -> int:
    model = _account_tab_model(tab)
    stmt, _, _ = _account_tab_select(tab, user_id, columns=[func.count(model.id)])
    return int(session.scalar(stmt) or 0)


def _account_lightweight_items(
    session: Session,
    tab: str,
    user_id: int,
    *,
    search_query: str,
    tag: str | None = None,
) -> list[dict[str, object]]:
    model = _account_tab_model(tab)
    stmt, _, _ = _account_tab_select(tab, user_id, columns=[model.tags_json, model.created_at])
    conditions = []
    if search_query:
        conditions.append(_account_search_condition(tab, search_query))
    if tag:
        conditions.append(_account_tag_condition(model, tag))
    if conditions:
        stmt = stmt.where(*conditions)
    rows = session.execute(stmt).all()
    return [
        {
            "tags": _deserialize_tags(tags_json),
            "created_date": _item_created_date(created_at),
        }
        for tags_json, created_at in rows
    ]


def _account_pagination(
    request: Request,
    tab: str,
    *,
    page: int,
    total_pages: int,
    total_count: int,
    tag: str | None,
    search_query: str | None,
    created: date | None,
    month: date | None,
    sort: str | None = None,
) -> dict[str, object]:
    def page_url(number: int) -> str:
        return _build_account_redirect_url(
            request,
            tab,
            tag=tag,
            search_query=search_query,
            created=created,
            month=month,
            page=number,
            sort=sort,
        )

    numbers: list[int | None] = []
    if total_pages <= 7:
        numbers = list(range(1, total_pages + 1))
    else:
        candidates = sorted({1, total_pages, page - 1, page, page + 1})
        previous: int | None = None
        for number in candidates:
            if not 1 <= number <= total_pages:
                continue
            if previous is not None and number - previous > 1:
                numbers.append(None)
            numbers.append(number)
            previous = number

    pages = [
        {"ellipsis": True}
        if number is None
        else {"number": number, "url": page_url(number), "is_current": number == page}
        for number in numbers
    ]
    return {
        "page": page,
        "total_pages": total_pages,
        "total_count": total_count,
        "page_size": PROFILE_PAGE_SIZE,
        "previous_url": page_url(page - 1) if page > 1 else None,
        "next_url": page_url(page + 1) if page < total_pages else None,
        "pages": pages,
    }


def _account_recent_items(
    request: Request,
    session: Session,
    settings: Settings,
    current_user: User,
    language: str,
) -> list[dict[str, object]]:
    entries: list[dict[str, object]] = []
    recent_pastes = session.scalars(
        select(Paste)
        .where(Paste.owner_id == current_user.id, *active_paste_conditions())
        .order_by(Paste.updated_at.desc(), Paste.created_at.desc())
        .limit(5)
    ).all()
    for paste in recent_pastes:
        is_link = bool(paste.is_url or paste.view_mode == "link")
        external_url = _profile_preview_url(paste) if is_link else None
        if is_link:
            url = external_url or _build_account_redirect_url(request, "links")
        elif paste.slug in settings.reserved_slugs:
            url = request.url_for("raw_paste", slug=paste.slug).path
        else:
            url = request.url_for("view_paste", slug=paste.slug).path
        entries.append(
            {
                "kind": "paste",
                "kind_label": translate(language, "account.recent_paste"),
                "title": _truncate_text(paste.title or paste.slug, 64),
                "url": url,
                "external": bool(external_url),
                "updated_at": paste.updated_at,
            }
        )
    recent_bookmarks = session.scalars(
        select(Bookmark)
        .where(Bookmark.user_id == current_user.id)
        .order_by(Bookmark.updated_at.desc(), Bookmark.created_at.desc())
        .limit(5)
    ).all()
    for bookmark in recent_bookmarks:
        safe_url = normalize_external_url(bookmark.url)
        entries.append(
            {
                "kind": "bookmark",
                "kind_label": translate(language, "account.recent_bookmark"),
                "title": _truncate_text(_bookmark_display_title(bookmark), 64),
                "url": safe_url or _build_account_redirect_url(request, "bookmarks"),
                "external": bool(safe_url),
                "updated_at": bookmark.updated_at,
            }
        )
    recent_notes = session.scalars(
        select(Note)
        .where(Note.user_id == current_user.id)
        .order_by(Note.updated_at.desc(), Note.created_at.desc())
        .limit(5)
    ).all()
    for note in recent_notes:
        entries.append(
            {
                "kind": "note",
                "kind_label": translate(language, "account.recent_note"),
                "title": _truncate_text(_note_display_title(note, language), 64),
                "url": _build_account_redirect_url(request, "notes", note_edit=note.id),
                "external": False,
                "updated_at": note.updated_at,
            }
        )
    entries.sort(
        key=lambda entry: _as_utc(entry["updated_at"]) or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    return entries[:5]


def _render_account_page(
    request: Request,
    session: Session,
    settings: Settings,
    current_user: User,
    *,
    active_tab: str,
    active_tag: str | None = None,
    active_search: str | None = None,
    active_created: str | date | None = None,
    active_month: str | date | None = None,
    active_page: int = 1,
    active_sort: str | None = None,
    deleted: str | None = None,
    updated_tags: str | None = None,
    notice: str | None = None,
    bookmark_edit_id: int | None = None,
    note_edit_id: int | None = None,
    bookmark_form: dict[str, str] | None = None,
    bookmark_error: str | None = None,
    note_form: dict[str, str] | None = None,
    note_error: str | None = None,
    settings_form: dict[str, str] | None = None,
    settings_error: str | None = None,
    import_form: dict[str, str] | None = None,
    import_error: str | None = None,
    imported_count: int | None = None,
    import_skipped: int | None = None,
    import_duplicates: int | None = None,
    import_conflicts: int | None = None,
    password_error: str | None = None,
    account_delete_error: str | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    language = _resolve_language(request, current_user)

    def tr(key: str, **kwargs: object) -> str:
        return translate(language, key, **kwargs)

    normalized_tab = _normalize_account_tab(active_tab)
    normalized_tag = _normalize_tag(active_tag or "")
    normalized_search = _normalize_account_search(active_search)
    normalized_created = _normalize_account_date(active_created)
    normalized_month = _normalize_account_month(active_month, fallback=normalized_created)
    normalized_sort = _normalize_account_sort(active_sort)

    tab_counts = {
        tab_key: _count_account_tab(session, tab_key, current_user.id)
        for tab_key in ("saved", "links", "shared", "bookmarks", "notes")
    }

    profile_items: list[dict[str, object]] = []
    bookmark_items: list[dict[str, object]] = []
    note_items: list[dict[str, object]] = []
    sidebar_tag_items: list[dict[str, object]] = []
    calendar_context: dict[str, object] = {
        "label": "",
        "weekdays": [],
        "weeks": [],
        "previous_url": "#",
        "next_url": "#",
    }
    pagination: dict[str, object] = {
        "page": 1,
        "total_pages": 1,
        "total_count": 0,
        "page_size": PROFILE_PAGE_SIZE,
        "previous_url": None,
        "next_url": None,
        "pages": [],
    }
    profile_count = 0
    current_page = max(1, active_page or 1)
    recent_items: list[dict[str, object]] = []
    has_active_filters = bool(normalized_search or normalized_tag or normalized_created)

    if normalized_tab != "settings":
        tab_model = _account_tab_model(normalized_tab)
        sidebar_rows = _account_lightweight_items(
            session,
            normalized_tab,
            current_user.id,
            search_query=normalized_search,
        )
        sidebar_tag_items = _account_tag_summary(
            request,
            sidebar_rows,
            normalized_tab,
            search_query=normalized_search,
            active_tag=normalized_tag,
            active_date=normalized_created,
            active_month=normalized_month,
            sort=normalized_sort,
        )
        calendar_rows = _account_lightweight_items(
            session,
            normalized_tab,
            current_user.id,
            search_query=normalized_search,
            tag=normalized_tag,
        )
        calendar_context = _account_calendar_context(
            request,
            calendar_rows,
            normalized_tab,
            search_query=normalized_search,
            active_tag=normalized_tag,
            active_date=normalized_created,
            active_month=normalized_month,
            language=language,
            sort=normalized_sort,
        )

        conditions = []
        if normalized_search:
            conditions.append(_account_search_condition(normalized_tab, normalized_search))
        if normalized_tag:
            conditions.append(_account_tag_condition(tab_model, normalized_tag))
        if normalized_created:
            conditions.extend(_account_date_conditions(tab_model, normalized_created))

        count_stmt, _, _ = _account_tab_select(
            normalized_tab,
            current_user.id,
            columns=[func.count(tab_model.id)],
        )
        if conditions:
            count_stmt = count_stmt.where(*conditions)
        profile_count = int(session.scalar(count_stmt) or 0)
        total_pages = max(1, (profile_count + PROFILE_PAGE_SIZE - 1) // PROFILE_PAGE_SIZE)
        current_page = min(current_page, total_pages)
        pagination = _account_pagination(
            request,
            normalized_tab,
            page=current_page,
            total_pages=total_pages,
            total_count=profile_count,
            tag=normalized_tag,
            search_query=normalized_search,
            created=normalized_created,
            month=normalized_month,
            sort=normalized_sort,
        )

        if profile_count:
            items_stmt, order_columns, _ = _account_tab_select(
                normalized_tab,
                current_user.id,
                sort=normalized_sort,
            )
            if normalized_tab in {"saved", "links", "shared"}:
                items_stmt = items_stmt.options(
                    joinedload(Paste.creator),
                    joinedload(Paste.last_editor),
                    joinedload(Paste.stickers),
                )
            if conditions:
                items_stmt = items_stmt.where(*conditions)
            page_rows = session.scalars(
                items_stmt.order_by(*order_columns)
                .limit(PROFILE_PAGE_SIZE)
                .offset((current_page - 1) * PROFILE_PAGE_SIZE)
            ).unique().all()
            if normalized_tab in {"saved", "links", "shared"}:
                revision_counts = _paste_revision_counts(session, [paste.id for paste in page_rows])
                profile_items = _profile_items(
                    request,
                    page_rows,
                    current_user,
                    shared=normalized_tab == "shared",
                    language=language,
                    settings=settings,
                    active_tab=normalized_tab,
                    active_tag=normalized_tag,
                    active_search=normalized_search,
                    active_created=normalized_created,
                    active_month=normalized_month,
                    page=current_page,
                    active_sort=normalized_sort,
                    revision_counts=revision_counts,
                )
            elif normalized_tab == "bookmarks":
                bookmark_items = _bookmark_items(
                    request,
                    page_rows,
                    normalized_tag,
                    normalized_search,
                    normalized_created,
                    normalized_month,
                    language=language,
                    page=current_page,
                    active_sort=normalized_sort,
                )
            else:
                note_items = _note_items(
                    request,
                    page_rows,
                    normalized_tag,
                    normalized_search,
                    normalized_created,
                    normalized_month,
                    language=language,
                    page=current_page,
                    active_sort=normalized_sort,
                )
        if not has_active_filters and current_page == 1:
            recent_items = _account_recent_items(request, session, settings, current_user, language)

    bookmark_form_id = _coerce_identifier((bookmark_form or {}).get("id"))
    note_form_id = _coerce_identifier((note_form or {}).get("id"))
    bookmark_edit_target = None
    note_edit_target = None

    if normalized_tab == "bookmarks" and bookmark_edit_id is not None:
        bookmark_edit_target = _get_bookmark_or_404(session, bookmark_edit_id, current_user)
    elif bookmark_form_id is not None:
        bookmark_edit_target = _get_bookmark_or_404(session, bookmark_form_id, current_user)

    if normalized_tab == "notes" and note_edit_id is not None:
        note_edit_target = _get_note_or_404(session, note_edit_id, current_user)
    elif note_form_id is not None:
        note_edit_target = _get_note_or_404(session, note_form_id, current_user)

    bookmark_form_values = (
        bookmark_form
        if bookmark_form is not None
        else _bookmark_form_state_from_model(bookmark_edit_target)
    )
    note_form_values = (
        note_form
        if note_form is not None
        else _note_form_state_from_model(note_edit_target)
    )
    settings_form_values = settings_form or {
        "preferred_language": normalize_language(current_user.preferred_language),
        "theme_preference": normalize_theme_preference(current_user.theme_preference),
        "pygments_theme": _resolve_pygments_theme(current_user),
    }
    import_form_values = import_form or {"section": "all"}

    active_section_label = {
        "saved": tr("account.section_saved"),
        "links": tr("account.section_links"),
        "shared": tr("account.section_shared"),
        "bookmarks": tr("account.section_bookmarks"),
        "notes": tr("account.section_notes"),
        "settings": tr("account.section_settings"),
    }[normalized_tab]
    create_action = {
        "saved": {"label": tr("account.new_paste"), "url": "/"},
        "links": {"label": tr("account.new_short_link"), "url": "/?mode=link"},
        "shared": {"label": tr("account.new_paste"), "url": "/"},
        "bookmarks": {"label": tr("account.new_bookmark"), "url": "#bookmark-form"},
        "notes": {"label": tr("account.new_note"), "url": "#note-form"},
        "settings": None,
    }[normalized_tab]
    search_placeholder = {
        "saved": tr("account.search_saved"),
        "links": tr("account.search_links"),
        "shared": tr("account.search_shared"),
        "bookmarks": tr("account.search_bookmarks"),
        "notes": tr("account.search_notes"),
        "settings": "",
    }[normalized_tab]
    sort_options = [
        ("updated", tr("account.sort_updated")),
        ("created", tr("account.sort_created")),
        ("title", tr("account.sort_title")),
    ]
    inspector_data: dict[str, dict[str, object]] = {}
    if normalized_tab == "saved":
        for item in profile_items:
            paste = item["paste"]
            slug = paste.slug
            inspector_data[slug] = {
                "title": paste.title or slug,
                "slug": slug,
                "kindClass": item["kind_class"],
                "kindLabel": item["kind_label"],
                "syntax": item["display_syntax"],
                "viewMode": item["view_mode_label"],
                "revisions": item["revision_count"],
                "views": item["view_count"],
                "visibility": item["visibility_label"],
                "updated": item["updated_display"],
                "created": item["created_display"],
                "stickers": item["stickers"],
                "openUrl": item["open_url"],
                "isExternal": item["is_external_open"],
                "editUrl": item["edit_url"],
                "rawUrl": item["raw_url"],
                "pdfUrl": item["pdf_url"],
                "changesUrl": item["changes_url"],
                "tagsValue": (" ".join(f"#{tag}" for tag in item["tags"]) + (" " if item["tags"] else "")),
                "share": {
                    "title": paste.title or slug,
                    "slug": slug,
                    "sub": f"{slug} · {item['display_syntax']} · {item['visibility_label']}",
                    "publicUrl": item["public_url"],
                    "rawUrl": item["raw_url"],
                    "pdfUrl": item["pdf_url"],
                    "editUrl": item["share_edit_url"],
                    "hasRaw": "false" if paste.is_url else "true",
                    "hasPdf": "true",
                    "hasEdit": "true",
                    "encrypted": "true" if paste.is_encrypted else "false",
                },
            }

    return templates.TemplateResponse(
        request=request,
        name="account.html",
        context=_base_context(
            request,
            settings,
            title=tr("site.profile"),
            current_user=current_user,
            account_tab=normalized_tab,
            active_tag=normalized_tag,
            active_search=normalized_search,
            active_created=_format_account_date(normalized_created),
            active_month=_format_account_month(normalized_month),
            active_sort=normalized_sort,
            sort_options=sort_options,
            active_section_label=active_section_label,
            profile_count=profile_count,
            tab_total=tab_counts.get(normalized_tab, 0),
            profile_items=profile_items,
            bookmark_items=bookmark_items,
            note_items=note_items,
            recent_items=recent_items,
            pagination=pagination,
            inspector_data=inspector_data,
            owned_count=tab_counts["saved"],
            short_link_count=tab_counts["links"],
            shared_count=tab_counts["shared"],
            bookmark_count=tab_counts["bookmarks"],
            note_count=tab_counts["notes"],
            saved_tab_url=_account_url(request, "saved", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            links_tab_url=_account_url(request, "links", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            shared_tab_url=_account_url(request, "shared", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            bookmarks_tab_url=_account_url(request, "bookmarks", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            notes_tab_url=_account_url(request, "notes", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            settings_tab_url=_account_url(request, "settings"),
            clear_tag_url=_account_url(request, normalized_tab, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            clear_search_url=_account_url(request, normalized_tab, normalized_tag, created=normalized_created, month=normalized_month, sort=normalized_sort),
            clear_date_url=_account_url(request, normalized_tab, normalized_tag, search_query=normalized_search, month=normalized_month, sort=normalized_sort),
            clear_all_filters_url=_account_url(request, normalized_tab, month=normalized_month, sort=normalized_sort),
            account_message=_account_message(
                language,
                deleted,
                updated_tags,
                notice,
                imported_count,
                import_skipped=import_skipped,
                import_duplicates=import_duplicates,
                import_conflicts=import_conflicts,
            ),
            create_item_label=create_action["label"] if create_action else "",
            create_item_url=create_action["url"] if create_action else "",
            show_create_item_button=create_action is not None,
            show_account_view_toggle=normalized_tab != "settings",
            search_placeholder=search_placeholder,
            calendar_context=calendar_context,
            sidebar_tag_items=sidebar_tag_items,
            has_active_filters=has_active_filters,
            bookmark_dialog_open=bookmark_error is not None or bool(bookmark_form_values["id"]),
            bookmark_form_values=bookmark_form_values,
            bookmark_form_action=(
                f"/account/bookmarks/{bookmark_form_values['id']}"
                if bookmark_form_values["id"]
                else "/account/bookmarks"
            ),
            bookmark_form_mode="edit" if bookmark_form_values["id"] else "create",
            bookmark_cancel_url=_account_url(request, "bookmarks", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            bookmark_error=bookmark_error,
            note_form_values=note_form_values,
            note_form_action=(
                f"/account/notes/{note_form_values['id']}"
                if note_form_values["id"]
                else "/account/notes"
            ),
            note_form_mode="edit" if note_form_values["id"] else "create",
            note_cancel_url=_account_url(request, "notes", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month, sort=normalized_sort),
            note_dialog_open=note_error is not None or bool(note_form_values["id"]),
            note_error=note_error,
            settings_form_values=settings_form_values,
            settings_error=settings_error,
            pygments_theme_previews=_pygments_preview_blocks(),
            import_form_values=import_form_values,
            import_error=import_error,
            password_error=password_error,
            account_delete_error=account_delete_error,
        ),
        status_code=status_code,
    )

def _bookmark_form_state(
    *,
    bookmark_id: int | None = None,
    title: str = "",
    url: str = "",
    description: str = "",
    tags: list[str] | None = None,
) -> dict[str, str]:
    return {
        "id": str(bookmark_id or ""),
        "title": title,
        "url": url,
        "description": description,
        "tags": _format_tags_input(tags or []),
    }

def _bookmark_form_state_from_model(bookmark: Bookmark | None) -> dict[str, str]:
    if bookmark is None:
        return _bookmark_form_state()
    return _bookmark_form_state(
        bookmark_id=bookmark.id,
        title=bookmark.title or "",
        url=bookmark.url,
        description=bookmark.description or "",
        tags=_bookmark_tags(bookmark),
    )

def _note_form_state(
    *,
    note_id: int | None = None,
    title: str = "",
    content: str = "",
    tags: list[str] | None = None,
) -> dict[str, str]:
    return {
        "id": str(note_id or ""),
        "title": title,
        "content": content,
        "tags": _format_tags_input(tags or []),
    }

def _note_form_state_from_model(note: Note | None) -> dict[str, str]:
    if note is None:
        return _note_form_state()
    return _note_form_state(
        note_id=note.id,
        title=note.title or "",
        content=note.content,
        tags=_note_tags(note),
    )

def _build_account_redirect_url(
    request: Request,
    tab: str,
    *,
    notice: str | None = None,
    tag: str | None = None,
    search_query: str | None = None,
    created: str | date | None = None,
    month: str | date | None = None,
    page: int | None = None,
    sort: str | None = None,
    bookmark_edit: int | None = None,
    note_edit: int | None = None,
    deleted: str | None = None,
    updated_tags: str | None = None,
    imported: int | None = None,
    skipped: int | None = None,
    duplicates: int | None = None,
    conflicts: int | None = None,
) -> str:
    params: list[tuple[str, str]] = [("tab", _normalize_account_tab(tab))]
    if tag:
        params.append(("tag", tag))
    normalized_search = _normalize_account_search(search_query)
    if normalized_search:
        params.append(("q", normalized_search))
    normalized_created = _normalize_account_date(created)
    if normalized_created is not None:
        params.append(("created", normalized_created.isoformat()))
    normalized_month = _normalize_account_month(month, fallback=normalized_created)
    if month is not None:
        params.append(("month", normalized_month.strftime("%Y-%m")))
    normalized_sort = _normalize_account_sort(sort)
    if normalized_sort != DEFAULT_ACCOUNT_SORT:
        params.append(("sort", normalized_sort))
    if page is not None and page > 1:
        params.append(("page", str(page)))
    if notice in ACCOUNT_NOTICE_KEYS:
        params.append(("notice", notice))
    for name, value in (
        ("imported", imported),
        ("skipped", skipped),
        ("duplicates", duplicates),
        ("conflicts", conflicts),
    ):
        if value is not None and value >= 0:
            params.append((name, str(value)))
    if bookmark_edit is not None:
        params.append(("bookmark_edit", str(bookmark_edit)))
    if note_edit is not None:
        params.append(("note_edit", str(note_edit)))
    deleted_slug = normalize_slug(deleted or "")
    if deleted_slug:
        params.append(("deleted", deleted_slug))
    updated_slug = normalize_slug(updated_tags or "")
    if updated_slug:
        params.append(("updated_tags", updated_slug))
    return f"{request.url_for('account').path}?{urlencode(params)}"

def _account_tag_links(
    request: Request,
    tab: str,
    tags: list[str],
    *,
    active_tag: str | None,
    search_query: str | None,
    created: date | None,
    month: date | None,
    sort: str | None = None,
) -> list[dict[str, object]]:
    return [
        {
            "tag": tag,
            "is_active": active_tag == tag,
            "url": _build_account_redirect_url(
                request,
                tab,
                tag=tag,
                search_query=search_query,
                created=created,
                month=month,
                sort=sort,
            ),
        }
        for tag in tags
    ]


def _paste_revision_counts(session: Session, paste_ids: list[int]) -> dict[int, int]:
    if not paste_ids:
        return {}
    rows = session.execute(
        select(PasteRevision.paste_id, func.count(PasteRevision.id))
        .where(PasteRevision.paste_id.in_(paste_ids))
        .group_by(PasteRevision.paste_id)
    ).all()
    return {int(paste_id): int(count) for paste_id, count in rows}


_KIND_SYNTAX_LABELS = {
    "python": "Python",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "json": "JSON",
    "yaml": "YAML",
    "bash": "Bash",
    "shell": "Shell",
    "html": "HTML",
    "css": "CSS",
    "sql": "SQL",
    "markdown": "Markdown",
    "text": "Text",
}

_KIND_SYNTAX_SHORT = {
    "python": "PY",
    "javascript": "JS",
    "typescript": "TS",
    "json": "JSON",
    "yaml": "YML",
    "bash": "SH",
    "shell": "SH",
    "html": "HTML",
    "css": "CSS",
    "sql": "SQL",
    "markdown": "MD",
    "text": "TXT",
}


def _profile_kind_class(paste: Paste, resolved_syntax: str) -> str:
    if paste.is_url or paste.view_mode == "link":
        return "link"
    if paste.view_mode == "markdown":
        return "md"
    if resolved_syntax == "python":
        return "py"
    return "neutral"


def _profile_kind_label(paste: Paste, resolved_syntax: str, language: str = "en") -> str:
    if paste.is_url or paste.view_mode == "link":
        return translate(language, "mode.link_short")
    if paste.view_mode == "markdown":
        return "Markdown"
    if resolved_syntax in _KIND_SYNTAX_LABELS:
        return _KIND_SYNTAX_LABELS[resolved_syntax]
    return resolved_syntax.upper() if len(resolved_syntax) <= 4 else resolved_syntax.capitalize()


def _profile_kind_short(paste: Paste, resolved_syntax: str) -> str:
    if paste.is_url or paste.view_mode == "link":
        return "LNK"
    if paste.view_mode == "markdown":
        return "MD"
    if resolved_syntax in _KIND_SYNTAX_SHORT:
        return _KIND_SYNTAX_SHORT[resolved_syntax]
    return resolved_syntax[:4].upper()


def _display_timestamp(value: datetime | None, language: str) -> str:
    if value is None:
        return translate(language, "common.just_now")
    return value.strftime("%Y-%m-%d %H:%M")


def _display_date(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else ""


def _profile_items(
    request: Request,
    pastes: list[Paste],
    current_user: User | None,
    *,
    shared: bool,
    language: str,
    settings: Settings | None = None,
    active_tab: str = "saved",
    active_tag: str | None = None,
    active_search: str | None = None,
    active_created: date | None = None,
    active_month: date | None = None,
    page: int | None = None,
    active_sort: str = DEFAULT_ACCOUNT_SORT,
    revision_counts: dict[int, int] | None = None,
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for paste in pastes:
        resolved_syntax = _profile_resolved_syntax(paste)
        edit_path = request.url_for("edit_paste_form", slug=paste.slug).path
        view_path = request.url_for("view_paste", slug=paste.slug).path
        raw_path = request.url_for("raw_paste", slug=paste.slug).path
        pdf_path = request.url_for("export_pdf", slug=paste.slug).path
        share_edit_url = _public_url(request, settings, edit_path)
        share_edit_url = f"{share_edit_url}?{urlencode({'key': paste.edit_key})}"
        tags = _paste_tags(paste)
        preview_url = _profile_preview_url(paste)
        visibility_value = paste_visibility(paste)
        stickers = [sticker.text for sticker in (paste.stickers or [])]
        items.append(
            {
                "paste": paste,
                "tags": tags,
                "tag_links": _account_tag_links(
                    request,
                    active_tab,
                    tags,
                    active_tag=active_tag,
                    search_query=active_search,
                    created=active_created,
                    month=active_month,
                    sort=active_sort,
                ),
                "created_at": paste.created_at,
                "updated_at": paste.updated_at,
                "created_date": _item_created_date(paste.created_at),
                "date_value": _display_date(paste.created_at),
                "created_display": _display_timestamp(paste.created_at, language),
                "updated_display": _display_timestamp(paste.updated_at, language),
                "public_url": _public_url(request, settings, view_path),
                "raw_url": _public_url(request, settings, raw_path),
                "pdf_url": _public_url(request, settings, pdf_path),
                "view_url": view_path,
                "open_url": preview_url or view_path,
                "is_external_open": bool(preview_url),
                "edit_url": edit_path,
                "share_edit_url": share_edit_url,
                "changes_url": request.url_for("revisions_page", slug=paste.slug).path,
                "preview_kind": _profile_preview_kind(paste, resolved_syntax),
                "preview_text": _profile_preview_text(paste, language),
                "preview_url": preview_url,
                "preview_html": _profile_preview_html(paste, resolved_syntax),
                "preview_label": _profile_preview_label(paste, resolved_syntax, language),
                "display_syntax": _profile_syntax_label(paste, resolved_syntax, language),
                "kind_class": _profile_kind_class(paste, resolved_syntax),
                "kind_label": _profile_kind_label(paste, resolved_syntax, language),
                "kind_short": _profile_kind_short(paste, resolved_syntax),
                "view_mode_label": _viewer_mode_label(paste.view_mode, language),
                "visibility_value": visibility_value,
                "visibility_label": translate(language, f"visibility.{visibility_value}_short"),
                "revision_count": (revision_counts or {}).get(paste.id, 0),
                "view_count": paste.view_count,
                "stickers": stickers,
                "search_text": _search_blob(
                    paste.title,
                    paste.slug,
                    " ".join(tags),
                    paste.creator.username if paste.creator else "",
                    paste.last_editor.username if paste.last_editor else "",
                ),
                "creator_label": _profile_user_label(paste.creator, language),
                "last_editor_label": _profile_user_label(paste.last_editor, language),
                "is_shared": shared,
                "slug_conflict": bool(settings and paste.slug in settings.reserved_slugs),
                "can_manage_tags": _can_user_edit_paste(paste, current_user),
                "can_delete": _can_user_delete_paste(paste, current_user),
            }
        )
    return items

def _bookmark_items(
    request: Request,
    bookmarks: list[Bookmark],
    active_tag: str | None = None,
    active_search: str | None = None,
    active_created: date | None = None,
    active_month: date | None = None,
    *,
    language: str = "en",
    page: int | None = None,
    active_sort: str = DEFAULT_ACCOUNT_SORT,
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for bookmark in bookmarks:
        host = _bookmark_host(bookmark.url)
        tags = _bookmark_tags(bookmark)
        items.append(
            {
                "bookmark": bookmark,
                "tags": tags,
                "tag_links": _account_tag_links(
                    request,
                    "bookmarks",
                    tags,
                    active_tag=active_tag,
                    search_query=active_search,
                    created=active_created,
                    month=active_month,
                    sort=active_sort,
                ),
                "created_at": bookmark.created_at,
                "updated_at": bookmark.updated_at,
                "created_date": _item_created_date(bookmark.created_at),
                "date_value": _display_date(bookmark.created_at),
                "created_display": _display_timestamp(bookmark.created_at, language),
                "updated_display": _display_timestamp(bookmark.updated_at, language),
                "display_title": _bookmark_display_title(bookmark),
                "display_url": _truncate_text(bookmark.url, 88),
                "safe_url": normalize_external_url(bookmark.url),
                "host": host,
                "preview_text": _bookmark_preview_text(bookmark),
                "kind_class": "link",
                "kind_label": translate(language, "account.bookmark"),
                "kind_short": "LNK",
                "search_text": _search_blob(bookmark.title, bookmark.url, bookmark.description, " ".join(tags)),
                "edit_url": _build_account_redirect_url(
                    request,
                    "bookmarks",
                    tag=active_tag,
                    search_query=active_search,
                    created=active_created,
                    month=active_month,
                    page=page,
                    sort=active_sort,
                    bookmark_edit=bookmark.id,
                ),
            }
        )
    return items

def _note_items(
    request: Request,
    notes: list[Note],
    active_tag: str | None = None,
    active_search: str | None = None,
    active_created: date | None = None,
    active_month: date | None = None,
    *,
    language: str = "en",
    page: int | None = None,
    active_sort: str = DEFAULT_ACCOUNT_SORT,
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for note in notes:
        tags = _note_tags(note)
        edit_url = _build_account_redirect_url(
            request,
            "notes",
            tag=active_tag,
            search_query=active_search,
            created=active_created,
            month=active_month,
            page=page,
            sort=active_sort,
            note_edit=note.id,
        )
        items.append(
            {
                "note": note,
                "tags": tags,
                "tag_links": _account_tag_links(
                    request,
                    "notes",
                    tags,
                    active_tag=active_tag,
                    search_query=active_search,
                    created=active_created,
                    month=active_month,
                    sort=active_sort,
                ),
                "created_at": note.created_at,
                "updated_at": note.updated_at,
                "created_date": _item_created_date(note.created_at),
                "date_value": _display_date(note.created_at),
                "created_display": _display_timestamp(note.created_at, language),
                "updated_display": _display_timestamp(note.updated_at, language),
                "display_title": _note_display_title(note, language),
                "preview_text": _excerpt_text(note.content, language=language),
                "preview_html": _note_preview_html(note.content, language=language),
                "content_html": _note_content_html(note.content, language=language),
                "line_count": max(1, note.content.count("\n") + 1),
                "char_count": len(note.content),
                "kind_class": "md",
                "kind_label": translate(language, "account.note"),
                "kind_short": "NOTE",
                "search_text": _search_blob(note.title, note.content, " ".join(tags)),
                "edit_url": edit_url,
                "open_url": edit_url,
            }
        )
    return items

def _profile_preview_kind(paste: Paste, resolved_syntax: str) -> str:
    if paste.is_url or paste.view_mode == "link":
        return "link"
    if paste.view_mode == "markdown":
        return "markdown"
    if resolved_syntax == "text":
        return "text"
    return "code"

def _profile_preview_url(paste: Paste) -> str | None:
    if paste.is_encrypted:
        return None
    if paste.is_url or paste.view_mode == "link":
        return normalize_external_url(paste.content)
    return None

def _profile_preview_text(paste: Paste, language: str = "en") -> str:
    if paste.is_encrypted:
        return translate(language, "account.encrypted_preview")

    content = paste.content.replace("\r\n", "\n").strip()
    if not content:
        return translate(language, "common.no_content")

    if paste.is_url or paste.view_mode == "link":
        return content

    return _excerpt_text(content, language=language)

def _profile_preview_html(paste: Paste, resolved_syntax: str) -> Markup | None:
    if paste.is_encrypted or paste.is_url or paste.view_mode in {"link", "markdown"}:
        return None

    content = paste.content.replace("\r\n", "\n").strip()
    if not content:
        return None

    return render_preview_html(_excerpt_text(content, max_lines=6, max_chars=280), resolved_syntax)

def _profile_preview_label(paste: Paste, resolved_syntax: str, language: str = "en") -> str:
    if paste.is_encrypted:
        return translate(language, "account.encrypted_preview")
    if paste.is_url or paste.view_mode == "link":
        return translate(language, "account.shortened_link")
    return _profile_syntax_label(paste, resolved_syntax, language)

def _profile_syntax_label(paste: Paste, resolved_syntax: str, language: str = "en") -> str:
    if paste.is_url or paste.view_mode == "link":
        return translate(language, "mode.link_short").upper()
    if paste.view_mode == "markdown":
        return "MARKDOWN"
    return resolved_syntax.upper()

def _profile_resolved_syntax(paste: Paste) -> str:
    if paste.view_mode != "code":
        return paste.syntax

    resolved_syntax = _resolve_view_syntax(paste.content, paste.syntax, paste.view_mode)
    return resolved_syntax if resolved_syntax in VALID_SYNTAX_VALUES else "text"

def _truncate_text(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    return value[: max_length - 3].rstrip() + "..."

def _excerpt_text(
    content: str,
    *,
    max_lines: int = 8,
    max_chars: int = 340,
    language: str = "en",
) -> str:
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not normalized.strip():
        return translate(language, "common.no_content")

    lines = normalized.split("\n")
    excerpt = "\n".join(lines[:max_lines])
    if len(lines) > max_lines or len(excerpt) > max_chars:
        excerpt = excerpt[:max_chars].rstrip() + "..."
    return excerpt

def _note_content_html(content: str, language: str = "en") -> Markup:
    return _note_rich_html(content, language=language)

def _note_preview_html(content: str, language: str = "en") -> Markup:
    return _note_rich_html(content, max_lines=6, max_chars=320, language=language)

def _note_rich_html(
    content: str,
    *,
    max_lines: int | None = None,
    max_chars: int | None = None,
    language: str = "en",
) -> Markup:
    full_normalized = content.replace("\r\n", "\n").replace("\r", "\n").strip("\n") or translate(language, "common.no_content")
    task_items = {item.line_index: item for item in parse_task_items(full_normalized)}
    if max_lines is not None or max_chars is not None:
        normalized = _excerpt_text(
            content,
            max_lines=max_lines or 8,
            max_chars=max_chars or 340,
            language=language,
        )
    else:
        normalized = full_normalized
    rendered_lines: list[str] = []
    for line_index, line in enumerate(normalized.split("\n")):
        item = task_items.get(line_index)
        if item is not None:
            label = _note_inline_html(line[item.marker_char_index + 2 :].lstrip(" \t"))
            checked_attr = " checked" if item.checked else ""
            rendered_lines.append(
                f'<span class="note-task-item">'
                f'<input type="checkbox" class="task-checkbox" data-task-index="{item.index}"{checked_attr}> '
                f'{label}</span>'
            )
        else:
            rendered_lines.append(_note_inline_html(line))

    return Markup("\n".join(rendered_lines))

def _note_inline_html(normalized: str) -> str:
    parts: list[str] = []
    last_index = 0

    for match in NOTE_INLINE_TOKEN_RE.finditer(normalized):
        start, end = match.span()
        token = match.group(0)
        if start > last_index:
            parts.append(str(escape(normalized[last_index:start])))

        if token.startswith(("http://", "https://")):
            link_value, trailing = _split_note_link_trailing_punctuation(token)
            escaped_link = escape(link_value)
            parts.append(
                f'<a href="{escaped_link}" target="_blank" rel="noreferrer">{escaped_link}</a>'
            )
            if trailing:
                parts.append(str(escape(trailing)))
        else:
            parts.append(f'<span class="note-inline-command">{escape(token)}</span>')

        last_index = end

    if last_index < len(normalized):
        parts.append(str(escape(normalized[last_index:])))

    return "".join(parts)

def _split_note_link_trailing_punctuation(value: str) -> tuple[str, str]:
    trimmed = value
    trailing_chars: list[str] = []
    matching_brackets = {")": "(", "]": "[", "}": "{"}

    while trimmed and trimmed[-1] in ".,;:!?":
        trailing_chars.append(trimmed[-1])
        trimmed = trimmed[:-1]

    while trimmed and trimmed[-1] in matching_brackets:
        closing = trimmed[-1]
        opening = matching_brackets[closing]
        if trimmed.count(closing) <= trimmed.count(opening):
            break
        trailing_chars.append(closing)
        trimmed = trimmed[:-1]

    return trimmed or value, "".join(reversed(trailing_chars))

def _bookmark_host(url: str) -> str:
    parsed = urlparse(url.strip())
    return parsed.netloc or parsed.path or url

def _bookmark_display_title(bookmark: Bookmark) -> str:
    return bookmark.title or _bookmark_host(bookmark.url)

def _bookmark_preview_text(bookmark: Bookmark) -> str:
    description = (bookmark.description or "").strip()
    return _truncate_text(description or bookmark.url, 260)

def _note_display_title(note: Note, language: str = "en") -> str:
    if note.title:
        return note.title

    first_line = next((line.strip() for line in note.content.splitlines() if line.strip()), "")
    if not first_line:
        return translate(language, "account.untitled_note")
    return _truncate_text(first_line, 72)

def _profile_user_label(user: User | None, language: str = "en") -> str:
    if user is None:
        return translate(language, "common.guest")
    return f"@{user.username}"

def _revision_event_label(event: str, language: str = "en") -> str:
    if event == "created":
        return translate(language, "revisions.event_created")
    if event == "toggled":
        return translate(language, "revisions.event_toggled")
    return translate(language, "revisions.event_saved")

def _normalize_account_tab(tab: str | None) -> str:
    if tab in {"links", "shared", "bookmarks", "notes", "settings"}:
        return tab
    return "saved"

def _account_url(
    request: Request,
    tab: str,
    tag: str | None = None,
    *,
    search_query: str | None = None,
    created: str | date | None = None,
    month: str | date | None = None,
    page: int | None = None,
    sort: str | None = None,
) -> str:
    return _build_account_redirect_url(
        request,
        tab,
        tag=tag,
        search_query=search_query,
        created=created,
        month=month,
        page=page,
        sort=sort,
    )

def _account_message(
    language: str,
    deleted: str | None,
    updated_tags: str | None = None,
    notice: str | None = None,
    imported_count: int | None = None,
    *,
    import_skipped: int | None = None,
    import_duplicates: int | None = None,
    import_conflicts: int | None = None,
) -> str | None:
    updated_slug = normalize_slug(updated_tags or "")
    if updated_slug:
        return translate(language, "notice.tags_updated", slug=updated_slug)

    if notice == "import_completed":
        message = translate(language, "notice.import_completed", count=max(imported_count or 0, 0))
        skipped_count = max(import_skipped or 0, 0)
        duplicate_count = max(import_duplicates or 0, 0)
        conflict_count = max(import_conflicts or 0, 0)
        if skipped_count or duplicate_count or conflict_count:
            details = translate(
                language,
                "notice.import_completed_details",
                skipped=skipped_count,
                duplicates=duplicate_count,
                conflicts=conflict_count,
            )
            return f"{message} {details}"
        return message

    notice_key = ACCOUNT_NOTICE_KEYS.get(notice or "")
    if notice_key:
        return translate(language, notice_key)

    deleted_slug = normalize_slug(deleted or "")
    if not deleted_slug:
        return None
    return translate(language, "notice.paste_deleted", slug=deleted_slug)

def _coerce_identifier(value: object) -> int | None:
    if value in {None, ""}:
        return None
    try:
        coerced = int(str(value))
    except (TypeError, ValueError):
        return None
    return coerced if coerced > 0 else None

def _normalize_url_scheme(value: str) -> str | None:
    return normalize_external_url(value)

def _search_blob(*parts: object) -> str:
    values = []
    for part in parts:
        if part is None:
            continue
        text = str(part).replace("\r\n", "\n").strip()
        if text:
            values.append(text.lower())
    return "\n".join(values)

def _item_created_date(value: datetime | None) -> date | None:
    if value is None:
        return None
    return value.date()

def _account_tag_summary(
    request: Request,
    items: list[dict[str, object]],
    tab: str,
    *,
    search_query: str,
    active_tag: str | None,
    active_date: date | None,
    active_month: date,
    sort: str | None = None,
) -> list[dict[str, object]]:
    counts: Counter[str] = Counter()
    for item in items:
        for tag in item.get("tags", []):
            counts[str(tag)] += 1

    return [
        {
            "tag": tag,
            "count": count,
            "url": _build_account_redirect_url(
                request,
                tab,
                tag=tag,
                search_query=search_query,
                created=active_date,
                month=active_month,
                sort=sort,
            ),
            "is_active": active_tag == tag,
        }
        for tag, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]

def _account_calendar_context(
    request: Request,
    items: list[dict[str, object]],
    tab: str,
    *,
    search_query: str,
    active_tag: str | None,
    active_date: date | None,
    active_month: date,
    language: str,
    sort: str | None = None,
) -> dict[str, object]:
    month_calendar = calendar.Calendar(firstweekday=0)
    item_counts: Counter[date] = Counter()
    for item in items:
        created_date = item.get("created_date")
        if isinstance(created_date, date):
            item_counts[created_date] += 1

    weeks: list[list[dict[str, object]]] = []
    for week in month_calendar.monthdatescalendar(active_month.year, active_month.month):
        week_entries: list[dict[str, object]] = []
        for day in week:
            in_current_month = day.month == active_month.month
            count = item_counts.get(day, 0)
            week_entries.append(
                {
                    "label": day.day,
                    "date_value": day.isoformat(),
                    "is_current_month": in_current_month,
                    "is_selected": active_date == day,
                    "has_items": count > 0,
                    "count": count,
                    "url": _build_account_redirect_url(
                        request,
                        tab,
                        tag=active_tag,
                        search_query=search_query,
                        created=day if in_current_month else None,
                        month=day if in_current_month else day.replace(day=1),
                        sort=sort,
                    ),
                }
            )
        weeks.append(week_entries)

    previous_month = _shift_account_month(active_month, -1)
    next_month = _shift_account_month(active_month, 1)
    return {
        "label": calendar_label(active_month, language),
        "weekdays": calendar_weekdays(language),
        "weeks": weeks,
        "previous_url": _build_account_redirect_url(
            request,
            tab,
            tag=active_tag,
            search_query=search_query,
            month=previous_month,
            sort=sort,
        ),
        "next_url": _build_account_redirect_url(
            request,
            tab,
            tag=active_tag,
            search_query=search_query,
            month=next_month,
            sort=sort,
        ),
    }

def _get_bookmark_or_404(session: Session, bookmark_id: int, current_user: User) -> Bookmark:
    bookmark = session.get(Bookmark, bookmark_id)
    if bookmark is None or bookmark.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Bookmark not found")
    return bookmark

def _get_note_or_404(session: Session, note_id: int, current_user: User) -> Note:
    note = session.get(Note, note_id)
    if note is None or note.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Note not found")
    return note

def _is_owned_by_user(paste: Paste, user: User | None) -> bool:
    return is_owner(paste, user)

def _is_collaborator_for_user(paste: Paste, user: User | None) -> bool:
    return is_collaborator(paste, user)

def _can_user_edit_paste(paste: Paste, user: User | None) -> bool:
    return is_owner(paste, user) or is_collaborator(paste, user)

def _can_user_delete_paste(paste: Paste, user: User | None) -> bool:
    return can_delete_paste(paste, user)

def _changes_url(request: Request, paste: Paste, current_user: User | None, key: str | None = None) -> str:
    url = request.url_for("revisions_page", slug=paste.slug).path
    if key and not _can_user_edit_paste(paste, current_user):
        return f"{url}?{urlencode({'key': key})}"
    return url

def _revision_snapshot_url(
    request: Request,
    paste: Paste,
    revision_number: int,
    current_user: User | None,
    key: str | None = None,
) -> str:
    url = request.url_for("revision_view", slug=paste.slug, revision_number=revision_number).path
    if key and not _can_user_edit_paste(paste, current_user):
        return f"{url}?{urlencode({'key': key})}"
    return url

def _revision_compare_url(
    request: Request,
    paste: Paste,
    revision_number: int,
    current_user: User | None,
    key: str | None = None,
) -> str:
    url = request.url_for("revision_compare", slug=paste.slug, revision_number=revision_number).path
    if key and not _can_user_edit_paste(paste, current_user):
        return f"{url}?{urlencode({'key': key})}"
    return url

def _edit_url(request: Request, paste: Paste, current_user: User | None, key: str | None = None) -> str:
    url = request.url_for("edit_paste_form", slug=paste.slug).path
    if key and not _can_user_edit_paste(paste, current_user):
        return f"{url}?{urlencode({'key': key})}"
    return url

def _paste_view_url(
    request: Request,
    paste: Paste,
    current_user: User | None,
    key: str | None = None,
) -> str:
    url = request.url_for("view_paste", slug=paste.slug).path
    if key and has_valid_edit_key(paste, key) and not _can_user_edit_paste(paste, current_user):
        return f"{url}?key={key}"
    return url

def _history_items(
    request: Request,
    session: Session,
    current_slug: str | None = None,
    current_user: User | None = None,
    settings: Settings | None = None,
) -> list[dict[str, object]]:
    entries = _read_history_cookie(request)
    slugs = [entry["slug"] for entry in entries]
    if not slugs:
        return []

    pastes = session.scalars(
        select(Paste).where(Paste.slug.in_(slugs), *active_paste_conditions())
    ).all()
    paste_map = {paste.slug: paste for paste in pastes}
    items: list[dict[str, object]] = []

    for entry in entries:
        paste = paste_map.get(entry["slug"])
        if paste is None:
            continue
        if not can_read_paste(paste, current_user, entry["key"]):
            continue

        edit_path = request.url_for("edit_paste_form", slug=paste.slug).path
        edit_url = _public_url(request, settings, edit_path)
        edit_url = f"{edit_url}?{urlencode({'key': entry['key']})}"
        view_url = _paste_view_url(request, paste, current_user, entry["key"])
        public_url = _public_url(request, settings, view_url)
        items.append(
            {
                "paste": paste,
                "edit_url": edit_url,
                "public_url": public_url,
                "view_url": view_url,
                "is_active": paste.slug == current_slug,
            }
        )

    return items

def _cleanup_expired_paste(session: Session, paste: Paste, now: datetime | None = None) -> None:
    if _should_delete_expired_paste(paste, now):
        _delete_paste_with_links(session, paste)


def _consume_paste_view(
    session: Session,
    paste: Paste,
    *,
    now: datetime | None = None,
) -> bool:
    reference = _as_utc(now) or datetime.now(timezone.utc)
    result = None
    for attempt in range(WRITE_RETRY_ATTEMPTS):
        session.commit()
        try:
            result = session.execute(
                update(Paste)
                .where(
                    Paste.id == paste.id,
                    or_(Paste.expire_at.is_(None), Paste.expire_at > reference),
                    or_(Paste.expire_after_views.is_(None), Paste.view_count < Paste.expire_after_views),
                )
                .values(
                    view_count=Paste.view_count + 1,
                    last_viewed_at=reference,
                )
                .execution_options(synchronize_session=False)
            )
            session.commit()
            break
        except OperationalError as exc:
            session.rollback()
            if not _is_retryable_write_conflict(exc) or attempt == WRITE_RETRY_ATTEMPTS - 1:
                raise
            time.sleep(WRITE_RETRY_BASE_DELAY * (attempt + 1))
    consumed = result is not None and result.rowcount == 1
    session.refresh(paste)
    return consumed


def _is_retryable_write_conflict(exc: Exception) -> bool:
    if isinstance(exc, IntegrityError):
        return True
    if isinstance(exc, OperationalError):
        message = str(exc).lower()
        return "locked" in message or "busy" in message
    return False


def _confirm_open_response(
    request: Request,
    settings: Settings,
    paste: Paste,
    current_user: User | None,
    key: str | None,
) -> HTMLResponse:
    language = _resolve_language(request, current_user)
    response = templates.TemplateResponse(
        request=request,
        name="confirm_open.html",
        context=_base_context(
            request,
            settings,
            title=translate(language, "reveal.title"),
            current_user=current_user,
            slug=paste.slug,
            remaining_views=remaining_views(paste) or 0,
            view_key=key or "",
        ),
    )
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response


def _get_paste_or_404(session: Session, slug: str) -> Paste:
    paste = session.scalar(select(Paste).where(Paste.slug == slug))
    if paste is None:
        raise HTTPException(status_code=404, detail="Paste not found")
    return paste

EXPIRE_VIEW_PRESETS = {"burn": 1, "views10": 10, "views100": 100}
EXPIRE_TIME_PRESETS = {
    "1h": timedelta(hours=1),
    "1d": timedelta(days=1),
    "1w": timedelta(weeks=1),
    "1m": timedelta(days=30),
}

def _resolve_expiry(value: str) -> tuple[datetime | None, int | None]:
    if value in EXPIRE_VIEW_PRESETS:
        return None, EXPIRE_VIEW_PRESETS[value]
    if value in EXPIRE_TIME_PRESETS:
        return datetime.now(timezone.utc) + EXPIRE_TIME_PRESETS[value], None
    return None, None

def _is_paste_expired(paste: Paste) -> bool:
    return is_paste_expired(paste)

def _active_paste_conditions(now: datetime | None = None) -> tuple:
    return active_paste_conditions(now)

def _purge_expired_pastes(session: Session) -> int:
    expired = [
        paste
        for paste in session.scalars(
            select(Paste).where(not_(and_(*active_paste_conditions())))
        ).all()
        if _should_delete_expired_paste(paste)
    ]
    if not expired:
        return 0
    slugs = [paste.slug for paste in expired]
    for paste in expired:
        session.delete(paste)
    session.flush()
    session.query(PasteLink).filter(PasteLink.target_slug.in_(slugs)).delete(synchronize_session=False)
    session.commit()
    return len(expired)

def _expired_details(paste: Paste) -> tuple[str, datetime | None]:
    if is_time_expired(paste):
        return "time", paste.expire_at
    reason = "views" if paste.expire_after_views is not None else "time"
    return reason, paste.expire_at

def _expired_paste_response(
    request: Request,
    session: Session,
    settings: Settings,
    paste: Paste,
    current_user: User | None,
    *,
    status_code: int = status.HTTP_410_GONE,
) -> HTMLResponse:
    reason, expired_at = _expired_details(paste)
    show_expired_at = expired_at if is_privileged_reader(paste, current_user) else None
    _cleanup_expired_paste(session, paste)
    language = _resolve_language(request, current_user)
    response = templates.TemplateResponse(
        request=request,
        name="expired.html",
        status_code=status_code,
        context=_base_context(
            request,
            settings,
            title=translate(language, "expired.title"),
            current_user=current_user,
            reason=reason,
            expired_at=show_expired_at,
        ),
    )
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response

def _no_access_response(
    request: Request,
    settings: Settings,
    current_user: User | None,
    *,
    status_code: int = status.HTTP_403_FORBIDDEN,
) -> HTMLResponse:
    language = _resolve_language(request, current_user)
    response = templates.TemplateResponse(
        request=request,
        name="no_access.html",
        status_code=status_code,
        context=_base_context(
            request,
            settings,
            title=translate(language, "access.private_title"),
            current_user=current_user,
        ),
    )
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response

def _expiry_status_text(paste: Paste, language: str) -> str | None:
    if paste.expire_after_views is not None:
        remaining = max(paste.expire_after_views - paste.view_count, 0)
        return translate(language, "expires.views_remaining", count=remaining)
    if paste.expire_at is not None:
        return translate(language, "expires.at", date=paste.expire_at.strftime("%Y-%m-%d %H:%M UTC"))
    return None

def _get_revision_or_404(session: Session, paste_id: int, revision_number: int) -> PasteRevision:
    revision = session.scalar(
        select(PasteRevision)
        .options(joinedload(PasteRevision.editor))
        .where(
            PasteRevision.paste_id == paste_id,
            PasteRevision.revision_number == revision_number,
        )
    )
    if revision is None:
        raise HTTPException(status_code=404, detail="Revision not found")
    return revision

def _edit_key_matches(paste: Paste, key: str | None) -> bool:
    return has_valid_edit_key(paste, key)

def _assert_can_edit_paste(paste: Paste, key: str | None, current_user: User | None) -> None:
    if has_edit_access(paste, current_user, key):
        return
    raise HTTPException(status_code=403, detail="Wrong edit key")

def _maybe_attach_collaborator(
    session: Session,
    paste: Paste,
    current_user: User | None,
    key: str | None,
) -> bool:
    if current_user is None or not has_valid_edit_key(paste, key):
        return False
    if _is_owned_by_user(paste, current_user) or _is_collaborator_for_user(paste, current_user):
        return False

    session.add(PasteCollaborator(paste_id=paste.id, user_id=current_user.id))
    session.commit()
    session.refresh(paste)
    return True

def _delete_user_account(session: Session, user: User) -> None:
    owned_pastes = session.scalars(select(Paste).where(Paste.owner_id == user.id)).all()
    owned_slugs = [paste.slug for paste in owned_pastes]
    for paste in owned_pastes:
        session.delete(paste)
    session.flush()
    if owned_slugs:
        session.execute(delete(PasteLink).where(PasteLink.target_slug.in_(owned_slugs)))
    session.execute(update(Paste).where(Paste.creator_id == user.id).values(creator_id=None))
    session.execute(update(Paste).where(Paste.last_editor_id == user.id).values(last_editor_id=None))
    session.execute(update(PasteRevision).where(PasteRevision.editor_id == user.id).values(editor_id=None))
    session.execute(delete(PasteCollaborator).where(PasteCollaborator.user_id == user.id))
    session.execute(delete(Bookmark).where(Bookmark.user_id == user.id))
    session.execute(delete(Note).where(Note.user_id == user.id))
    session.delete(user)
    session.commit()

def _home_with_error(
    request: Request,
    settings: Settings,
    session: Session,
    error: str,
    title: str,
    tags: str,
    content: str,
    custom_slug: str,
    syntax: str,
    mode: str,
    validation_issue: ValidationIssue | None = None,
    requested_syntax: str | None = None,
    expires: str = "never",
    visibility: str = DEFAULT_VISIBILITY,
    status_code: int = status.HTTP_400_BAD_REQUEST,
) -> HTMLResponse:
    current_user = _current_user(request, session, settings)
    language = _resolve_language(request, current_user)
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context=_base_context(
            request,
            settings,
            title=translate(language, "home.title"),
            current_user=current_user,
            syntax_management=_syntax_management(requested_syntax or syntax),
            form_values={
                "title": title,
                "tags": tags,
                "content": content,
                "custom_slug": custom_slug,
                "syntax": syntax,
                "mode": mode,
                "expires": expires,
                "visibility": normalize_visibility(visibility),
            },
            error=error,
            validation_error=_serialize_validation_issue(validation_issue),
            history_items=_history_items(
                request,
                session,
                current_user=current_user,
                settings=settings,
            ),
        ),
        status_code=status_code,
    )

def _edit_with_error(
    request: Request,
    settings: Settings,
    session: Session,
    paste: Paste,
    key: str,
    error: str,
    title: str,
    tags: str,
    content: str,
    custom_slug: str,
    syntax: str,
    mode: str,
    validation_issue: ValidationIssue | None = None,
    requested_syntax: str | None = None,
    visibility: str | None = None,
    status_code: int = status.HTTP_400_BAD_REQUEST,
) -> HTMLResponse:
    current_user = _current_user(request, session, settings)
    language = _resolve_language(request, current_user)
    return templates.TemplateResponse(
        request=request,
        name="edit.html",
        context=_base_context(
            request,
            settings,
            title=f"{translate(language, 'common.edit')} {paste.slug}",
            current_user=current_user,
            paste=paste,
            key=key,
            changes_url=_changes_url(request, paste, current_user, key),
            view_url=_paste_view_url(request, paste, current_user, key),
            collaboration_joined=False,
            syntax_management=_syntax_management(requested_syntax or syntax),
            form_values={
                "title": title,
                "tags": tags,
                "content": content,
                "custom_slug": custom_slug,
                "syntax": syntax,
                "mode": mode,
                "visibility": normalize_visibility(
                    visibility,
                    fallback=paste_visibility(paste),
                ),
            },
            error=error,
            validation_error=_serialize_validation_issue(validation_issue),
            history_items=_history_items(
                request,
                session,
                current_slug=paste.slug,
                current_user=current_user,
                settings=settings,
            ),
        ),
        status_code=status_code,
    )

def _serialize_validation_issue(issue: ValidationIssue | None) -> dict[str, int | None] | None:
    if issue is None:
        return None
    return {
        "line": issue.line,
        "column": issue.column,
    }

def _syntax_management(syntax: str) -> str:
    return "auto" if syntax == "auto" else "manual"
