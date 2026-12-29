from __future__ import annotations

import secrets

from app.database import SessionLocal, init_database
from fastapi import (
    FastAPI,
    Request,
)
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from app.routers import account_routes, auth_routes, pages, paste_routes
from app.services import _purge_expired_pastes


app = FastAPI(title="Rivulet Bin")

app.mount("/static", StaticFiles(directory="app/static"), name="static")

class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        csrf_token = request.cookies.get("csrf_token")
        issue_csrf_cookie = not csrf_token
        if issue_csrf_cookie:
            csrf_token = secrets.token_hex(32)
        request.state.csrf_token = csrf_token
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "frame-ancestors 'none'"
        )
        if issue_csrf_cookie:
            is_https = request.url.scheme == "https"
            response.set_cookie("csrf_token", csrf_token, httponly=False, secure=is_https, samesite="strict", max_age=86400)
        return response

app.add_middleware(SecurityHeadersMiddleware)

@app.on_event("startup")
def on_startup() -> None:
    init_database()
    with SessionLocal() as session:
        _purge_expired_pastes(session)


app.include_router(pages.router)
app.include_router(auth_routes.router)
app.include_router(account_routes.router)
app.include_router(paste_routes.router)
