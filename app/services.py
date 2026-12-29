from __future__ import annotations

import base64
import calendar
import hashlib
import hmac
import http.client
import ipaddress
import json
import re
import secrets
import socket
import ssl
import threading
import time
from concurrent.futures import (
    ThreadPoolExecutor,
    TimeoutError as FutureTimeoutError,
)

from app.auth import (
    AUTH_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    create_session_token,
    read_session_token,
)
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
    is_view_limited,
    normalize_visibility,
    paste_visibility,
    remaining_views,
)
from app.config import HOST_HEADER_RE, Settings, get_settings
from app.i18n import (
    SUPPORTED_LANGUAGES,
    SUPPORTED_THEME_PREFERENCES,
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
from app.models import (
    Bookmark,
    Note,
    Paste,
    PasteCollaborator,
    PasteLink,
    PasteRevision,
    Sticker,
    User,
)
from app.rendering import (
    DEFAULT_PYGMENTS_THEME,
    PYGMENTS_THEMES,
    WIKI_LINK_RE,
    extract_wiki_links,
    generate_edit_key,
    generate_slug,
    normalize_pygments_theme,
    normalize_slug,
    pygments_theme_css,
    render_code_lines,
    render_markdown,
    render_preview_html,
    validate_slug,
)
from app.urls import normalize_external_url
from app.validation import (
    ValidationIssue,
    detect_syntax,
)
from collections import (
    Counter,
    defaultdict,
)
from datetime import (
    date,
    datetime,
    timedelta,
    timezone,
)
from fastapi import (
    HTTPException,
    Request,
    status,
)
from fastapi.responses import (
    HTMLResponse,
    RedirectResponse,
    Response,
)
from fastapi.templating import Jinja2Templates
from html.parser import HTMLParser
from pathlib import Path
from markupsafe import (
    Markup,
    escape,
)
from sqlalchemy import and_, delete, func, not_, or_, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import (
    Session,
    joinedload,
    selectinload,
)
from urllib.parse import (
    urlencode,
    urljoin,
    urlparse,
)


templates = Jinja2Templates(directory=str(Path(__file__).resolve().parent / "templates"))

SYNTAX_OPTIONS = [
    ("auto", "Auto detect"),
    ("text", "Plain text"),
    ("markdown", "Markdown"),
    ("python", "Python"),
    ("javascript", "JavaScript"),
    ("typescript", "TypeScript"),
    ("json", "JSON"),
    ("bash", "Bash"),
    ("shell", "Shell"),
    ("html", "HTML"),
    ("css", "CSS"),
    ("sql", "SQL"),
    ("yaml", "YAML"),
    ("toml", "TOML"),
    ("xml", "XML"),
    ("java", "Java"),
    ("c", "C"),
    ("cpp", "C++"),
    ("csharp", "C#"),
    ("go", "Go"),
    ("rust", "Rust"),
    ("php", "PHP"),
    ("ruby", "Ruby"),
    ("swift", "Swift"),
    ("kotlin", "Kotlin"),
    ("scala", "Scala"),
    ("r", "R"),
    ("lua", "Lua"),
    ("perl", "Perl"),
    ("haskell", "Haskell"),
    ("elixir", "Elixir"),
    ("dart", "Dart"),
    ("dockerfile", "Dockerfile"),
    ("nginx", "Nginx"),
    ("makefile", "Makefile"),
    ("diff", "Diff"),
    ("ini", "INI"),
    ("properties", "Properties"),
    ("lisp", "Lisp"),
    ("fortran", "Fortran"),
    ("assembly", "Assembly"),
    ("powershell", "PowerShell"),
    ("cuda", "CUDA"),
    ("protobuf", "Protocol Buffers"),
    ("graphql", "GraphQL"),
    ("terraform", "Terraform"),
    ("groovy", "Groovy"),
    ("matlab", "MATLAB"),
    ("ocaml", "OCaml"),
    ("fsharp", "F#"),
    ("clojure", "Clojure"),
    ("scheme", "Scheme"),
    ("julia", "Julia"),
    ("typescriptreact", "TypeScript React"),
    ("javascriptreact", "JavaScript React"),
    ("cmake", "CMake"),
    ("ansible", "Ansible"),
    ("systemd", "Systemd"),
    ("crontab", "Crontab"),
    ("csv", "CSV"),
    ("tsv", "TSV"),
]

MODE_OPTIONS = [
    ("auto", "Auto"),
    ("code", "Code / notes"),
    ("markdown", "Markdown"),
    ("link", "Short link"),
]

VALID_SYNTAX_VALUES = {value for value, _ in SYNTAX_OPTIONS}

VALID_MODE_VALUES = {value for value, _ in MODE_OPTIONS}

HISTORY_COOKIE_NAME = "rivulet_history"

HISTORY_LIMIT = 20

ASSET_VERSION = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")

USERNAME_RE = re.compile(r"^[a-z0-9_]{3,32}$")

LANGUAGE_COOKIE_NAME = "rivulet_lang"

THEME_COOKIE_NAME = "rivulet_theme"

TAG_SPLIT_RE = re.compile(r"[\s,]+")

TAG_SANITIZE_RE = re.compile(r"[^\w-]+", re.UNICODE)

MAX_TAGS = 8

MAX_TAG_LENGTH = 32

PUBLIC_SEARCH_QUERY_MAX_LENGTH = 200

PUBLIC_SEARCH_RESULT_LIMIT = 50

BOOKMARK_URL_LIMIT = 2048

PROFILE_IMPORT_LIMIT = 25_000_000

PROFILE_EXPORT_SECTIONS = ("all", "saved", "shared", "bookmarks", "notes", "links")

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

_rate_limit_store: dict[str, list[float]] = defaultdict(list)

_rate_limit_windows: dict[str, float] = {}

_rate_limit_checks = 0

_RATE_LIMIT_PRUNE_INTERVAL = 128

RATE_LIMIT_WINDOW = 60.0

RATE_LIMIT_MAX = 30

REVEAL_GRANT_TTL_SECONDS = 600

REVEAL_COOKIE_PREFIX = "rivulet_reveal_"

WRITE_RETRY_ATTEMPTS = 5

WRITE_RETRY_BASE_DELAY = 0.03

class CSRFError(Exception):
    """Raised when a state-changing form fails CSRF validation."""


def _check_rate_limit(key: str, *, limit: int = RATE_LIMIT_MAX, window: float = RATE_LIMIT_WINDOW) -> bool:
    global _rate_limit_checks
    now = time.time()
    _rate_limit_windows[key] = window
    timestamps = [t for t in _rate_limit_store.get(key, ()) if now - t < window]
    if len(timestamps) >= limit:
        _rate_limit_store[key] = timestamps
        return False
    timestamps.append(now)
    _rate_limit_store[key] = timestamps
    _rate_limit_checks += 1
    if _rate_limit_checks % _RATE_LIMIT_PRUNE_INTERVAL == 0:
        _prune_stale_rate_limits(now)
    return True


def _prune_stale_rate_limits(now: float | None = None) -> int:
    reference = time.time() if now is None else now
    removed = 0
    for key in list(_rate_limit_store.keys()):
        window = _rate_limit_windows.get(key, RATE_LIMIT_WINDOW)
        timestamps = _rate_limit_store.get(key) or []
        fresh = [t for t in timestamps if reference - t < window]
        if not fresh:
            _rate_limit_store.pop(key, None)
            _rate_limit_windows.pop(key, None)
            removed += 1
        elif len(fresh) != len(timestamps):
            _rate_limit_store[key] = fresh
    for key in list(_rate_limit_windows.keys()):
        if key not in _rate_limit_store:
            _rate_limit_windows.pop(key, None)
    return removed


def _client_ip(request: Request) -> str:
    client = request.client
    return client.host if client is not None and client.host else "unknown"


def _wants_json_error(request: Request) -> bool:
    if request.url.path.startswith("/api/"):
        return True
    accept = request.headers.get("accept", "").lower()
    if "application/json" in accept:
        return True
    content_type = request.headers.get("content-type", "").lower()
    if content_type.startswith("application/json"):
        return True
    return request.headers.get("x-requested-with", "").lower() == "xmlhttprequest"


def _assert_csrf(request: Request, form_token: str) -> None:
    cookie_token = request.cookies.get("csrf_token", "")
    if not cookie_token or not form_token or not hmac.compare_digest(cookie_token, form_token):
        raise CSRFError()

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
        "tagline": settings.tagline,
        "asset_version": ASSET_VERSION,
        "current_user": current_user,
        "current_language": language,
        "default_theme_preference": theme_preference,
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


def _valid_host_header(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip()
    if not HOST_HEADER_RE.fullmatch(cleaned):
        return None
    return cleaned


def _public_origin(request: Request, settings: Settings | None = None) -> str:
    resolved_settings = settings or getattr(request.state, "settings", None) or get_settings()
    if resolved_settings.public_base_url:
        return resolved_settings.public_base_url
    host = _valid_host_header(request.headers.get("host"))
    if not host:
        return ""
    scheme = "https" if request.url.scheme == "https" else "http"
    return f"{scheme}://{host}"


def _public_url(request: Request, settings: Settings | None, path: str) -> str:
    if not path.startswith("/"):
        path = f"/{path}"
    origin = _public_origin(request, settings)
    return f"{origin}{path}" if origin else path


def _is_https_request(request: Request) -> bool:
    return request.url.scheme == "https"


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

    detected = detect_syntax(content)
    if detected not in VALID_SYNTAX_VALUES:
        return syntax

    if syntax == "auto":
        return detected

    structured_fallbacks = {
        "css": {"json", "yaml"},
        "javascript": {"json", "yaml"},
        "typescript": {"json", "yaml"},
        "yaml": {"json"},
    }
    if detected in structured_fallbacks.get(syntax, set()):
        return detected

    return syntax

def _viewer_mode_label(view_mode: str) -> str:
    labels = {
        "code": "Code",
        "markdown": "Markdown",
        "link": "Short link",
    }
    return labels.get(view_mode, view_mode.capitalize())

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
        "view_mode_label": _viewer_mode_label(view_mode),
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

def _sync_wiki_links(session: Session, paste: Paste, content: str) -> None:
    session.query(PasteLink).filter(PasteLink.source_paste_id == paste.id).delete()
    for slug in extract_wiki_links(content):
        if slug != paste.slug:
            session.add(PasteLink(source_paste_id=paste.id, target_slug=slug))

_HTML_TAG_SPLIT_RE = re.compile(r"(<[^>]*>)")
_HTML_TAG_NAME_RE = re.compile(r"<\s*(/?)\s*([a-zA-Z0-9]+)")
_WIKI_CODE_TAGS = {"code", "pre"}

def _apply_wiki_links(
    html: str,
    session: Session,
    current_user: User | None = None,
    key: str | None = None,
) -> Markup:
    slugs = {match.group(1) for match in WIKI_LINK_RE.finditer(html)}
    if not slugs:
        return Markup(html)

    candidates = session.scalars(
        select(Paste).where(Paste.slug.in_(slugs), *active_paste_conditions())
    ).all()
    existing = {
        paste.slug for paste in candidates if can_read_paste(paste, current_user, key)
    }

    def _replace(match: re.Match) -> str:
        slug = match.group(1)
        label = (match.group(2) or slug).replace("<", "&lt;").replace(">", "&gt;")
        if slug in existing:
            return f'<a class="wiki-link" href="/{slug}">{label}</a>'
        return f'<span class="wiki-link-broken" title="Paste not found">{label}</span>'

    parts: list[str] = []
    code_depth = 0
    for part in _HTML_TAG_SPLIT_RE.split(html):
        if not part:
            continue
        if part.startswith("<") and part.endswith(">"):
            tag_match = _HTML_TAG_NAME_RE.match(part)
            if tag_match:
                closing, tag_name = tag_match.group(1), tag_match.group(2).lower()
                if tag_name in _WIKI_CODE_TAGS:
                    code_depth = max(0, code_depth + (-1 if closing else 1))
            parts.append(part)
        elif code_depth == 0:
            parts.append(WIKI_LINK_RE.sub(_replace, part))
        else:
            parts.append(part)
    return Markup("".join(parts))

TASK_LI_RE = re.compile(r"<li>(<p>)?\[([ xX])\](?:\s+|(?=<))")

def _apply_task_lists(html: str, editable: bool) -> Markup:
    counter = {"n": 0}

    def _replace(match: re.Match) -> str:
        p_open = match.group(1) or ""
        checked = match.group(2).lower() == "x"
        index = counter["n"]
        counter["n"] += 1
        attrs = " checked" if checked else ""
        if not editable:
            attrs += " disabled"
        return (
            f'<li class="task-list-item">{p_open}'
            f'<input type="checkbox" class="task-checkbox" data-task-index="{index}"{attrs}> '
        )

    return Markup(TASK_LI_RE.sub(_replace, html))

def _paste_backlinks(
    session: Session,
    paste: Paste,
    current_user: User | None = None,
    key: str | None = None,
) -> list[Paste]:
    candidates = session.scalars(
        select(Paste)
        .join(PasteLink, PasteLink.source_paste_id == Paste.id)
        .where(PasteLink.target_slug == paste.slug, *active_paste_conditions())
        .order_by(Paste.updated_at.desc())
    ).all()
    return [
        source for source in candidates if can_read_paste(source, current_user, key)
    ]

MAX_STICKER_LENGTH = 280
MAX_STICKERS_PER_PASTE = 20

def _parse_sticker_texts(raw: str) -> list[str]:
    try:
        items = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        return []
    if not isinstance(items, list):
        return []

    texts: list[str] = []
    for item in items:
        if not isinstance(item, str):
            continue
        cleaned = item.strip()[:MAX_STICKER_LENGTH]
        if cleaned:
            texts.append(cleaned)
        if len(texts) >= MAX_STICKERS_PER_PASTE:
            break
    return texts

def _sync_stickers(session: Session, paste: Paste, raw_stickers: str) -> None:
    session.query(Sticker).filter(Sticker.paste_id == paste.id).delete()
    for text in _parse_sticker_texts(raw_stickers):
        session.add(Sticker(paste_id=paste.id, text=text))

def _normalize_tag(value: str) -> str | None:
    cleaned = TAG_SANITIZE_RE.sub("", value.strip().lstrip("#")).strip("-_").lower()
    if not cleaned:
        return None
    return cleaned[:MAX_TAG_LENGTH]

def _normalize_tags(value: str) -> list[str]:
    if not value.strip():
        return []

    tags: list[str] = []
    seen: set[str] = set()
    for token in TAG_SPLIT_RE.split(value):
        normalized = _normalize_tag(token)
        if normalized is None or normalized in seen:
            continue
        seen.add(normalized)
        tags.append(normalized)
        if len(tags) >= MAX_TAGS:
            break
    return tags

def _serialize_tags(tags: list[str]) -> str:
    return json.dumps(tags[:MAX_TAGS], ensure_ascii=False, separators=(",", ":"))

def _deserialize_tags(raw_value: str | None) -> list[str]:
    if not raw_value:
        return []

    try:
        parsed = json.loads(raw_value)
    except (TypeError, ValueError):
        return _normalize_tags(str(raw_value))

    if not isinstance(parsed, list):
        return _normalize_tags(str(raw_value))

    tags: list[str] = []
    seen: set[str] = set()
    for item in parsed:
        normalized = _normalize_tag(str(item))
        if normalized is None or normalized in seen:
            continue
        seen.add(normalized)
        tags.append(normalized)
        if len(tags) >= MAX_TAGS:
            break
    return tags

def _paste_tags(paste: Paste) -> list[str]:
    return _deserialize_tags(getattr(paste, "tags_json", "[]"))

def _format_tags_input(tags: list[str]) -> str:
    return " ".join(f"#{tag}" for tag in tags)

def _normalize_account_search(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.split())[:120]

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

def _current_user(request: Request, session: Session, settings: Settings) -> User | None:
    if getattr(request.state, "current_user_loaded", False):
        return getattr(request.state, "current_user", None)

    token = request.cookies.get(AUTH_COOKIE_NAME)
    session_token = read_session_token(token, settings.secret_salt)
    user = session.get(User, session_token.user_id) if session_token else None
    if user is not None and (
        (user.session_version or 0) != session_token.session_version
        or not hmac.compare_digest(user.session_epoch or "", session_token.session_epoch)
    ):
        user = None
    request.state.current_user = user
    request.state.current_user_loaded = True
    return user

def _resolve_language(request: Request, current_user: User | None = None) -> str:
    if current_user is not None:
        return normalize_language(getattr(current_user, "preferred_language", None))
    return normalize_language(request.cookies.get(LANGUAGE_COOKIE_NAME))

def _resolve_theme_preference(request: Request, current_user: User | None = None) -> str:
    if current_user is not None:
        return normalize_theme_preference(getattr(current_user, "theme_preference", None))
    return normalize_theme_preference(request.cookies.get(THEME_COOKIE_NAME))

def _set_preference_cookies(response: Response, user: User, request: Request) -> None:
    secure = _is_https_request(request)
    response.set_cookie(
        LANGUAGE_COOKIE_NAME,
        normalize_language(user.preferred_language),
        max_age=60 * 60 * 24 * 365,
        secure=secure,
        samesite="lax",
    )
    response.set_cookie(
        THEME_COOKIE_NAME,
        normalize_theme_preference(user.theme_preference),
        max_age=60 * 60 * 24 * 365,
        secure=secure,
        samesite="lax",
    )

def _set_auth_cookie(
    response: Response,
    user: User,
    settings: Settings,
    request: Request,
    *,
    session_version: int | None = None,
) -> None:
    response.set_cookie(
        AUTH_COOKIE_NAME,
        create_session_token(
            user.id,
            settings.secret_salt,
            session_version=(user.session_version or 0) if session_version is None else session_version,
            session_epoch=user.session_epoch,
        ),
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
    )


def _bump_session_version(session: Session, user_id: int) -> int:
    new_version = session.scalar(
        update(User)
        .where(User.id == user_id)
        .values(session_version=func.coalesce(User.session_version, 0) + 1)
        .returning(User.session_version)
    )
    session.commit()
    return int(new_version or 0)


def _clear_auth_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        AUTH_COOKIE_NAME,
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
    )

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
    password_error: str | None = None,
    account_delete_error: str | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    language = _resolve_language(request, current_user)
    tr = lambda key, **kwargs: translate(language, key, **kwargs)
    normalized_tab = _normalize_account_tab(active_tab)
    normalized_tag = _normalize_tag(active_tag or "")
    normalized_search = _normalize_account_search(active_search)
    normalized_created = _normalize_account_date(active_created)
    normalized_month = _normalize_account_month(active_month, fallback=normalized_created)

    owned_pastes = session.scalars(
        select(Paste)
        .options(joinedload(Paste.creator), joinedload(Paste.last_editor))
        .where(Paste.owner_id == current_user.id, *active_paste_conditions())
        .order_by(Paste.updated_at.desc(), Paste.created_at.desc())
    ).all()

    shared_memberships = session.scalars(
        select(PasteCollaborator)
        .options(
            joinedload(PasteCollaborator.paste).joinedload(Paste.creator),
            joinedload(PasteCollaborator.paste).joinedload(Paste.last_editor),
        )
        .where(PasteCollaborator.user_id == current_user.id)
        .order_by(PasteCollaborator.joined_at.desc())
    ).all()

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

    shared_pastes = [
        membership.paste
        for membership in shared_memberships
        if membership.paste is not None
        and membership.paste.owner_id != current_user.id
        and not is_paste_expired(membership.paste)
    ]

    owned_items = _profile_items(request, owned_pastes, current_user, shared=False, language=language, settings=settings)
    shared_items = _profile_items(request, shared_pastes, current_user, shared=True, language=language, settings=settings)
    saved_items = [item for item in owned_items if item.get("preview_kind") != "link"]
    short_link_items = [item for item in owned_items if item.get("preview_kind") == "link"]
    bookmark_items = _bookmark_items(
        request,
        bookmarks,
        normalized_tag,
        normalized_search,
        normalized_created,
        normalized_month,
    )
    note_items = _note_items(
        request,
        notes,
        normalized_tag,
        normalized_search,
        normalized_created,
        normalized_month,
    )

    tab_items = {
        "saved": saved_items,
        "links": short_link_items,
        "shared": shared_items,
        "bookmarks": bookmark_items,
        "notes": note_items,
        "settings": [],
    }
    current_tab_items = tab_items[normalized_tab]
    searched_items = _filter_profile_items_by_search(current_tab_items, normalized_search) if normalized_tab != "settings" else []
    tag_scoped_items = _filter_profile_items_by_tag(searched_items, normalized_tag) if normalized_tab != "settings" else []
    filtered_items = _filter_profile_items_by_created_date(tag_scoped_items, normalized_created) if normalized_tab != "settings" else []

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
    profile_count = len(filtered_items)
    search_placeholder = {
        "saved": tr("account.search_saved"),
        "links": tr("account.search_links"),
        "shared": tr("account.search_shared"),
        "bookmarks": tr("account.search_bookmarks"),
        "notes": tr("account.search_notes"),
        "settings": "",
    }[normalized_tab]
    sidebar_tag_items = (
        _account_tag_summary(
            request,
            searched_items,
            normalized_tab,
            search_query=normalized_search,
            active_tag=normalized_tag,
            active_date=normalized_created,
            active_month=normalized_month,
        )
        if normalized_tab != "settings"
        else []
    )
    calendar_context = (
        _account_calendar_context(
            request,
            tag_scoped_items,
            normalized_tab,
            search_query=normalized_search,
            active_tag=normalized_tag,
            active_date=normalized_created,
            active_month=normalized_month,
            language=language,
        )
        if normalized_tab != "settings"
        else {"label": "", "weekdays": [], "weeks": [], "previous_url": "#", "next_url": "#"}
    )

    return templates.TemplateResponse(
        request=request,
        name="account.html",
        context=_base_context(
            request,
            settings,
            title="Profile",
            current_user=current_user,
            account_tab=normalized_tab,
            active_tag=normalized_tag,
            active_search=normalized_search,
            active_created=_format_account_date(normalized_created),
            active_month=_format_account_month(normalized_month),
            active_section_label=active_section_label,
            profile_count=profile_count,
            profile_items=filtered_items if normalized_tab in {"saved", "links", "shared"} else [],
            bookmark_items=filtered_items if normalized_tab == "bookmarks" else [],
            note_items=filtered_items if normalized_tab == "notes" else [],
            owned_count=len(saved_items),
            short_link_count=len(short_link_items),
            shared_count=len(shared_items),
            bookmark_count=len(bookmark_items),
            note_count=len(note_items),
            saved_tab_url=_account_url(request, "saved", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month),
            links_tab_url=_account_url(request, "links", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month),
            shared_tab_url=_account_url(request, "shared", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month),
            bookmarks_tab_url=_account_url(request, "bookmarks", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month),
            notes_tab_url=_account_url(request, "notes", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month),
            settings_tab_url=_account_url(request, "settings"),
            clear_tag_url=_account_url(request, normalized_tab, search_query=normalized_search, created=normalized_created, month=normalized_month),
            clear_search_url=_account_url(request, normalized_tab, normalized_tag, created=normalized_created, month=normalized_month),
            clear_date_url=_account_url(request, normalized_tab, normalized_tag, search_query=normalized_search, month=normalized_month),
            clear_all_filters_url=_account_url(request, normalized_tab, month=normalized_month),
            account_message=_account_message(language, deleted, updated_tags, notice, imported_count),
            create_item_label=create_action["label"] if create_action else "",
            create_item_url=create_action["url"] if create_action else "",
            show_create_item_button=create_action is not None,
            show_account_view_toggle=normalized_tab != "settings",
            search_placeholder=search_placeholder,
            calendar_context=calendar_context,
            sidebar_tag_items=sidebar_tag_items,
            has_active_filters=bool(normalized_search or normalized_tag or normalized_created),
            bookmark_dialog_open=bookmark_error is not None or bool(bookmark_form_values["id"]),
            bookmark_form_values=bookmark_form_values,
            bookmark_form_action=(
                f"/account/bookmarks/{bookmark_form_values['id']}"
                if bookmark_form_values["id"]
                else "/account/bookmarks"
            ),
            bookmark_form_mode="edit" if bookmark_form_values["id"] else "create",
            bookmark_cancel_url=_account_url(request, "bookmarks", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month),
            bookmark_error=bookmark_error,
            note_form_values=note_form_values,
            note_form_action=(
                f"/account/notes/{note_form_values['id']}"
                if note_form_values["id"]
                else "/account/notes"
            ),
            note_form_mode="edit" if note_form_values["id"] else "create",
            note_cancel_url=_account_url(request, "notes", normalized_tag, search_query=normalized_search, created=normalized_created, month=normalized_month),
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

def _normalize_profile_transfer_section(value: str | None) -> str | None:
    candidate = (value or "").strip().lower()
    return candidate if candidate in PROFILE_EXPORT_SECTIONS else None

def _serialize_datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()

def _parse_archive_datetime(value: object) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed

def _normalize_import_tags_from_payload(value: object) -> list[str]:
    if isinstance(value, list):
        return _normalize_tags(" ".join(str(item) for item in value))
    if isinstance(value, str):
        return _normalize_tags(value)
    return []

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
        "tags": _paste_tags(paste),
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
        "tags": _bookmark_tags(bookmark),
        "created_at": _serialize_datetime(bookmark.created_at),
        "updated_at": _serialize_datetime(bookmark.updated_at),
    }

def _export_note_data(note: Note) -> dict[str, object]:
    return {
        "title": note.title,
        "content": note.content,
        "tags": _note_tags(note),
        "created_at": _serialize_datetime(note.created_at),
        "updated_at": _serialize_datetime(note.updated_at),
    }

def _build_profile_export_payload(session: Session, current_user: User, section: str) -> dict[str, object]:
    owned_pastes = session.scalars(
        select(Paste)
        .options(joinedload(Paste.creator), joinedload(Paste.last_editor), selectinload(Paste.revisions).joinedload(PasteRevision.editor))
        .where(Paste.owner_id == current_user.id, *active_paste_conditions())
        .order_by(Paste.updated_at.desc(), Paste.created_at.desc())
    ).all()
    shared_memberships = session.scalars(
        select(PasteCollaborator)
        .options(
            joinedload(PasteCollaborator.paste).joinedload(Paste.creator),
            joinedload(PasteCollaborator.paste).joinedload(Paste.last_editor),
            joinedload(PasteCollaborator.paste).selectinload(Paste.revisions).joinedload(PasteRevision.editor),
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
        "version": 1,
        "section": section,
        "exported_at": _serialize_datetime(datetime.now(timezone.utc)),
        "user": {
            "username": current_user.username,
            "preferred_language": normalize_language(current_user.preferred_language),
            "theme_preference": normalize_theme_preference(current_user.theme_preference),
        },
        "sections": exported_sections,
    }

def _restore_paste_revisions(session: Session, paste: Paste, revisions_payload: object, current_user: User) -> None:
    if not isinstance(revisions_payload, list):
        _record_revision(session, paste, current_user, event="created")
        return

    seen_numbers: set[int] = set()
    restored_any = False
    for raw_revision in sorted(
        (item for item in revisions_payload if isinstance(item, dict)),
        key=lambda item: int(item.get("revision_number", 0) or 0),
    ):
        try:
            revision_number = int(raw_revision.get("revision_number", 0) or 0)
        except (TypeError, ValueError):
            continue
        if revision_number <= 0 or revision_number in seen_numbers:
            continue

        seen_numbers.add(revision_number)
        revision_created_at = _parse_archive_datetime(raw_revision.get("created_at")) or paste.created_at
        editor_username = str(raw_revision.get("editor_username") or "").strip().lower()
        session.add(
            PasteRevision(
                paste_id=paste.id,
                revision_number=revision_number,
                event=str(raw_revision.get("event") or "saved")[:24],
                title=(str(raw_revision.get("title") or "").strip()[:120] or None),
                content=str(raw_revision.get("content") or paste.content),
                syntax=(
                    str(raw_revision.get("syntax") or paste.syntax).strip().lower()
                    if str(raw_revision.get("syntax") or paste.syntax).strip().lower() in VALID_SYNTAX_VALUES
                    else paste.syntax
                ),
                view_mode=(
                    str(raw_revision.get("view_mode") or paste.view_mode).strip().lower()
                    if str(raw_revision.get("view_mode") or paste.view_mode).strip().lower() in VALID_MODE_VALUES
                    else paste.view_mode
                ),
                editor_id=current_user.id if editor_username == current_user.username else None,
                created_at=revision_created_at,
            )
        )
        restored_any = True

    if not restored_any:
        _record_revision(session, paste, current_user, event="created")

def _import_paste_items(
    session: Session,
    settings: Settings,
    current_user: User,
    items_payload: object,
    *,
    shared: bool,
) -> int:
    if not isinstance(items_payload, list):
        return 0

    imported = 0
    for raw_item in items_payload:
        if not isinstance(raw_item, dict):
            continue

        content = str(raw_item.get("content") or "")
        if not content.strip():
            continue

        desired_slug = normalize_slug(str(raw_item.get("slug") or ""))
        claimed_slug = _claim_slug(session, settings, desired_slug) if desired_slug else None
        slug = claimed_slug or _claim_slug(session, settings, "")
        if slug is None:
            continue

        syntax = str(raw_item.get("syntax") or "auto").strip().lower()
        if syntax not in VALID_SYNTAX_VALUES:
            syntax = "auto"
        requested_view_mode = str(raw_item.get("view_mode") or "code").strip().lower()
        if requested_view_mode not in VALID_MODE_VALUES:
            requested_view_mode = "link" if raw_item.get("is_url") is True else "code"

        created_at = _parse_archive_datetime(raw_item.get("created_at")) or datetime.now(timezone.utc)
        updated_at = _parse_archive_datetime(raw_item.get("updated_at")) or created_at
        is_encrypted = bool(raw_item.get("is_encrypted"))
        is_url = False
        if is_encrypted:
            view_mode = "code"
            syntax = "text"
        elif requested_view_mode == "link" or raw_item.get("is_url") is True:
            normalized_url = normalize_external_url(content)
            if normalized_url is None:
                continue
            content = normalized_url
            view_mode = "link"
            is_url = True
        else:
            view_mode = requested_view_mode
        paste = Paste(
            slug=slug,
            title=(str(raw_item.get("title") or "").strip()[:120] or None),
            tags_json=_serialize_tags(_normalize_import_tags_from_payload(raw_item.get("tags"))),
            content=content,
            syntax=syntax,
            view_mode=view_mode,
            is_url=is_url,
            is_encrypted=is_encrypted,
            visibility=normalize_visibility(raw_item.get("visibility")),
            edit_key=generate_edit_key(),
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

        _restore_paste_revisions(session, paste, raw_item.get("revisions"), current_user)
        imported += 1

    return imported

def _import_bookmark_items(session: Session, current_user: User, items_payload: object) -> int:
    if not isinstance(items_payload, list):
        return 0

    imported = 0
    for raw_item in items_payload:
        if not isinstance(raw_item, dict):
            continue

        normalized_url = _normalize_url_scheme(str(raw_item.get("url") or ""))
        if normalized_url is None:
            continue

        created_at = _parse_archive_datetime(raw_item.get("created_at")) or datetime.now(timezone.utc)
        updated_at = _parse_archive_datetime(raw_item.get("updated_at")) or created_at
        session.add(
            Bookmark(
                user_id=current_user.id,
                title=(str(raw_item.get("title") or "").strip()[:120] or None),
                url=normalized_url,
                description=(str(raw_item.get("description") or "").strip()[:4000] or None),
                tags_json=_serialize_tags(_normalize_import_tags_from_payload(raw_item.get("tags"))),
                created_at=created_at,
                updated_at=updated_at,
            )
        )
        imported += 1

    return imported

def _import_note_items(session: Session, current_user: User, items_payload: object) -> int:
    if not isinstance(items_payload, list):
        return 0

    imported = 0
    for raw_item in items_payload:
        if not isinstance(raw_item, dict):
            continue

        content = str(raw_item.get("content") or "")
        if not content.strip():
            continue

        created_at = _parse_archive_datetime(raw_item.get("created_at")) or datetime.now(timezone.utc)
        updated_at = _parse_archive_datetime(raw_item.get("updated_at")) or created_at
        session.add(
            Note(
                user_id=current_user.id,
                title=(str(raw_item.get("title") or "").strip()[:120] or None),
                content=content,
                tags_json=_serialize_tags(_normalize_import_tags_from_payload(raw_item.get("tags"))),
                created_at=created_at,
                updated_at=updated_at,
            )
        )
        imported += 1

    return imported

def _import_profile_payload(
    session: Session,
    settings: Settings,
    current_user: User,
    payload: object,
    selected_section: str,
) -> int:
    if not isinstance(payload, dict):
        raise ValueError(translate(normalize_language(current_user.preferred_language), "settings.error_file_shape"))

    sections_payload = payload.get("sections")
    if not isinstance(sections_payload, dict):
        raise ValueError(translate(normalize_language(current_user.preferred_language), "settings.error_file_shape"))

    available_sections = (
        [section for section in ("saved", "shared", "bookmarks", "notes", "links") if section in sections_payload]
        if selected_section == "all"
        else [selected_section]
    )

    imported = 0
    for section_name in available_sections:
        raw_section = sections_payload.get(section_name)
        if section_name == "saved":
            imported += _import_paste_items(session, settings, current_user, raw_section, shared=False)
        elif section_name == "shared":
            imported += _import_paste_items(session, settings, current_user, raw_section, shared=True)
        elif section_name == "bookmarks":
            imported += _import_bookmark_items(session, current_user, raw_section)
        elif section_name == "notes":
            imported += _import_note_items(session, current_user, raw_section)
        elif section_name == "links":
            imported += _import_paste_items(session, settings, current_user, raw_section, shared=False)

    if selected_section == "all":
        user_payload = payload.get("user")
        if isinstance(user_payload, dict):
            preferred_language = str(user_payload.get("preferred_language") or "").strip().lower()
            theme_preference = str(user_payload.get("theme_preference") or "").strip().lower()
            if preferred_language in SUPPORTED_LANGUAGES:
                current_user.preferred_language = preferred_language
            if theme_preference in SUPPORTED_THEME_PREFERENCES:
                current_user.theme_preference = theme_preference
            session.add(current_user)

    session.commit()
    return imported

def _build_account_redirect_url(
    request: Request,
    tab: str,
    *,
    notice: str | None = None,
    tag: str | None = None,
    search_query: str | None = None,
    created: str | date | None = None,
    month: str | date | None = None,
    bookmark_edit: int | None = None,
    note_edit: int | None = None,
    deleted: str | None = None,
    updated_tags: str | None = None,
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
    if notice in ACCOUNT_NOTICE_KEYS:
        params.append(("notice", notice))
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

def _profile_items(
    request: Request,
    pastes: list[Paste],
    current_user: User | None,
    *,
    shared: bool,
    language: str,
    settings: Settings | None = None,
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for paste in pastes:
        resolved_syntax = _profile_resolved_syntax(paste)
        edit_path = request.url_for("edit_paste_form", slug=paste.slug).path
        share_edit_url = _public_url(request, settings, edit_path)
        share_edit_url = f"{share_edit_url}?{urlencode({'key': paste.edit_key})}"
        items.append(
            {
                "paste": paste,
                "tags": _paste_tags(paste),
                "created_at": paste.created_at,
                "created_date": _item_created_date(paste.created_at),
                "public_url": _public_url(request, settings, request.url_for("view_paste", slug=paste.slug).path),
                "raw_url": _public_url(request, settings, request.url_for("raw_paste", slug=paste.slug).path),
                "edit_url": edit_path,
                "share_edit_url": share_edit_url,
                "changes_url": request.url_for("revisions_page", slug=paste.slug).path,
                "preview_kind": _profile_preview_kind(paste, resolved_syntax),
                "preview_text": _profile_preview_text(paste, language),
                "preview_url": _profile_preview_url(paste),
                "preview_html": _profile_preview_html(paste, resolved_syntax),
                "preview_label": _profile_preview_label(paste, resolved_syntax, language),
                "display_syntax": _profile_syntax_label(paste, resolved_syntax, language),
                "creator_label": _profile_user_label(paste.creator, language),
                "last_editor_label": _profile_user_label(paste.last_editor, language),
                "is_shared": shared,
                "can_manage_tags": _can_user_edit_paste(paste, current_user),
                "can_delete": _can_user_delete_paste(paste, current_user),
                "search_text": _search_blob(
                    paste.title,
                    paste.slug,
                    "" if paste.is_encrypted else paste.content[:2000],
                    " ".join(_paste_tags(paste)),
                    paste.creator.username if paste.creator else "",
                    paste.last_editor.username if paste.last_editor else "",
                ),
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
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for bookmark in bookmarks:
        host = _bookmark_host(bookmark.url)
        items.append(
            {
                "bookmark": bookmark,
                "tags": _bookmark_tags(bookmark),
                "created_at": bookmark.created_at,
                "created_date": _item_created_date(bookmark.created_at),
                "display_title": _bookmark_display_title(bookmark),
                "display_url": _truncate_text(bookmark.url, 88),
                "safe_url": normalize_external_url(bookmark.url),
                "host": host,
                "preview_text": _bookmark_preview_text(bookmark),
                "search_text": _search_blob(
                    bookmark.title,
                    bookmark.url,
                    bookmark.description,
                    " ".join(_bookmark_tags(bookmark)),
                ),
                "edit_url": _build_account_redirect_url(
                    request,
                    "bookmarks",
                    tag=active_tag,
                    search_query=active_search,
                    created=active_created,
                    month=active_month,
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
) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for note in notes:
        items.append(
            {
                "note": note,
                "tags": _note_tags(note),
                "created_at": note.created_at,
                "created_date": _item_created_date(note.created_at),
                "display_title": _note_display_title(note),
                "preview_text": _excerpt_text(note.content),
                "preview_html": _note_preview_html(note.content),
                "content_html": _note_content_html(note.content),
                "line_count": max(1, note.content.count("\n") + 1),
                "char_count": len(note.content),
                "search_text": _search_blob(
                    note.title,
                    note.content[:2000],
                    " ".join(_note_tags(note)),
                ),
                "edit_url": _build_account_redirect_url(
                    request,
                    "notes",
                    tag=active_tag,
                    search_query=active_search,
                    created=active_created,
                    month=active_month,
                    note_edit=note.id,
                ),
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
        return "No content"

    if paste.is_url or paste.view_mode == "link":
        return content

    return _excerpt_text(content)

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

def _bookmark_tags(bookmark: Bookmark) -> list[str]:
    return _deserialize_tags(getattr(bookmark, "tags_json", "[]"))

def _note_tags(note: Note) -> list[str]:
    return _deserialize_tags(getattr(note, "tags_json", "[]"))

def _truncate_text(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    return value[: max_length - 3].rstrip() + "..."

def _excerpt_text(content: str, *, max_lines: int = 8, max_chars: int = 340) -> str:
    normalized = content.replace("\r\n", "\n").strip()
    if not normalized:
        return "No content"

    lines = normalized.split("\n")
    excerpt = "\n".join(lines[:max_lines]).strip()
    if len(lines) > max_lines or len(excerpt) > max_chars:
        excerpt = excerpt[:max_chars].rstrip() + "..."
    return excerpt

def _note_content_html(content: str) -> Markup:
    return _note_rich_html(content)

def _note_preview_html(content: str) -> Markup:
    return _note_rich_html(content, max_lines=6, max_chars=320)

NOTE_TASK_RE = re.compile(r"^ {0,3}[-*+] \[([ xX])\](?:\s+(.*))?$")

def _note_rich_html(
    content: str,
    *,
    max_lines: int | None = None,
    max_chars: int | None = None,
) -> Markup:
    if max_lines is not None or max_chars is not None:
        normalized = _excerpt_text(
            content,
            max_lines=max_lines or 8,
            max_chars=max_chars or 340,
        )
    else:
        normalized = content.replace("\r\n", "\n").strip() or "No content"

    rendered_lines: list[str] = []
    task_index = 0
    for line in normalized.split("\n"):
        match = NOTE_TASK_RE.match(line)
        if match:
            checked = match.group(1).lower() == "x"
            label = _note_inline_html(match.group(2) or "")
            checked_attr = " checked" if checked else ""
            rendered_lines.append(
                f'<span class="note-task-item">'
                f'<input type="checkbox" class="task-checkbox" data-task-index="{task_index}"{checked_attr}> '
                f'{label}</span>'
            )
            task_index += 1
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

def _resolve_short_link_title(
    title: str | None,
    url: str,
    is_url: bool,
    *,
    allow_fetch: bool = True,
) -> str | None:
    if title or not is_url:
        return title
    return _short_link_site_title(url, allow_fetch=allow_fetch)

def _short_link_site_title(url: str, *, allow_fetch: bool = True) -> str | None:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None

    page_title = _fetch_title_in_threadpool(url, parsed) if allow_fetch else None
    if page_title:
        return page_title[:120]

    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host[:120] or None

_SHORT_LINK_FETCH_TIMEOUT = 3
_SHORT_LINK_FETCH_MAX_BYTES = 65536
_SHORT_LINK_MAX_REDIRECTS = 3
_SHORT_LINK_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_SHORT_LINK_ALLOWED_PORTS = {80, 443}
_TITLE_FETCH_MAX_WORKERS = 4
_TITLE_FETCH_SEMAPHORE = threading.BoundedSemaphore(_TITLE_FETCH_MAX_WORKERS)
_TITLE_FETCH_EXECUTOR = ThreadPoolExecutor(
    max_workers=_TITLE_FETCH_MAX_WORKERS,
    thread_name_prefix="rivulet-title-fetch",
)


def _fetch_title_in_threadpool(url: str, parsed_url) -> str | None:
    if not _TITLE_FETCH_SEMAPHORE.acquire(blocking=False):
        return None
    try:
        future = _TITLE_FETCH_EXECUTOR.submit(_run_title_fetch, url, parsed_url)
    except RuntimeError:
        _TITLE_FETCH_SEMAPHORE.release()
        return None
    try:
        return future.result(timeout=_SHORT_LINK_FETCH_TIMEOUT + 0.5)
    except FutureTimeoutError:
        if future.cancel():
            _TITLE_FETCH_SEMAPHORE.release()
        return None
    except Exception:
        return None


def _run_title_fetch(url: str, parsed_url) -> str | None:
    try:
        return _fetch_short_link_page_title(url, parsed_url)
    except Exception:
        return None
    finally:
        _TITLE_FETCH_SEMAPHORE.release()
_BLOCKED_IPV4_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "224.0.0.0/4",
        "240.0.0.0/4",
    )
)
_BLOCKED_IPV6_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "::/128",
        "::1/128",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "100::/64",
        "2001::/32",
        "2001:db8::/32",
        "2002::/16",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, addresses, timeout):
        super().__init__(host, port, timeout=timeout)
        self._pinned_addresses = addresses
        self._pinned_timeout = timeout

    def connect(self):
        self.sock = _connect_pinned_address(self._pinned_addresses, self.port, self._pinned_timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, addresses, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._pinned_addresses = addresses
        self._pinned_timeout = timeout

    def connect(self):
        raw_socket = _connect_pinned_address(self._pinned_addresses, self.port, self._pinned_timeout)
        try:
            self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)
        except Exception:
            raw_socket.close()
            raise


def _connect_pinned_address(addresses, port, timeout):
    last_error = None
    for family, raw_ip in addresses:
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            if family == socket.AF_INET6:
                sock.connect((raw_ip, port, 0, 0))
            else:
                sock.connect((raw_ip, port))
            return sock
        except OSError as exc:
            last_error = exc
            sock.close()
    raise last_error or OSError("No pinned address available")

def _fetch_short_link_page_title(url: str, parsed_url) -> str | None:
    current_url = url
    parsed = parsed_url
    deadline = time.monotonic() + _SHORT_LINK_FETCH_TIMEOUT
    for _hop in range(_SHORT_LINK_MAX_REDIRECTS + 1):
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        target = _resolve_short_link_target(parsed)
        if target is None:
            return None
        hostname, port, addresses = target
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        connection_class = _PinnedHTTPSConnection if parsed.scheme == "https" else _PinnedHTTPConnection
        connection = connection_class(hostname, port, addresses, remaining)
        try:
            request_path = parsed.path or "/"
            if parsed.query:
                request_path = f"{request_path}?{parsed.query}"
            connection.request(
                "GET",
                request_path,
                headers={
                    "User-Agent": "RivuletBin/1.0 (+https://localhost)",
                    "Accept": "text/html,application/xhtml+xml",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            if response.status in _SHORT_LINK_REDIRECT_STATUSES:
                location = response.getheader("Location")
                if not location:
                    return None
                current_url = urljoin(current_url, location.strip())
                parsed = urlparse(current_url)
                continue
            if not 200 <= response.status < 300:
                return None
            content_type = response.headers.get_content_type()
            if content_type not in {"text/html", "application/xhtml+xml"}:
                return None
            charset = response.headers.get_content_charset() or "utf-8"
            raw_body = bytearray()
            sock = getattr(connection, "sock", None)
            while len(raw_body) < _SHORT_LINK_FETCH_MAX_BYTES:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                if sock is not None:
                    sock.settimeout(remaining)
                chunk = response.read1(min(8192, _SHORT_LINK_FETCH_MAX_BYTES - len(raw_body)))
                if not chunk:
                    break
                raw_body.extend(chunk)
            try:
                snippet = raw_body.decode(charset, errors="ignore")
            except LookupError:
                snippet = raw_body.decode("utf-8", errors="ignore")
        except Exception:
            return None
        finally:
            connection.close()
        parser = _HTMLTitleExtractor()
        parser.feed(snippet)
        parser.close()
        return parser.title
    return None

def _resolve_short_link_target(parsed_url):
    if parsed_url.username is not None or parsed_url.password is not None:
        return None
    hostname = parsed_url.hostname
    if not hostname:
        return None
    try:
        explicit_port = parsed_url.port
    except ValueError:
        return None
    default_port = 443 if parsed_url.scheme == "https" else 80
    port = explicit_port or default_port
    if port not in _SHORT_LINK_ALLOWED_PORTS:
        return None
    try:
        resolved = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError:
        return None

    addresses = []
    for entry in resolved:
        family = entry[0]
        if family not in {socket.AF_INET, socket.AF_INET6}:
            continue
        raw_ip = entry[4][0]
        try:
            address = ipaddress.ip_address(raw_ip.split("%", 1)[0])
        except ValueError:
            return None
        if not _is_public_short_link_address(address):
            return None
        addresses.append((family, raw_ip))
    if not addresses:
        return None
    return hostname, port, addresses

def _is_public_short_link_address(address) -> bool:
    if isinstance(address, ipaddress.IPv4Address):
        if any(address in network for network in _BLOCKED_IPV4_NETWORKS):
            return False
    else:
        if address.ipv4_mapped is not None:
            return False
        if any(address in network for network in _BLOCKED_IPV6_NETWORKS):
            return False
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or not address.is_global
    ):
        return False
    return True

class _HTMLTitleExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._inside_title = False
        self._chunks: list[str] = []

    @property
    def title(self) -> str | None:
        text = " ".join(chunk.strip() for chunk in self._chunks if chunk.strip())
        normalized = " ".join(text.split())
        return normalized or None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title" and not self._chunks:
            self._inside_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._inside_title = False

    def handle_data(self, data: str) -> None:
        if self._inside_title:
            self._chunks.append(data)

def _bookmark_host(url: str) -> str:
    parsed = urlparse(url.strip())
    return parsed.netloc or parsed.path or url

def _bookmark_display_title(bookmark: Bookmark) -> str:
    return bookmark.title or _bookmark_host(bookmark.url)

def _bookmark_preview_text(bookmark: Bookmark) -> str:
    description = (bookmark.description or "").strip()
    return _truncate_text(description or bookmark.url, 260)

def _note_display_title(note: Note) -> str:
    if note.title:
        return note.title

    first_line = next((line.strip() for line in note.content.splitlines() if line.strip()), "")
    if not first_line:
        return "Untitled note"
    return _truncate_text(first_line, 72)

def _profile_user_label(user: User | None, language: str = "en") -> str:
    if user is None:
        return translate(language, "common.guest")
    return f"@{user.username}"

def _revision_event_label(event: str) -> str:
    if event == "created":
        return "Created"
    if event == "toggled":
        return "Checklist updated"
    return "Saved"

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
) -> str:
    return _build_account_redirect_url(
        request,
        tab,
        tag=tag,
        search_query=search_query,
        created=created,
        month=month,
    )

def _account_message(
    language: str,
    deleted: str | None,
    updated_tags: str | None = None,
    notice: str | None = None,
    imported_count: int | None = None,
) -> str | None:
    updated_slug = normalize_slug(updated_tags or "")
    if updated_slug:
        return translate(language, "notice.tags_updated", slug=updated_slug)

    if notice == "import_completed":
        return translate(language, "notice.import_completed", count=imported_count or 0)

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
        ),
        "next_url": _build_account_redirect_url(
            request,
            tab,
            tag=active_tag,
            search_query=search_query,
            month=next_month,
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

def _read_history_cookie(request: Request) -> list[dict[str, str]]:
    raw_cookie = request.cookies.get(HISTORY_COOKIE_NAME)
    if not raw_cookie:
        return []

    try:
        padded_cookie = raw_cookie + "=" * (-len(raw_cookie) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded_cookie.encode("utf-8")).decode("utf-8"))
    except (ValueError, json.JSONDecodeError):
        return []

    if not isinstance(payload, list):
        return []

    entries: list[dict[str, str]] = []
    seen_slugs: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            continue
        slug = normalize_slug(str(item.get("slug", "")))
        key = str(item.get("key", "")).strip()
        if not validate_slug(slug) or not key or slug in seen_slugs:
            continue
        seen_slugs.add(slug)
        entries.append({"slug": slug, "key": key})
        if len(entries) >= HISTORY_LIMIT:
            break

    return entries

def _write_history_cookie(response: Response, request: Request, entries: list[dict[str, str]]) -> None:
    secure = _is_https_request(request)
    if not entries:
        response.delete_cookie(
            HISTORY_COOKIE_NAME,
            httponly=True,
            secure=secure,
            samesite="lax",
        )
        return

    serialized = json.dumps(entries[:HISTORY_LIMIT], separators=(",", ":")).encode("utf-8")
    encoded = base64.urlsafe_b64encode(serialized).decode("utf-8").rstrip("=")
    response.set_cookie(
        HISTORY_COOKIE_NAME,
        encoded,
        max_age=60 * 60 * 24 * 365,
        httponly=True,
        secure=secure,
        samesite="lax",
    )

def _clear_history_cookie(response: Response, request: Request) -> None:
    _write_history_cookie(response, request, [])

def _set_history_cookie(
    response: Response,
    request: Request,
    slug: str,
    edit_key: str,
    previous_slug: str | None = None,
) -> None:
    updated_entries = [
        entry
        for entry in _read_history_cookie(request)
        if entry["slug"] not in {slug, previous_slug}
    ]
    updated_entries.insert(0, {"slug": slug, "key": edit_key})
    _write_history_cookie(response, request, updated_entries)

def _remove_history_slug(response: Response, request: Request, slug: str) -> None:
    updated_entries = [entry for entry in _read_history_cookie(request) if entry["slug"] != slug]
    _write_history_cookie(response, request, updated_entries)

def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _reveal_cookie_name(paste: Paste) -> str:
    return f"{REVEAL_COOKIE_PREFIX}{paste.id}"


def _reveal_signature(payload: str, settings: Settings) -> str:
    return hmac.new(
        settings.secret_salt.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _reveal_generation(paste: Paste, settings: Settings) -> str:
    material = f"reveal-generation:{paste.id}:{paste.edit_key}".encode("utf-8")
    return hmac.new(
        settings.secret_salt.encode("utf-8"),
        material,
        hashlib.sha256,
    ).hexdigest()[:32]


def _issue_reveal_token(
    paste: Paste,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> tuple[str, int]:
    reference = _as_utc(now) or datetime.now(timezone.utc)
    expires_at = int(reference.timestamp()) + REVEAL_GRANT_TTL_SECONDS
    generation = _reveal_generation(paste, settings)
    payload = f"{paste.id}.{generation}.{expires_at}.{secrets.token_urlsafe(12)}"
    return f"{payload}.{_reveal_signature(payload, settings)}", REVEAL_GRANT_TTL_SECONDS


def _verify_reveal_token(
    paste: Paste,
    token: str | None,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> bool:
    if not token:
        return False
    parts = token.split(".")
    if len(parts) != 5:
        return False
    paste_id, generation, expires_at_raw, nonce, signature = parts
    if paste_id != str(paste.id) or not nonce:
        return False
    payload = f"{paste_id}.{generation}.{expires_at_raw}.{nonce}"
    if not hmac.compare_digest(signature, _reveal_signature(payload, settings)):
        return False
    if not hmac.compare_digest(generation, _reveal_generation(paste, settings)):
        return False
    try:
        expires_at = int(expires_at_raw)
    except ValueError:
        return False
    reference = _as_utc(now) or datetime.now(timezone.utc)
    return expires_at > int(reference.timestamp())


def _has_valid_reveal_grant(
    request: Request,
    paste: Paste,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> bool:
    token = request.cookies.get(_reveal_cookie_name(paste))
    return _verify_reveal_token(paste, token, settings, now=now)


def _set_reveal_cookie(
    response: Response,
    request: Request,
    paste: Paste,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> None:
    token, max_age = _issue_reveal_token(paste, settings, now=now)
    response.set_cookie(
        _reveal_cookie_name(paste),
        token,
        max_age=max_age,
        path="/",
        httponly=True,
        secure=_is_https_request(request),
        samesite="lax",
    )


def _reveal_grace_active(paste: Paste, now: datetime | None = None) -> bool:
    if not is_view_limited(paste) or is_time_expired(paste, now):
        return False
    last_viewed_at = _as_utc(paste.last_viewed_at)
    if last_viewed_at is None:
        return False
    reference = _as_utc(now) or datetime.now(timezone.utc)
    return (reference - last_viewed_at).total_seconds() < REVEAL_GRANT_TTL_SECONDS


def _should_delete_expired_paste(paste: Paste, now: datetime | None = None) -> bool:
    if not is_paste_expired(paste, now):
        return False
    if is_time_expired(paste, now):
        return True
    return not _reveal_grace_active(paste, now)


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


def _claim_slug(session: Session, settings: Settings, custom_slug: str) -> str | None:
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

def _delete_paste_with_links(session: Session, paste: Paste, *, commit: bool = True) -> None:
    slug = paste.slug
    session.delete(paste)
    session.flush()
    session.query(PasteLink).filter(PasteLink.target_slug == slug).delete(synchronize_session=False)
    if commit:
        session.commit()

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

def _record_revision(session: Session, paste: Paste, editor: User | None, *, event: str) -> None:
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
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context=_base_context(
            request,
            settings,
            title="New paste",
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
    return templates.TemplateResponse(
        request=request,
        name="edit.html",
        context=_base_context(
            request,
            settings,
            title=f"Edit {paste.slug}",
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
