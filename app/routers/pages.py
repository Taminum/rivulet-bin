from __future__ import annotations

from fastapi import (
    APIRouter,
    Depends,
    Query,
    Request,
)
from app.access import (
    DEFAULT_VISIBILITY,
    public_search_conditions,
)
from app.config import (
    Settings,
    get_settings,
)
from app.database import get_session
from app.i18n import translate
from app.models import Paste
from fastapi.responses import HTMLResponse
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.security import current_user as get_current_user
from app.services import (
    PUBLIC_SEARCH_QUERY_MAX_LENGTH,
    PUBLIC_SEARCH_RESULT_LIMIT,
    VALID_MODE_VALUES,
    VALID_SYNTAX_VALUES,
    _base_context,
    _history_items,
    _purge_expired_pastes,
    _resolve_language,
    templates,
)


router = APIRouter()

LIKE_ESCAPE_CHAR = "!"

def _escape_like(value: str) -> str:
    return (
        value.replace(LIKE_ESCAPE_CHAR, LIKE_ESCAPE_CHAR * 2)
        .replace("%", f"{LIKE_ESCAPE_CHAR}%")
        .replace("_", f"{LIKE_ESCAPE_CHAR}_")
    )


@router.get("/", response_class=HTMLResponse)
def home(
    request: Request,
    mode: str | None = Query(default=None),
    syntax: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    current_user = get_current_user(request, session, settings)
    current_language = _resolve_language(request, current_user)
    requested_mode = mode if mode in VALID_MODE_VALUES else "auto"
    requested_syntax = syntax if syntax in VALID_SYNTAX_VALUES else "auto"
    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context=_base_context(
            request,
            settings,
            title=translate(current_language, "home.title"),
            current_user=current_user,
            syntax_management="auto",
            form_values={
                "title": "",
                "tags": "",
                "content": "",
                "custom_slug": "",
                "syntax": requested_syntax,
                "mode": requested_mode,
                "expires": "never",
                "visibility": DEFAULT_VISIBILITY,
            },
            error=None,
            history_items=_history_items(
                request,
                session,
                current_user=current_user,
                settings=settings,
            ),
        ),
    )

@router.get("/about", response_class=HTMLResponse)
def about(
    request: Request,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    current_user = get_current_user(request, session, settings)
    current_language = _resolve_language(request, current_user)
    return templates.TemplateResponse(
        request=request,
        name="about.html",
        context=_base_context(
            request,
            settings,
            title=translate(current_language, "site.about"),
            current_user=current_user,
        ),
    )

@router.get("/healthz")
def healthcheck() -> dict[str, str]:
    return {"status": "ok"}

@router.get("/search", response_class=HTMLResponse, name="search_page")
def search_page(
    request: Request,
    q: str = Query(default=""),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    current_user = get_current_user(request, session, settings)
    current_language = _resolve_language(request, current_user)
    _purge_expired_pastes(session)
    query = q.strip()[:PUBLIC_SEARCH_QUERY_MAX_LENGTH]
    results = []
    if query:
        pattern = f"%{_escape_like(query)}%"
        pastes = session.scalars(
            select(Paste).where(
                or_(
                    Paste.title.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
                    Paste.content.ilike(pattern, escape=LIKE_ESCAPE_CHAR),
                ),
                *public_search_conditions(),
            ).order_by(Paste.created_at.desc()).limit(PUBLIC_SEARCH_RESULT_LIMIT)
        ).all()
        origin = str(request.base_url).rstrip("/")
        for paste in pastes:
            public_url = origin + request.url_for("view_paste", slug=paste.slug).path
            preview = paste.content[:200].replace("\n", " ")
            results.append({
                "paste": paste,
                "public_url": public_url,
                "preview": preview,
            })

    return templates.TemplateResponse(
        request=request,
        name="search.html",
        context=_base_context(
            request,
            settings,
            title=translate(current_language, "search.title"),
            current_user=current_user,
            query=query,
            results=results,
        ),
    )
