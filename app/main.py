from __future__ import annotations

import logging
import re
import secrets
from contextlib import asynccontextmanager
from urllib.parse import urlparse

from sqlalchemy.exc import OperationalError, ProgrammingError

from app.config import Settings, get_settings
from app.database import SessionLocal
from fastapi import (
    FastAPI,
    Request,
)
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
)
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.base import BaseHTTPMiddleware

from app.paths import STATIC_DIRECTORY
from app.routers import account_routes, auth_routes, pages, paste_routes
from app.security import (
    CSRFError,
    check_rate_limit,
    client_ip,
    valid_host_header,
    wants_json_error,
)
from app.services import (
    _purge_expired_pastes,
    _render_error_page,
)


_KEY_QUERY_RE = re.compile(r"([?&]key=)[^&\s\"]+")

_SENSITIVE_PATH_PREFIXES = (
    "/raw/",
    "/edit/",
    "/revisions/",
    "/success/",
    "/open/",
    "/account",
    "/login",
    "/register",
    "/logout",
)


def _is_sensitive_path(path: str) -> bool:
    return any(path == prefix or path.startswith(prefix) for prefix in _SENSITIVE_PATH_PREFIXES)


_HTTP_ERROR_KEYS = {
    400: ("error.bad_request_title", "error.bad_request_message"),
    403: ("error.forbidden_title", "error.forbidden_message"),
    404: ("error.not_found_title", "error.not_found_message"),
    405: ("error.not_found_title", "error.not_found_message"),
    410: ("error.gone_title", "error.gone_message"),
    429: ("error.rate_limited_title", "error.rate_limited_message"),
}


def _redact_edit_keys(value: object) -> object:
    if isinstance(value, str) and "key=" in value:
        return _KEY_QUERY_RE.sub(r"\1[redacted]", value)
    return value


class _RedactEditKeysFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_redact_edit_keys(arg) for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: _redact_edit_keys(value) for key, value in record.args.items()}
        return True


_access_logger = logging.getLogger("uvicorn.access")
if not any(isinstance(existing, _RedactEditKeysFilter) for existing in _access_logger.filters):
    _access_logger.addFilter(_RedactEditKeysFilter())


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, settings: Settings):
        super().__init__(app)
        self.settings = settings

    @staticmethod
    def _apply_common_headers(response) -> None:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'"
        )

    async def dispatch(self, request: Request, call_next):
        settings = self.settings
        request.state.settings = settings
        if settings.public_base_url:
            parsed = urlparse(settings.public_base_url)
            request.scope["scheme"] = parsed.scheme
            headers = [
                (name, value)
                for name, value in request.scope.get("headers", [])
                if name.lower() != b"host"
            ]
            headers.append((b"host", parsed.netloc.encode("ascii")))
            request.scope["headers"] = headers
        elif valid_host_header(request.headers.get("host")) is None:
            response = PlainTextResponse("Invalid Host header", status_code=400)
            self._apply_common_headers(response)
            return response

        csrf_token = request.cookies.get("csrf_token")
        issue_csrf_cookie = not csrf_token
        if issue_csrf_cookie:
            csrf_token = secrets.token_hex(32)
        request.state.csrf_token = csrf_token

        response = None
        if request.method == "GET" and request.url.path == "/search":
            if not check_rate_limit(f"search:{client_ip(request)}", limit=30, window=60.0):
                response = _render_error_page(
                    request,
                    settings,
                    status_code=429,
                    title_key="error.rate_limited_title",
                    message_key="error.rate_limited_message",
                )
        if response is None:
            response = await call_next(request)
        self._apply_common_headers(response)
        if not request.url.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault("Pragma", "no-cache")
        if _is_sensitive_path(request.url.path):
            response.headers.setdefault("X-Robots-Tag", "noindex, nofollow")
        if issue_csrf_cookie:
            response.set_cookie(
                "csrf_token",
                csrf_token,
                httponly=False,
                secure=request.url.scheme == "https",
                samesite="strict",
                max_age=86400,
            )
        return response


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    try:
        with SessionLocal() as session:
            _purge_expired_pastes(session)
    except (OperationalError, ProgrammingError) as exc:
        message = str(exc).lower()
        if "no such table" in message or 'relation "pastes" does not exist' in message:
            raise RuntimeError(
                "Database schema is not initialized. Run `alembic upgrade head` before starting the app."
            ) from exc
        raise
    yield


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    app = FastAPI(
        title="Rivulet Bin",
        docs_url="/docs" if resolved_settings.enable_api_docs else None,
        redoc_url="/redoc" if resolved_settings.enable_api_docs else None,
        openapi_url="/openapi.json" if resolved_settings.enable_api_docs else None,
        lifespan=_lifespan,
    )

    app.mount("/static", StaticFiles(directory=str(STATIC_DIRECTORY)), name="static")
    app.add_middleware(SecurityHeadersMiddleware, settings=resolved_settings)

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        response = FileResponse(
            STATIC_DIRECTORY / "sw.js",
            media_type="application/javascript; charset=utf-8",
        )
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        headers = getattr(exc, "headers", None)
        if wants_json_error(request) or request.url.path.startswith(("/api/", "/raw/")):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=headers)
        title_key, message_key = _HTTP_ERROR_KEYS.get(
            exc.status_code,
            ("error.request_failed_title", "error.request_failed_message"),
        )
        response = _render_error_page(
            request,
            resolved_settings,
            status_code=exc.status_code,
            title_key=title_key,
            message_key=message_key,
        )
        if headers:
            for name, value in headers.items():
                response.headers.setdefault(name, value)
        return response

    @app.exception_handler(CSRFError)
    async def csrf_error_handler(request: Request, exc: CSRFError):
        if wants_json_error(request):
            return JSONResponse({"detail": "CSRF validation failed"}, status_code=403)
        return _render_error_page(
            request,
            resolved_settings,
            status_code=403,
            title_key="error.csrf_title",
            message_key="error.csrf_message",
        )

    app.include_router(pages.router)
    app.include_router(auth_routes.router)
    app.include_router(account_routes.router)
    app.include_router(paste_routes.router)
    return app


app = create_app()
