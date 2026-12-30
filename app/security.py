from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from collections import defaultdict
from datetime import datetime, timezone

from fastapi import Request, Response
from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.auth import AUTH_COOKIE_NAME, SESSION_TTL_SECONDS, create_session_token, read_session_token
from app.config import HOST_HEADER_RE, Settings, get_settings
from app.i18n import normalize_language, normalize_theme_preference
from app.models import Paste, User
from app.rendering import normalize_slug, validate_slug

HISTORY_COOKIE_NAME = "rivulet_history"
HISTORY_LIMIT = 20
LANGUAGE_COOKIE_NAME = "rivulet_lang"
THEME_COOKIE_NAME = "rivulet_theme"

_rate_limit_store: dict[str, list[float]] = defaultdict(list)
_rate_limit_windows: dict[str, float] = {}
_rate_limit_checks = 0
_RATE_LIMIT_PRUNE_INTERVAL = 128
RATE_LIMIT_WINDOW = 60.0
RATE_LIMIT_MAX = 30

REVEAL_GRANT_TTL_SECONDS = 600
REVEAL_COOKIE_PREFIX = "rivulet_reveal_"


class CSRFError(Exception):
    """Raised when a state-changing form fails CSRF validation."""


def check_rate_limit(key: str, *, limit: int = RATE_LIMIT_MAX, window: float = RATE_LIMIT_WINDOW) -> bool:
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
        prune_stale_rate_limits(now)
    return True


def prune_stale_rate_limits(now: float | None = None) -> int:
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


def client_ip(request: Request) -> str:
    client = request.client
    return client.host if client is not None and client.host else "unknown"


def wants_json_error(request: Request) -> bool:
    if request.url.path.startswith("/api/"):
        return True
    accept = request.headers.get("accept", "").lower()
    if "application/json" in accept:
        return True
    content_type = request.headers.get("content-type", "").lower()
    if content_type.startswith("application/json"):
        return True
    return request.headers.get("x-requested-with", "").lower() == "xmlhttprequest"


def assert_csrf(request: Request, form_token: str) -> None:
    cookie_token = request.cookies.get("csrf_token", "")
    if not cookie_token or not form_token or not hmac.compare_digest(cookie_token, form_token):
        raise CSRFError()


def valid_host_header(value: str | None) -> str | None:
    if not value:
        return None
    cleaned = value.strip()
    if not HOST_HEADER_RE.fullmatch(cleaned):
        return None
    return cleaned


def public_origin(request: Request, settings: Settings | None = None) -> str:
    resolved_settings = settings or getattr(request.state, "settings", None) or get_settings()
    if resolved_settings.public_base_url:
        return resolved_settings.public_base_url
    host = valid_host_header(request.headers.get("host"))
    if not host:
        return ""
    scheme = "https" if request.url.scheme == "https" else "http"
    return f"{scheme}://{host}"


def public_url(request: Request, settings: Settings | None, path: str) -> str:
    if not path.startswith("/"):
        path = f"/{path}"
    origin = public_origin(request, settings)
    return f"{origin}{path}" if origin else path


def is_https_request(request: Request) -> bool:
    return request.url.scheme == "https"


def current_user(request: Request, session: Session, settings: Settings) -> User | None:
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


def set_preference_cookies(response: Response, user: User, request: Request) -> None:
    secure = is_https_request(request)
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


def set_auth_cookie(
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
        secure=is_https_request(request),
        samesite="lax",
    )


def bump_session_version(session: Session, user_id: int) -> int:
    new_version = session.scalar(
        update(User)
        .where(User.id == user_id)
        .values(session_version=func.coalesce(User.session_version, 0) + 1)
        .returning(User.session_version)
    )
    session.commit()
    return int(new_version or 0)


def clear_auth_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        AUTH_COOKIE_NAME,
        httponly=True,
        secure=is_https_request(request),
        samesite="lax",
    )


def read_history_cookie(request: Request) -> list[dict[str, str]]:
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


def write_history_cookie(response: Response, request: Request, entries: list[dict[str, str]]) -> None:
    secure = is_https_request(request)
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


def clear_history_cookie(response: Response, request: Request) -> None:
    write_history_cookie(response, request, [])


def set_history_cookie(
    response: Response,
    request: Request,
    slug: str,
    edit_key: str,
    previous_slug: str | None = None,
) -> None:
    updated_entries = [
        entry
        for entry in read_history_cookie(request)
        if entry["slug"] not in {slug, previous_slug}
    ]
    updated_entries.insert(0, {"slug": slug, "key": edit_key})
    write_history_cookie(response, request, updated_entries)


def remove_history_slug(response: Response, request: Request, slug: str) -> None:
    updated_entries = [entry for entry in read_history_cookie(request) if entry["slug"] != slug]
    write_history_cookie(response, request, updated_entries)


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def reveal_cookie_name(paste: Paste) -> str:
    return f"{REVEAL_COOKIE_PREFIX}{paste.id}"


def reveal_signature(payload: str, settings: Settings) -> str:
    return hmac.new(
        settings.secret_salt.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def reveal_generation(paste: Paste, settings: Settings) -> str:
    material = f"reveal-generation:{paste.id}:{paste.edit_key}".encode("utf-8")
    return hmac.new(
        settings.secret_salt.encode("utf-8"),
        material,
        hashlib.sha256,
    ).hexdigest()[:32]


def issue_reveal_token(
    paste: Paste,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> tuple[str, int]:
    reference = as_utc(now) or datetime.now(timezone.utc)
    expires_at = int(reference.timestamp()) + REVEAL_GRANT_TTL_SECONDS
    generation = reveal_generation(paste, settings)
    payload = f"{paste.id}.{generation}.{expires_at}.{secrets.token_urlsafe(12)}"
    return f"{payload}.{reveal_signature(payload, settings)}", REVEAL_GRANT_TTL_SECONDS


def verify_reveal_token(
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
    if not hmac.compare_digest(signature, reveal_signature(payload, settings)):
        return False
    if not hmac.compare_digest(generation, reveal_generation(paste, settings)):
        return False
    try:
        expires_at = int(expires_at_raw)
    except ValueError:
        return False
    reference = as_utc(now) or datetime.now(timezone.utc)
    return expires_at > int(reference.timestamp())


def has_valid_reveal_grant(
    request: Request,
    paste: Paste,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> bool:
    token = request.cookies.get(reveal_cookie_name(paste))
    return verify_reveal_token(paste, token, settings, now=now)


def set_reveal_cookie(
    response: Response,
    request: Request,
    paste: Paste,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> None:
    token, max_age = issue_reveal_token(paste, settings, now=now)
    response.set_cookie(
        reveal_cookie_name(paste),
        token,
        max_age=max_age,
        path="/",
        httponly=True,
        secure=is_https_request(request),
        samesite="lax",
    )


__all__ = [
    "CSRFError",
    "HISTORY_COOKIE_NAME",
    "HISTORY_LIMIT",
    "LANGUAGE_COOKIE_NAME",
    "RATE_LIMIT_MAX",
    "RATE_LIMIT_WINDOW",
    "REVEAL_COOKIE_PREFIX",
    "REVEAL_GRANT_TTL_SECONDS",
    "THEME_COOKIE_NAME",
    "_RATE_LIMIT_PRUNE_INTERVAL",
    "_rate_limit_checks",
    "_rate_limit_store",
    "_rate_limit_windows",
    "as_utc",
    "assert_csrf",
    "bump_session_version",
    "check_rate_limit",
    "clear_auth_cookie",
    "clear_history_cookie",
    "client_ip",
    "current_user",
    "has_valid_reveal_grant",
    "is_https_request",
    "issue_reveal_token",
    "prune_stale_rate_limits",
    "public_origin",
    "public_url",
    "read_history_cookie",
    "remove_history_slug",
    "reveal_cookie_name",
    "reveal_generation",
    "reveal_signature",
    "set_auth_cookie",
    "set_history_cookie",
    "set_preference_cookies",
    "set_reveal_cookie",
    "valid_host_header",
    "verify_reveal_token",
    "wants_json_error",
    "write_history_cookie",
]
