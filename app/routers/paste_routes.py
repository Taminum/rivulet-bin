from __future__ import annotations

import base64

from fastapi import (
    APIRouter,
    Depends,
    Form,
    HTTPException,
    Query,
    Request,
    status,
)
from app.access import (
    VISIBILITY_PRIVATE,
    can_edit_paste,
    get_paste_access,
    has_edit_access,
    has_valid_edit_key,
    is_paste_expired,
    is_time_expired,
    is_view_limited,
    normalize_visibility,
    paste_visibility,
)
from app.config import (
    Settings,
    get_settings,
)
from app.database import get_session
from app.i18n import translate
from app.models import (
    Paste,
    PasteRevision,
    User,
)
from app.rendering import (
    decide_view_mode,
    generate_edit_key,
    normalize_slug,
    render_markdown,
    toggle_task_item,
)
from app.urls import normalize_external_url
from app.validation import detect_syntax, validate_content
from datetime import (
    datetime,
    timezone,
)
import time
from fastapi.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    RedirectResponse,
    Response,
)
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import (
    Session,
    joinedload,
)

from app.lifecycle import claim_slug, delete_paste_with_links, record_revision
from app.markdown_features import (
    apply_task_lists,
    apply_wiki_links,
    paste_backlinks,
    sync_stickers,
    sync_wiki_links,
)
from app.metadata_fetch import resolve_short_link_title
from app.paths import PDF_FONT_PATH
from app.security import (
    assert_csrf,
    check_rate_limit,
    client_ip as get_client_ip,
    current_user as get_current_user,
    has_valid_reveal_grant,
    public_url as build_public_url,
    remove_history_slug,
    set_history_cookie,
    set_reveal_cookie,
)
from app.services import (
    VALID_SYNTAX_VALUES,
    WRITE_RETRY_ATTEMPTS,
    WRITE_RETRY_BASE_DELAY,
    _assert_can_edit_paste,
    _base_context,
    _build_content_view,
    _can_user_delete_paste,
    _can_user_edit_paste,
    _changes_url,
    _cleanup_expired_paste,
    _confirm_open_response,
    _consume_paste_view,
    _edit_key_matches,
    _edit_url,
    _edit_with_error,
    _expired_paste_response,
    _expiry_status_text,
    _get_paste_or_404,
    _get_revision_or_404,
    _history_items,
    _home_with_error,
    _is_owned_by_user,
    _is_retryable_write_conflict,
    _maybe_attach_collaborator,
    _no_access_response,
    _paste_view_url,
    _profile_user_label,
    _render_error_page,
    _resolve_effective_syntax,
    _resolve_expiry,
    _resolve_language,
    _resolve_pygments_theme,
    _resolve_view_syntax,
    _revision_compare_url,
    _revision_event_label,
    _revision_snapshot_url,
    _validate_editor_options,
    _viewer_mode_label,
    _viewer_syntax_label,
    templates,
)
from app.tags import format_tags_input, normalize_tags, paste_tags, serialize_tags
from urllib.parse import urlencode
from app.rendering import pygments_theme_css
from app.revision_diff import build_revision_diff, encode_revision_diff


router = APIRouter()

_PDF_FONT_PATH = PDF_FONT_PATH
_PDF_FONT_FAMILY = "DejaVuSans"


def _sanitize_pdf_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    return "".join(
        ch
        for ch in text
        if ch == "\n" or (ch >= " " and ch != "\x7f" and not (0xD800 <= ord(ch) <= 0xDFFF))
    )


def _write_pdf_line(pdf, text: str, fpdf_exception: type[Exception]) -> None:
    try:
        pdf.multi_cell(0, 5, text=text, align="L", new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")
        return
    except fpdf_exception:
        pass
    without_astral = "".join(ch for ch in text if ord(ch) <= 0xFFFF)
    if without_astral and without_astral != text:
        try:
            pdf.multi_cell(
                0,
                5,
                text=without_astral,
                align="L",
                new_x="LMARGIN",
                new_y="NEXT",
                wrapmode="CHAR",
            )
            return
        except fpdf_exception:
            pass
    fallback = text.encode("ascii", errors="replace").decode("ascii")
    pdf.multi_cell(0, 5, text=fallback, align="L", new_x="LMARGIN", new_y="NEXT", wrapmode="CHAR")


def _build_paste_pdf(paste: Paste) -> bytes:
    from fpdf import FPDF
    from fpdf.errors import FPDFException

    if not _PDF_FONT_PATH.is_file():
        raise ImportError("PDF font is not available")

    pdf = FPDF()
    pdf.add_font(_PDF_FONT_FAMILY, fname=str(_PDF_FONT_PATH))
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font(_PDF_FONT_FAMILY, size=10)

    title = _sanitize_pdf_text(paste.title or paste.slug).strip() or paste.slug
    pdf.multi_cell(0, 5, text=title, align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font(_PDF_FONT_FAMILY, size=8)
    meta = f"Created: {paste.created_at.strftime('%Y-%m-%d %H:%M') if paste.created_at else 'N/A'} | Views: {paste.view_count} | Syntax: {paste.syntax}"
    pdf.multi_cell(0, 4, text=_sanitize_pdf_text(meta), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(5)

    pdf.set_font(_PDF_FONT_FAMILY, size=10)
    content = paste.content.replace("\r\n", "\n").replace("\r", "\n")
    if paste.is_encrypted:
        pdf_lines = ["Encrypted content"]
    elif content.strip():
        pdf_lines = content.split("\n")
    else:
        pdf_lines = ["Empty content"]
    for line in pdf_lines:
        text = _sanitize_pdf_text(line)
        if not text:
            pdf.ln(5)
            continue
        _write_pdf_line(pdf, text, FPDFException)

    return bytes(pdf.output())


def _paste_revision_stats(session: Session, paste_id: int) -> tuple[int, int]:
    row = session.execute(
        select(func.max(PasteRevision.revision_number), func.count(PasteRevision.id)).where(
            PasteRevision.paste_id == paste_id
        )
    ).one()
    latest = int(row[0] or 0)
    count = int(row[1] or 0)
    return count, latest


def _private_link_key(paste: Paste, current_user, key: str | None) -> str | None:
    if not key or paste_visibility(paste) != VISIBILITY_PRIVATE:
        return None
    if not has_valid_edit_key(paste, key) or _can_user_edit_paste(paste, current_user):
        return None
    return key


def _append_key(url: str, key: str | None) -> str:
    return f"{url}?{urlencode({'key': key})}" if key else url


@router.post("/preview", response_class=HTMLResponse, name="preview_markdown")
def preview_markdown(
    request: Request,
    content: str = Form(default=""),
    key: str = Form(default=""),
    csrf_token: str = Form(default=""),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    assert_csrf(request, csrf_token)
    if not check_rate_limit(f"preview:{get_client_ip(request)}", limit=120, window=60.0):
        return HTMLResponse(
            "Too many preview requests",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    if len(content) > settings.max_content_size:
        return HTMLResponse(
            "Content is too large to preview",
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )
    current_user = get_current_user(request, session, settings)
    current_language = _resolve_language(request, current_user)
    rendered = render_markdown(content)
    rendered = apply_wiki_links(
        rendered,
        session,
        current_user,
        key or None,
        language=current_language,
    )
    rendered = apply_task_lists(rendered, False)
    return HTMLResponse(str(rendered))


@router.post("/detect-syntax", name="detect_syntax")
def detect_syntax_endpoint(
    request: Request,
    content: str = Form(default=""),
    csrf_token: str = Form(default=""),
    settings: Settings = Depends(get_settings),
):
    assert_csrf(request, csrf_token)
    if not check_rate_limit(f"detect-syntax:{get_client_ip(request)}", limit=240, window=60.0):
        return JSONResponse(
            {"detail": "Too many syntax detection requests"},
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    if len(content) > settings.max_content_size:
        return JSONResponse(
            {"detail": "Content is too large to detect syntax"},
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
        )
    detected = detect_syntax(content)
    if detected not in VALID_SYNTAX_VALUES:
        detected = "auto"
    return {"syntax": detected}


def _view_redirect_url(request: Request, paste: Paste, key: str | None) -> str:
    path = request.url_for("view_paste", slug=paste.slug).path
    return _append_key(path, key)


@router.post("/publish")
def publish(
    request: Request,
    title: str = Form(default=""),
    tags: str = Form(default=""),
    content: str = Form(default=""),
    custom_slug: str = Form(default=""),
    syntax: str = Form(default="auto"),
    mode: str = Form(default="auto"),
    expires: str = Form(default="never"),
    visibility: str = Form(default=""),
    encrypted: str = Form(default=""),
    stickers: str = Form(default=""),
    csrf_token: str = Form(default=""),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
):
    assert_csrf(request, csrf_token)
    current_user = get_current_user(request, session, settings)
    current_language = _resolve_language(request, current_user)
    requested_visibility = normalize_visibility(visibility)
    is_encrypted = encrypted.strip().lower() in {"true", "on", "1"}
    syntax = syntax.strip().lower()
    mode = mode.strip().lower()
    if is_encrypted:
        # Zero-knowledge payload: an opaque base64 blob the server must not
        # parse, validate, or try to pretty-print.
        syntax = "text"
        mode = "code"
    title = title.strip()[:120] or None
    normalized_tags = normalize_tags(tags)
    effective_syntax = "text" if is_encrypted else _resolve_effective_syntax(content, syntax, mode)
    client_ip = get_client_ip(request)

    if not check_rate_limit(f"publish:{client_ip}", limit=10, window=60.0):
        return _home_with_error(
            request,
            settings,
            session,
            translate(current_language, "auth.error_rate_limited"),
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            expires=expires,
            visibility=requested_visibility,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    option_error = _validate_editor_options(syntax, mode, current_language)
    if option_error:
        return _home_with_error(
            request,
            settings,
            session,
            option_error,
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            expires=expires,
            visibility=requested_visibility,
        )

    if not content.strip():
        return _home_with_error(
            request,
            settings,
            session,
            translate(current_language, "error.empty_paste"),
            title or "",
            tags,
            content,
            custom_slug,
            syntax,
            mode,
            requested_syntax=syntax,
            expires=expires,
            visibility=requested_visibility,
        )

    if len(content) > settings.max_content_size:
        return _home_with_error(
            request,
            settings,
            session,
            translate(current_language, "error.content_limit", limit=settings.max_content_size),
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            expires=expires,
            visibility=requested_visibility,
        )

    stripped_content = content.strip()
    if is_encrypted:
        is_url, view_mode = False, "code"
        validation_issue = None
    else:
        if mode == "link":
            normalized_url = normalize_external_url(stripped_content)
            if normalized_url is None:
                return _home_with_error(
                    request,
                    settings,
                    session,
                    translate(current_language, "error.link_url"),
                    title or "",
                    tags,
                    content,
                    custom_slug,
                    effective_syntax,
                    mode,
                    requested_syntax=syntax,
                    expires=expires,
                    visibility=requested_visibility,
                )
            stripped_content = normalized_url
            is_url, view_mode = True, "link"
        else:
            is_url, view_mode = decide_view_mode(stripped_content, mode, effective_syntax)
            if is_url:
                normalized_url = normalize_external_url(stripped_content)
                if normalized_url is None:
                    is_url, view_mode = False, "code"
                else:
                    stripped_content = normalized_url
        allow_title_fetch = settings.enable_title_fetch and check_rate_limit(
            f"title-fetch:{client_ip}", limit=10, window=60.0
        )
        title = resolve_short_link_title(title, stripped_content, is_url, allow_fetch=allow_title_fetch)
        validation_issue = None if is_url else validate_content(content, effective_syntax)
    if validation_issue:
        return _home_with_error(
            request,
            settings,
            session,
            validation_issue.to_message(effective_syntax),
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            validation_issue=validation_issue,
            requested_syntax=syntax,
            expires=expires,
            visibility=requested_visibility,
        )

    expire_at, expire_after_views = _resolve_expiry(expires)
    owner_id = current_user.id if current_user else None
    slug_error = translate(current_language, "error.slug_unavailable")
    custom_slug_requested = bool(normalize_slug(custom_slug))
    attempts = 1 if custom_slug_requested else WRITE_RETRY_ATTEMPTS
    paste: Paste | None = None
    for attempt in range(attempts):
        slug = claim_slug(session, settings, custom_slug)
        if slug is None:
            break
        candidate = Paste(
            slug=slug,
            title=title,
            tags_json=serialize_tags(normalized_tags),
            content=stripped_content if is_url else content,
            syntax=effective_syntax,
            view_mode=view_mode,
            is_url=is_url,
            is_encrypted=is_encrypted,
            visibility=requested_visibility,
            edit_key=generate_edit_key(),
            expire_at=expire_at,
            expire_after_views=expire_after_views,
            owner_id=owner_id,
            creator_id=owner_id,
            last_editor_id=owner_id,
        )
        try:
            session.add(candidate)
            session.flush()
            if view_mode == "markdown" and not is_encrypted:
                sync_wiki_links(session, candidate, content)
            if not is_encrypted:
                sync_stickers(session, candidate, stickers)
            editor = session.get(User, owner_id) if owner_id else None
            record_revision(session, candidate, editor, event="created")
            session.commit()
            paste = candidate
            break
        except (IntegrityError, OperationalError) as exc:
            session.rollback()
            if not _is_retryable_write_conflict(exc):
                raise
            if custom_slug_requested or attempt == attempts - 1:
                break
            time.sleep(WRITE_RETRY_BASE_DELAY * (attempt + 1))

    if paste is None:
        error_message = (
            slug_error
            if custom_slug_requested
            else translate(current_language, "error.slug_allocation_failed")
        )
        return _home_with_error(
            request,
            settings,
            session,
            error_message,
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            expires=expires,
            visibility=requested_visibility,
        )

    success_url = request.url_for("success_page", slug=paste.slug).path
    response = RedirectResponse(
        url=f"{success_url}?{urlencode({'key': paste.edit_key})}",
        status_code=status.HTTP_303_SEE_OTHER,
    )
    set_history_cookie(response, request, paste.slug, paste.edit_key)
    return response

@router.get("/success/{slug}", response_class=HTMLResponse, name="success_page")
def success_page(
    slug: str,
    request: Request,
    key: str | None = Query(default=None),
    updated: int = Query(default=0),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    access = get_paste_access(paste, current_user, key)
    if access.expired:
        return _expired_paste_response(request, session, settings, paste, current_user)
    if not access.can_read:
        return _no_access_response(request, settings, current_user)
    if (
        is_view_limited(paste)
        and not has_edit_access(paste, current_user, key)
        and not has_valid_reveal_grant(request, paste, settings)
    ):
        return _no_access_response(request, settings, current_user)
    current_language = _resolve_language(request, current_user)
    link_key = _private_link_key(paste, current_user, key)
    public_url = _append_key(
        build_public_url(request, settings, request.url_for("view_paste", slug=paste.slug).path),
        link_key,
    )
    raw_url = _append_key(
        build_public_url(request, settings, request.url_for("raw_paste", slug=paste.slug).path),
        link_key,
    )
    edit_url = build_public_url(request, settings, request.url_for("edit_paste_form", slug=paste.slug).path)
    if key:
        edit_url = f"{edit_url}?{urlencode({'key': key})}"
    changes_url = _changes_url(request, paste, current_user, key)

    return templates.TemplateResponse(
        request=request,
        name="success.html",
        context=_base_context(
            request,
            settings,
            title=translate(current_language, "success.title"),
            current_user=current_user,
            paste=paste,
            tags=paste_tags(paste),
            public_url=public_url,
            raw_url=raw_url,
            view_url=public_url,
            edit_url=edit_url,
            changes_url=changes_url,
            visibility_value=paste_visibility(paste),
            view_mode_label=_viewer_mode_label(paste.view_mode, current_language),
            show_edit=has_edit_access(paste, current_user, key),
            updated=bool(updated),
            is_owned_by_current_user=_is_owned_by_user(paste, current_user),
            expiry_text=_expiry_status_text(paste, current_language),
        ),
    )

@router.get("/raw/{slug}", response_class=PlainTextResponse, name="raw_paste")
def raw_paste(
    slug: str,
    request: Request,
    key: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> PlainTextResponse:
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    raw_language = _resolve_language(request, current_user)
    now = datetime.now(timezone.utc)
    if is_time_expired(paste, now):
        _cleanup_expired_paste(session, paste, now)
        return PlainTextResponse(translate(raw_language, "raw.not_found"), status_code=status.HTTP_404_NOT_FOUND)
    access = get_paste_access(paste, current_user, key)
    grant_valid = has_valid_reveal_grant(request, paste, settings, now=now)
    if access.reason == "private" and not grant_valid:
        return PlainTextResponse(translate(raw_language, "raw.private"), status_code=status.HTTP_403_FORBIDDEN)
    if is_view_limited(paste):
        if not grant_valid:
            if access.expired:
                _cleanup_expired_paste(session, paste, now)
                return PlainTextResponse(translate(raw_language, "raw.not_found"), status_code=status.HTTP_404_NOT_FOUND)
            return PlainTextResponse(
                translate(raw_language, "raw.open_first"),
                status_code=status.HTTP_403_FORBIDDEN,
                headers={"X-Robots-Tag": "noindex, nofollow"},
            )
    else:
        if access.expired:
            _cleanup_expired_paste(session, paste, now)
            return PlainTextResponse(translate(raw_language, "raw.not_found"), status_code=status.HTTP_404_NOT_FOUND)
        if not access.can_read:
            return PlainTextResponse(translate(raw_language, "raw.private"), status_code=status.HTTP_403_FORBIDDEN)
    return PlainTextResponse(
        paste.content,
        headers={"X-Robots-Tag": "noindex, nofollow"},
    )

@router.get("/edit/{slug}", response_class=HTMLResponse, name="edit_paste_form")
def edit_paste_form(
    slug: str,
    request: Request,
    key: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    _assert_can_edit_paste(paste, key, current_user)
    if is_paste_expired(paste):
        return _expired_paste_response(request, session, settings, paste, current_user)
    current_language = _resolve_language(request, current_user)
    collaboration_joined = _maybe_attach_collaborator(session, paste, current_user, key)
    form_key = paste.edit_key if _is_owned_by_user(paste, current_user) else (key or paste.edit_key)
    unsafe_link_warning = (
        (paste.is_url or paste.view_mode == "link")
        and not paste.is_encrypted
        and normalize_external_url(paste.content) is None
    )
    link_key = _private_link_key(paste, current_user, key)
    public_url = _append_key(
        build_public_url(request, settings, request.url_for("view_paste", slug=paste.slug).path),
        link_key,
    )
    raw_url = _append_key(
        build_public_url(request, settings, request.url_for("raw_paste", slug=paste.slug).path),
        link_key,
    )
    pdf_url = _append_key(
        build_public_url(request, settings, request.url_for("export_pdf", slug=paste.slug).path),
        link_key,
    )
    share_edit_url = build_public_url(
        request, settings, request.url_for("edit_paste_form", slug=paste.slug).path
    )
    share_edit_url = f"{share_edit_url}?{urlencode({'key': paste.edit_key})}"
    revision_count, latest_revision_number = _paste_revision_stats(session, paste.id)
    return templates.TemplateResponse(
        request=request,
        name="edit.html",
        context=_base_context(
            request,
            settings,
            title=f"{translate(current_language, 'common.edit')} {paste.slug}",
            current_user=current_user,
            paste=paste,
            key=form_key,
            changes_url=_changes_url(request, paste, current_user, key),
            view_url=_paste_view_url(request, paste, current_user, key),
            public_url=public_url,
            raw_url=raw_url,
            pdf_url=pdf_url,
            share_edit_url=share_edit_url,
            revision_count=revision_count,
            latest_revision_number=latest_revision_number,
            collaboration_joined=collaboration_joined,
            unsafe_link_warning=unsafe_link_warning,
            syntax_management="manual",
            form_values={
                "title": paste.title or "",
                "tags": format_tags_input(paste_tags(paste)),
                "content": paste.content,
                "custom_slug": paste.slug,
                "syntax": paste.syntax,
                "mode": paste.view_mode,
                "visibility": paste_visibility(paste),
            },
            error=None,
            history_items=_history_items(
                request,
                session,
                current_slug=paste.slug,
                current_user=current_user,
                settings=settings,
            ),
        ),
    )

@router.post("/edit/{slug}")
def edit_paste(
    slug: str,
    request: Request,
    key: str = Form(default=""),
    title: str = Form(default=""),
    tags: str = Form(default=""),
    content: str = Form(default=""),
    custom_slug: str = Form(default=""),
    syntax: str = Form(default="auto"),
    mode: str = Form(default="auto"),
    visibility: str = Form(default=""),
    stickers: str = Form(default=""),
    csrf_token: str = Form(default=""),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
):
    assert_csrf(request, csrf_token)
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    current_language = _resolve_language(request, current_user)
    _assert_can_edit_paste(paste, key, current_user)
    if is_paste_expired(paste):
        return _expired_paste_response(request, session, settings, paste, current_user)
    requested_visibility = normalize_visibility(visibility, fallback=paste_visibility(paste))
    _maybe_attach_collaborator(session, paste, current_user, key)
    previous_slug = paste.slug
    # Encryption status is fixed at publish time; the edit form only carries
    # a re-encrypted payload for pastes that were created encrypted.
    is_encrypted = paste.is_encrypted

    syntax = syntax.strip().lower()
    mode = mode.strip().lower()
    if is_encrypted:
        syntax = "text"
        mode = "code"
    title = title.strip()[:120] or None
    normalized_tags = normalize_tags(tags)
    effective_syntax = "text" if is_encrypted else _resolve_effective_syntax(content, syntax, mode)
    client_ip = get_client_ip(request)

    if not check_rate_limit(f"edit:{client_ip}", limit=20, window=60.0):
        return _edit_with_error(
            request,
            settings,
            session,
            paste,
            key,
            translate(current_language, "auth.error_rate_limited"),
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            visibility=requested_visibility,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    option_error = _validate_editor_options(syntax, mode, current_language)
    if option_error:
        return _edit_with_error(
            request,
            settings,
            session,
            paste,
            key,
            option_error,
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            visibility=requested_visibility,
        )

    if not content.strip():
        return _edit_with_error(
            request,
            settings,
            session,
            paste,
            key,
            translate(current_language, "error.empty_paste"),
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            visibility=requested_visibility,
        )

    if len(content) > settings.max_content_size:
        return _edit_with_error(
            request,
            settings,
            session,
            paste,
            key,
            translate(current_language, "error.content_limit", limit=settings.max_content_size),
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            visibility=requested_visibility,
        )

    stripped_content = content.strip()
    if is_encrypted:
        is_url, view_mode = False, "code"
        validation_issue = None
    else:
        if mode == "link":
            normalized_url = normalize_external_url(stripped_content)
            if normalized_url is None:
                return _edit_with_error(
                    request,
                    settings,
                    session,
                    paste,
                    key,
                    translate(current_language, "error.link_url"),
                    title or "",
                    tags,
                    content,
                    custom_slug,
                    effective_syntax,
                    mode,
                    requested_syntax=syntax,
                    visibility=requested_visibility,
                )
            stripped_content = normalized_url
            is_url, view_mode = True, "link"
        else:
            is_url, view_mode = decide_view_mode(stripped_content, mode, effective_syntax)
            if is_url:
                normalized_url = normalize_external_url(stripped_content)
                if normalized_url is None:
                    is_url, view_mode = False, "code"
                else:
                    stripped_content = normalized_url
        allow_title_fetch = settings.enable_title_fetch and check_rate_limit(
            f"title-fetch:{client_ip}", limit=10, window=60.0
        )
        title = resolve_short_link_title(title, stripped_content, is_url, allow_fetch=allow_title_fetch)
        validation_issue = None if is_url else validate_content(content, effective_syntax)
    if validation_issue:
        return _edit_with_error(
            request,
            settings,
            session,
            paste,
            key,
            validation_issue.to_message(effective_syntax),
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            validation_issue=validation_issue,
            requested_syntax=syntax,
            visibility=requested_visibility,
        )

    slug_error = translate(current_language, "error.slug_unavailable")
    retry_error = translate(current_language, "error.edit_conflict")
    original_paste_id = paste.id
    editor_id = current_user.id if current_user else None
    saved_paste: Paste | None = None
    for attempt in range(WRITE_RETRY_ATTEMPTS):
        current_paste = session.scalar(
            select(Paste).where(Paste.id == original_paste_id).with_for_update()
        )
        if current_paste is None:
            raise HTTPException(status_code=404, detail="Paste not found")
        if is_paste_expired(current_paste):
            return _expired_paste_response(request, session, settings, current_paste, current_user)
        previous_slug = current_paste.slug
        requested_slug = normalize_slug(custom_slug)
        if requested_slug != current_paste.slug:
            claimed = claim_slug(session, settings, requested_slug)
            if claimed is None:
                return _edit_with_error(
                    request,
                    settings,
                    session,
                    current_paste,
                    key,
                    slug_error,
                    title or "",
                    tags,
                    content,
                    custom_slug,
                    effective_syntax,
                    mode,
                    requested_syntax=syntax,
                    visibility=requested_visibility,
                )
            current_paste.slug = claimed
        try:
            current_paste.title = title
            current_paste.tags_json = serialize_tags(normalized_tags)
            current_paste.content = stripped_content if is_url else content
            current_paste.syntax = effective_syntax
            current_paste.view_mode = view_mode
            current_paste.is_url = is_url
            current_paste.visibility = requested_visibility
            current_paste.last_editor_id = editor_id
            current_paste.updated_at = datetime.now(timezone.utc)
            session.add(current_paste)
            session.flush()
            sync_wiki_links(
                session,
                current_paste,
                content if (view_mode == "markdown" and not is_encrypted) else "",
            )
            if not is_encrypted:
                sync_stickers(session, current_paste, stickers)
            editor = session.get(User, editor_id) if editor_id else None
            record_revision(session, current_paste, editor, event="saved")
            session.commit()
            saved_paste = current_paste
            break
        except (IntegrityError, OperationalError) as exc:
            session.rollback()
            if not _is_retryable_write_conflict(exc):
                raise
            if attempt == WRITE_RETRY_ATTEMPTS - 1:
                break
            time.sleep(WRITE_RETRY_BASE_DELAY * (attempt + 1))

    if saved_paste is None:
        fallback_paste = session.scalar(select(Paste).where(Paste.id == original_paste_id))
        if fallback_paste is None:
            raise HTTPException(status_code=404, detail="Paste not found")
        return _edit_with_error(
            request,
            settings,
            session,
            fallback_paste,
            key,
            retry_error,
            title or "",
            tags,
            content,
            custom_slug,
            effective_syntax,
            mode,
            requested_syntax=syntax,
            visibility=requested_visibility,
            status_code=status.HTTP_409_CONFLICT,
        )

    success_url = request.url_for("success_page", slug=saved_paste.slug).path
    redirect_target = f"{success_url}?{urlencode({'key': key, 'updated': 1})}"
    response = RedirectResponse(url=redirect_target, status_code=status.HTTP_303_SEE_OTHER)
    editor = session.get(User, editor_id) if editor_id else None
    history_key = key or (saved_paste.edit_key if _can_user_edit_paste(saved_paste, editor) else "")
    if history_key:
        set_history_cookie(response, request, saved_paste.slug, history_key, previous_slug=previous_slug)
    elif previous_slug and previous_slug != saved_paste.slug:
        remove_history_slug(response, request, previous_slug)
    return response

@router.post("/edit/{slug}/delete")
def delete_paste_with_key(
    slug: str,
    request: Request,
    key: str = Form(default=""),
    csrf_token: str = Form(default=""),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    assert_csrf(request, csrf_token)
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    if not _edit_key_matches(paste, key) and not _can_user_delete_paste(paste, current_user):
        raise HTTPException(status_code=403, detail="You can only delete your own paste")

    deleted_slug = paste.slug
    delete_paste_with_links(session, paste)
    response = RedirectResponse(url="/", status_code=status.HTTP_303_SEE_OTHER)
    remove_history_slug(response, request, deleted_slug)
    return response

def _revision_timestamp(value, language: str) -> str:
    if value is None:
        return translate(language, "common.just_now")
    return value.strftime("%Y-%m-%d %H:%M")


def _revision_rendered_markdown(
    content: str,
    view_mode: str,
    session: Session,
    current_user: User | None,
    key: str | None,
    language: str,
):
    if view_mode != "markdown":
        return None
    rendered = render_markdown(content)
    rendered = apply_wiki_links(rendered, session, current_user, key, language=language)
    return apply_task_lists(rendered, False)


def _revision_compare_url_with(
    request: Request,
    paste: Paste,
    base_number: int,
    target_number: int | None,
    current_user: User | None,
    key: str | None,
) -> str:
    url = _revision_compare_url(request, paste, base_number, current_user, key)
    if target_number is None:
        return url
    separator = "&" if "?" in url else "?"
    return f"{url}{separator}{urlencode({'with': target_number})}"


def _revision_entries(
    request: Request,
    paste: Paste,
    revisions: list[PasteRevision],
    *,
    selected_number: int | None,
    current_user: User | None,
    key: str | None,
    language: str,
) -> list[dict[str, object]]:
    latest_number = revisions[0].revision_number if revisions else 0
    entries: list[dict[str, object]] = []
    for revision in revisions:
        entries.append(
            {
                "revision": revision,
                "number": revision.revision_number,
                "is_latest": revision.revision_number == latest_number,
                "is_selected": revision.revision_number == selected_number,
                "snapshot_url": _revision_snapshot_url(request, paste, revision.revision_number, current_user, key),
                "compare_url": _revision_compare_url(request, paste, revision.revision_number, current_user, key),
                "event_label": _revision_event_label(revision.event, language),
                "view_mode_label": _viewer_mode_label(revision.view_mode, language),
                "editor_label": _profile_user_label(revision.editor, language),
                "created_display": _revision_timestamp(revision.created_at, language),
            }
        )
    return entries


def _revision_workbench_context(
    request: Request,
    session: Session,
    paste: Paste,
    revisions: list[PasteRevision],
    *,
    base_revision: PasteRevision,
    target_revision: PasteRevision | None,
    current_user: User | None,
    key: str | None,
    language: str,
) -> dict[str, object]:
    latest_number = revisions[0].revision_number if revisions else base_revision.revision_number
    base_number = base_revision.revision_number
    base_content = base_revision.content
    if target_revision is None:
        target_content = paste.content
        target_number = latest_number
        target_is_current = True
        target_view_mode = paste.view_mode
        target_date = paste.updated_at
        target_author = _profile_user_label(paste.last_editor or paste.creator, language)
        target_label = f"{translate(language, 'common.current')} · v{latest_number}"
    else:
        target_content = target_revision.content
        target_number = target_revision.revision_number
        target_is_current = False
        target_view_mode = target_revision.view_mode
        target_date = target_revision.created_at
        target_author = _profile_user_label(target_revision.editor, language)
        target_label = translate(language, "revisions.snapshot_eyebrow", number=target_number)

    diff = build_revision_diff(base_content, target_content)
    base_date = _revision_timestamp(base_revision.created_at, language)
    base_author = _profile_user_label(base_revision.editor, language)
    target_date_display = _revision_timestamp(target_date, language)

    preview_panels: list[dict[str, object]] = []
    base_markdown = _revision_rendered_markdown(
        base_content, base_revision.view_mode, session, current_user, key, language
    )
    if base_markdown is not None:
        preview_panels.append(
            {
                "role": "base",
                "label": translate(language, "revisions.snapshot_eyebrow", number=base_number),
                "meta": f"{base_date} · {base_author}",
                "rendered_markdown": base_markdown,
            }
        )
    target_markdown = _revision_rendered_markdown(
        target_content, target_view_mode, session, current_user, key, language
    )
    if target_markdown is not None:
        preview_panels.append(
            {
                "role": "target",
                "label": target_label,
                "meta": f"{target_date_display} · {target_author}",
                "rendered_markdown": target_markdown,
            }
        )

    target_options: list[dict[str, object]] = [
        {
            "value": "current",
            "label": translate(language, "revisions.current_with_version", number=latest_number),
            "url": _revision_compare_url_with(request, paste, base_number, None, current_user, key),
            "is_selected": target_is_current,
        }
    ]
    for revision in revisions:
        number = revision.revision_number
        if number == latest_number:
            continue
        target_options.append(
            {
                "value": str(number),
                "label": f"v{number}",
                "url": _revision_compare_url_with(request, paste, base_number, number, current_user, key),
                "is_selected": (not target_is_current) and target_number == number,
            }
        )

    return {
        "revision_entries": _revision_entries(
            request,
            paste,
            revisions,
            selected_number=base_number,
            current_user=current_user,
            key=key,
            language=language,
        ),
        "revision_count": len(revisions),
        "base_revision": base_revision,
        "base_number": base_number,
        "target_number": target_number,
        "target_is_current": target_is_current,
        "target_label": target_label,
        "base_head": {
            "label": translate(language, "revisions.snapshot_eyebrow", number=base_number),
            "date": base_date,
            "author": base_author,
        },
        "target_head": {
            "label": target_label,
            "date": target_date_display,
            "author": target_author,
        },
        "diff_payload_b64": encode_revision_diff(diff),
        "diff_stats": diff["stats"],
        "diff_has_changes": diff["has_changes"],
        "diff_base_line_count": diff["base_line_count"],
        "diff_target_line_count": diff["target_line_count"],
        "preview_panels": preview_panels,
        "compare_base_url": _revision_compare_url(request, paste, base_number, current_user, key),
        "target_options": target_options,
        "compare_summary": (
            translate(language, "revisions.current_vs", number=base_number)
            if target_is_current
            else f"v{base_number} → v{target_number}"
        ),
        "snapshot_url": _revision_snapshot_url(request, paste, base_number, current_user, key),
        "has_workbench": True,
    }


def _revision_share_context(
    request: Request,
    settings: Settings,
    paste: Paste,
    current_user: User | None,
    key: str | None,
    language: str,
    visibility_value: str,
    display_syntax: str,
) -> dict[str, object]:
    link_key = _private_link_key(paste, current_user, key)
    can_edit = can_edit_paste(paste, current_user, key)
    raw_path = _append_key(request.url_for("raw_paste", slug=paste.slug).path, link_key)
    pdf_path = _append_key(request.url_for("export_pdf", slug=paste.slug).path, link_key)
    public_path = _append_key(request.url_for("view_paste", slug=paste.slug).path, link_key)
    share_public_url = build_public_url(request, settings, public_path)
    share_raw_url = build_public_url(request, settings, raw_path)
    share_pdf_url = build_public_url(request, settings, pdf_path)
    share_edit_url = build_public_url(
        request, settings, request.url_for("edit_paste_form", slug=paste.slug).path
    )
    if can_edit:
        share_edit_url = f"{share_edit_url}?{urlencode({'key': paste.edit_key})}"
    return {
        "raw_url": raw_path,
        "pdf_url": pdf_path,
        "public_url": share_public_url,
        "share_title": paste.title or paste.slug,
        "share_sub": (
            f"{paste.slug} · {display_syntax} · "
            f"{translate(language, 'visibility.' + visibility_value)}"
        ),
        "share_public_url": share_public_url,
        "share_raw_url": share_raw_url,
        "share_pdf_url": share_pdf_url,
        "share_edit_url": share_edit_url,
        "share_has_raw": not paste.is_url,
        "share_has_pdf": True,
        "share_has_edit": can_edit,
        "share_encrypted": paste.is_encrypted,
    }


def _revision_page_base_context(
    request: Request,
    settings: Settings,
    paste: Paste,
    revisions: list[PasteRevision],
    current_user: User | None,
    key: str | None,
    language: str,
    *,
    title: str,
) -> dict[str, object]:
    latest_number = revisions[0].revision_number if revisions else 0
    visibility_value = paste_visibility(paste)
    resolved_syntax = _viewer_syntax_label(
        paste.syntax,
        _resolve_view_syntax(paste.content, paste.syntax, paste.view_mode),
        paste.view_mode,
    )
    return _base_context(
        request,
        settings,
        title=title,
        current_user=current_user,
        paste=paste,
        tags=paste_tags(paste),
        visibility_value=visibility_value,
        visibility_label=translate(language, f"visibility.{visibility_value}_short"),
        view_mode_label=_viewer_mode_label(paste.view_mode, language),
        display_syntax=resolved_syntax,
        creator_label=_profile_user_label(paste.creator, language),
        last_editor_label=_profile_user_label(paste.last_editor, language),
        current_view_url=_paste_view_url(request, paste, current_user, key),
        current_edit_url=_edit_url(request, paste, current_user, key),
        revisions_url=_changes_url(request, paste, current_user, key),
        latest_number=latest_number,
        revision_count=len(revisions),
        paste_line_count=max(1, paste.content.count("\n") + 1),
        paste_char_count=len(paste.content),
        revision_entries=[],
        base_revision=None,
        base_number=0,
        target_number=latest_number,
        target_is_current=True,
        target_label=f"{translate(language, 'common.current')} · v{latest_number}",
        base_head={"label": "", "date": "", "author": ""},
        target_head={"label": "", "date": "", "author": ""},
        diff_payload_b64="",
        diff_stats={"added": 0, "removed": 0, "modified": 0},
        diff_has_changes=False,
        diff_base_line_count=0,
        diff_target_line_count=0,
        preview_panels=[],
        compare_base_url="",
        target_options=[],
        compare_summary="",
        snapshot_url="",
        has_workbench=False,
        **_revision_share_context(
            request,
            settings,
            paste,
            current_user,
            key,
            language,
            visibility_value,
            resolved_syntax,
        ),
    )


def _load_revisions(session: Session, paste_id: int) -> list[PasteRevision]:
    return list(
        session.scalars(
            select(PasteRevision)
            .options(joinedload(PasteRevision.editor))
            .where(PasteRevision.paste_id == paste_id)
            .order_by(PasteRevision.revision_number.desc())
        ).all()
    )


def _resolve_with_revision(
    session: Session,
    paste: Paste,
    revisions: list[PasteRevision],
    with_value: str | None,
) -> PasteRevision | None:
    if not with_value or with_value.strip().lower() == "current":
        return None
    try:
        number = int(with_value.strip())
    except ValueError:
        return None
    if number <= 0:
        return None
    if not any(revision.revision_number == number for revision in revisions):
        return None
    return _get_revision_or_404(session, paste.id, number)


@router.get("/revisions/{slug}", response_class=HTMLResponse, name="revisions_page")
def revisions_page(
    slug: str,
    request: Request,
    key: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    _assert_can_edit_paste(paste, key, current_user)
    if is_paste_expired(paste):
        return _expired_paste_response(request, session, settings, paste, current_user)
    current_language = _resolve_language(request, current_user)

    revisions = _load_revisions(session, paste.id)
    context = _revision_page_base_context(
        request,
        settings,
        paste,
        revisions,
        current_user,
        key,
        current_language,
        title=f"{translate(current_language, 'common.changes')} {paste.slug}",
    )
    if revisions:
        base_revision = revisions[1] if len(revisions) > 1 else revisions[0]
        context.update(
            _revision_workbench_context(
                request,
                session,
                paste,
                revisions,
                base_revision=base_revision,
                target_revision=None,
                current_user=current_user,
                key=key,
                language=current_language,
            )
        )
    return templates.TemplateResponse(request=request, name="revisions.html", context=context)


@router.get("/revisions/{slug}/compare", response_class=HTMLResponse, name="revision_compare_by_base")
def revision_compare_by_base(
    slug: str,
    request: Request,
    key: str | None = Query(default=None),
    base: int | None = Query(default=None),
    with_: str | None = Query(default=None, alias="with"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    _assert_can_edit_paste(paste, key, current_user)
    if is_paste_expired(paste):
        return _expired_paste_response(request, session, settings, paste, current_user)

    revisions = _load_revisions(session, paste.id)
    if not revisions:
        return RedirectResponse(
            url=_changes_url(request, paste, current_user, key),
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if base is not None and base > 0:
        base_revision = _get_revision_or_404(session, paste.id, base)
    else:
        base_revision = revisions[1] if len(revisions) > 1 else revisions[0]
    url = _revision_compare_url(request, paste, base_revision.revision_number, current_user, key)
    if with_ and with_.strip().lower() != "current":
        try:
            with_number = int(with_.strip())
        except ValueError:
            with_number = None
        if with_number is not None and with_number > 0:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}{urlencode({'with': with_number})}"
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/revisions/{slug}/{revision_number}/compare", response_class=HTMLResponse, name="revision_compare")
def revision_compare(
    slug: str,
    revision_number: int,
    request: Request,
    key: str | None = Query(default=None),
    with_: str | None = Query(default=None, alias="with"),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    _assert_can_edit_paste(paste, key, current_user)
    if is_paste_expired(paste):
        return _expired_paste_response(request, session, settings, paste, current_user)

    revision = _get_revision_or_404(session, paste.id, revision_number)
    revisions = _load_revisions(session, paste.id)
    target_revision = _resolve_with_revision(session, paste, revisions, with_)
    current_language = _resolve_language(request, current_user)

    context = _revision_page_base_context(
        request,
        settings,
        paste,
        revisions,
        current_user,
        key,
        current_language,
        title=f"{translate(current_language, 'revisions.compare_title')} {paste.slug} v{revision.revision_number}",
    )
    context.update(
        _revision_workbench_context(
            request,
            session,
            paste,
            revisions,
            base_revision=revision,
            target_revision=target_revision,
            current_user=current_user,
            key=key,
            language=current_language,
        )
    )
    return templates.TemplateResponse(request=request, name="revision_compare.html", context=context)


@router.get("/revisions/{slug}/{revision_number}", response_class=HTMLResponse, name="revision_view")
def revision_view(
    slug: str,
    revision_number: int,
    request: Request,
    key: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    _assert_can_edit_paste(paste, key, current_user)
    if is_paste_expired(paste):
        return _expired_paste_response(request, session, settings, paste, current_user)

    revision = _get_revision_or_404(session, paste.id, revision_number)
    current_language = _resolve_language(request, current_user)
    pygments_theme = _resolve_pygments_theme(current_user)
    revision_view_data = _build_content_view(
        revision.content,
        revision.syntax,
        revision.view_mode,
        pygments_theme,
        language=current_language,
    )
    rendered_markdown = revision_view_data["rendered_markdown"]
    if rendered_markdown:
        rendered_markdown = apply_task_lists(
            apply_wiki_links(rendered_markdown, session, current_user, key, language=current_language),
            False,
        )

    return templates.TemplateResponse(
        request=request,
        name="revision_view.html",
        context=_base_context(
            request,
            settings,
            title=f"{paste.slug} v{revision.revision_number}",
            current_user=current_user,
            paste=paste,
            revision=revision,
            tags=paste_tags(paste),
            compare_url=_revision_compare_url(request, paste, revision.revision_number, current_user, key),
            rendered_markdown=rendered_markdown,
            lines=revision_view_data["lines"],
            resolved_view_syntax=revision_view_data["resolved_view_syntax"],
            line_count=revision_view_data["line_count"],
            content_length=revision_view_data["content_length"],
            view_mode_label=revision_view_data["view_mode_label"],
            display_syntax=revision_view_data["display_syntax"],
            pygments_css=pygments_theme_css(pygments_theme) if not rendered_markdown else "",
            current_view_url=_paste_view_url(request, paste, current_user, key),
            current_edit_url=_edit_url(request, paste, current_user, key),
            revisions_url=_changes_url(request, paste, current_user, key),
            revision_editor_label=_profile_user_label(revision.editor, current_language),
            revision_event_label=_revision_event_label(revision.event, current_language),
            revision_created_display=_revision_timestamp(revision.created_at, current_language),
            visibility_value=paste_visibility(paste),
            visibility_label=translate(
                current_language, f"visibility.{paste_visibility(paste)}_short"
            ),
            **_revision_share_context(
                request,
                settings,
                paste,
                current_user,
                key,
                current_language,
                paste_visibility(paste),
                revision_view_data["display_syntax"],
            ),
        ),
    )

@router.get("/raw/{slug}/pdf")
def export_pdf(
    slug: str,
    request: Request,
    key: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
):
    if not check_rate_limit(f"pdf:{get_client_ip(request)}", limit=10, window=60.0):
        return _render_error_page(
            request,
            settings,
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            title_key="error.rate_limited_title",
            message_key="error.rate_limited_message",
        )
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    now = datetime.now(timezone.utc)
    if is_time_expired(paste, now):
        _cleanup_expired_paste(session, paste, now)
        raise HTTPException(status_code=404, detail="Paste not found or expired")
    access = get_paste_access(paste, current_user, key)
    grant_valid = has_valid_reveal_grant(request, paste, settings, now=now)
    if access.reason == "private" and not grant_valid:
        raise HTTPException(status_code=403, detail="Paste is private")
    if is_view_limited(paste):
        if not grant_valid:
            if access.expired:
                _cleanup_expired_paste(session, paste, now)
                raise HTTPException(status_code=404, detail="Paste not found or expired")
            raise HTTPException(status_code=403, detail="Open the material first to export it")
    else:
        if access.expired:
            _cleanup_expired_paste(session, paste, now)
            raise HTTPException(status_code=404, detail="Paste not found or expired")
        if not access.can_read:
            raise HTTPException(status_code=403, detail="Paste is private")
    try:
        from fpdf.errors import FPDFException
    except ImportError:
        raise HTTPException(status_code=501, detail="PDF export not available") from None
    try:
        pdf_bytes = _build_paste_pdf(paste)
    except ImportError:
        raise HTTPException(status_code=501, detail="PDF export not available") from None
    except FPDFException as exc:
        raise HTTPException(status_code=422, detail="PDF export could not render this content") from exc
    filename = f"{paste.slug}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Robots-Tag": "noindex, nofollow",
        },
    )

@router.post("/toggle/{slug}")
def toggle_task(
    slug: str,
    request: Request,
    task_index: int = Form(...),
    key: str = Form(default=""),
    csrf_token: str = Form(default=""),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
):
    assert_csrf(request, csrf_token)
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    toggle_key = key or None

    if is_paste_expired(paste):
        _cleanup_expired_paste(session, paste)
        raise HTTPException(status_code=404, detail="Paste not found")
    access = get_paste_access(paste, current_user, toggle_key)
    if not access.can_read or not can_edit_paste(paste, current_user, toggle_key):
        raise HTTPException(status_code=403, detail="Not allowed to edit this paste")
    if paste.is_encrypted or paste.view_mode != "markdown":
        raise HTTPException(status_code=400, detail="This paste has no task list")

    paste_id = paste.id
    editor_id = current_user.id if current_user else None
    toggled_result: bool | None = None
    for attempt in range(WRITE_RETRY_ATTEMPTS):
        current_paste = session.scalar(
            select(Paste).where(Paste.id == paste_id).with_for_update()
        )
        if current_paste is None:
            raise HTTPException(status_code=404, detail="Paste not found")
        editor = session.get(User, editor_id) if editor_id else None
        if is_paste_expired(current_paste):
            _cleanup_expired_paste(session, current_paste)
            raise HTTPException(status_code=404, detail="Paste not found")
        access = get_paste_access(current_paste, editor, toggle_key)
        if not access.can_read or not can_edit_paste(current_paste, editor, toggle_key):
            raise HTTPException(status_code=403, detail="Not allowed to edit this paste")
        if current_paste.is_encrypted or current_paste.view_mode != "markdown":
            raise HTTPException(status_code=400, detail="This paste has no task list")
        result = toggle_task_item(current_paste.content, task_index)
        if result is None:
            raise HTTPException(status_code=400, detail="Invalid task index")
        updated_content, checked = result
        try:
            current_paste.content = updated_content
            current_paste.last_editor_id = editor_id
            current_paste.updated_at = datetime.now(timezone.utc)
            session.add(current_paste)
            session.flush()
            record_revision(session, current_paste, editor, event="toggled")
            session.commit()
            toggled_result = checked
            break
        except (IntegrityError, OperationalError) as exc:
            session.rollback()
            if not _is_retryable_write_conflict(exc) or attempt == WRITE_RETRY_ATTEMPTS - 1:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Paste changed at the same time; please retry",
                ) from exc
            time.sleep(WRITE_RETRY_BASE_DELAY * (attempt + 1))

    if toggled_result is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Paste changed at the same time; please retry",
        )
    return {"checked": toggled_result}

@router.post("/open/{slug}", name="open_paste")
def open_paste(
    slug: str,
    request: Request,
    key: str = Form(default=""),
    csrf_token: str = Form(default=""),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
):
    assert_csrf(request, csrf_token)
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    now = datetime.now(timezone.utc)
    if is_time_expired(paste, now):
        return _expired_paste_response(request, session, settings, paste, current_user)
    key_value = key or None
    grant_valid = has_valid_reveal_grant(request, paste, settings, now=now)
    access = get_paste_access(paste, current_user, key_value)
    if access.reason == "private" and not grant_valid:
        return _no_access_response(request, settings, current_user)
    if not is_view_limited(paste):
        if access.expired:
            return _expired_paste_response(request, session, settings, paste, current_user)
        if not access.can_read and not grant_valid:
            return _no_access_response(request, settings, current_user)
        return RedirectResponse(
            url=_view_redirect_url(request, paste, key_value),
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if grant_valid:
        return RedirectResponse(
            url=_view_redirect_url(request, paste, key_value),
            status_code=status.HTTP_303_SEE_OTHER,
        )
    if access.expired:
        return _expired_paste_response(request, session, settings, paste, current_user)
    if not access.can_read:
        return _no_access_response(request, settings, current_user)
    if not _consume_paste_view(session, paste, now=now):
        return _expired_paste_response(request, session, settings, paste, current_user)
    response = RedirectResponse(
        url=_view_redirect_url(request, paste, key_value),
        status_code=status.HTTP_303_SEE_OTHER,
    )
    set_reveal_cookie(response, request, paste, settings, now=now)
    return response

@router.get("/{slug}", response_class=HTMLResponse, name="view_paste")
def view_paste(
    slug: str,
    request: Request,
    key: str | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
):
    paste = _get_paste_or_404(session, slug)
    current_user = get_current_user(request, session, settings)
    current_language = _resolve_language(request, current_user)
    now = datetime.now(timezone.utc)
    if is_time_expired(paste, now):
        return _expired_paste_response(request, session, settings, paste, current_user)
    grant_valid = has_valid_reveal_grant(request, paste, settings, now=now)
    access = get_paste_access(paste, current_user, key)
    if access.reason == "private" and not grant_valid:
        return _no_access_response(request, settings, current_user)
    limited = is_view_limited(paste)
    if limited:
        if grant_valid:
            pass
        elif access.expired:
            return _expired_paste_response(request, session, settings, paste, current_user)
        else:
            return _confirm_open_response(request, settings, paste, current_user, key)
    else:
        if access.expired:
            return _expired_paste_response(request, session, settings, paste, current_user)
        if not access.can_read:
            return _no_access_response(request, settings, current_user)
        if not _consume_paste_view(session, paste, now=now):
            return _expired_paste_response(request, session, settings, paste, current_user)

    sensitive_view = (
        limited
        or paste_visibility(paste) == VISIBILITY_PRIVATE
        or paste.is_encrypted
        or bool(key)
    )
    link_paste = (paste.is_url or paste.view_mode == "link") and not paste.is_encrypted
    safe_link_target = normalize_external_url(paste.content) if link_paste else None
    if link_paste and safe_link_target:
        response = RedirectResponse(
            url=safe_link_target,
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
        )
        if sensitive_view:
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response
    unsafe_link = link_paste and safe_link_target is None

    visibility_value = paste_visibility(paste)
    link_key = _private_link_key(paste, current_user, key)
    raw_url = _append_key(request.url_for("raw_paste", slug=paste.slug).path, link_key)
    pdf_url = _append_key(request.url_for("export_pdf", slug=paste.slug).path, link_key)
    can_edit = can_edit_paste(paste, current_user, key)
    edit_url = _edit_url(request, paste, current_user, key)
    changes_url = _changes_url(request, paste, current_user, key)
    toggle_key = (
        key
        if key and has_valid_edit_key(paste, key) and not _can_user_edit_paste(paste, current_user)
        else None
    )
    public_url = _append_key(
        build_public_url(request, settings, request.url_for("view_paste", slug=paste.slug).path),
        link_key,
    )
    share_raw_url = build_public_url(request, settings, raw_url)
    share_pdf_url = build_public_url(request, settings, pdf_url)
    share_edit_url = build_public_url(
        request, settings, request.url_for("edit_paste_form", slug=paste.slug).path
    )
    if can_edit:
        share_edit_url = f"{share_edit_url}?{urlencode({'key': paste.edit_key})}"
    revision_count, _latest_revision = _paste_revision_stats(session, paste.id)

    if paste.is_encrypted:
        response = templates.TemplateResponse(
            request=request,
            name="view.html",
            context=_base_context(
                request,
                settings,
                title=paste.title or paste.slug,
                current_user=current_user,
                paste=paste,
                tags=paste_tags(paste),
                rendered_markdown=None,
                lines=None,
                resolved_view_syntax="text",
                line_count=1,
                content_length=len(paste.content),
                view_mode_label=_viewer_mode_label(paste.view_mode, current_language),
                can_edit=can_edit,
                changes_url=changes_url,
                edit_url=edit_url,
                raw_url=raw_url,
                pdf_url=pdf_url,
                edit_key=toggle_key,
                visibility_value=visibility_value,
                expiry_text=_expiry_status_text(paste, current_language),
                backlinks=[],
                pygments_css="",
                public_url=public_url,
                share_raw_url=share_raw_url,
                share_pdf_url=share_pdf_url,
                share_edit_url=share_edit_url,
                revision_count=revision_count,
                copy_payload_b64=base64.b64encode(paste.content.encode("utf-8")).decode("ascii"),
            ),
        )
        if sensitive_view:
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        return response

    pygments_theme = _resolve_pygments_theme(current_user)
    if unsafe_link:
        view_data = _build_content_view(paste.content, "text", "code", language=current_language)
        rendered_markdown = None
    else:
        view_data = _build_content_view(paste.content, paste.syntax, paste.view_mode, pygments_theme, language=current_language)
        rendered_markdown = view_data["rendered_markdown"]
        if rendered_markdown:
            rendered_markdown = apply_wiki_links(rendered_markdown, session, current_user, key, language=current_language)
            rendered_markdown = apply_task_lists(rendered_markdown, can_edit)

    response = templates.TemplateResponse(
        request=request,
        name="view.html",
        context=_base_context(
            request,
            settings,
            title=paste.title or paste.slug,
            current_user=current_user,
            paste=paste,
            tags=paste_tags(paste),
            rendered_markdown=rendered_markdown,
            lines=view_data["lines"],
            resolved_view_syntax=view_data["resolved_view_syntax"],
            line_count=view_data["line_count"],
            content_length=view_data["content_length"],
            view_mode_label=view_data["view_mode_label"],
            can_edit=can_edit,
            changes_url=changes_url,
            edit_url=edit_url,
            raw_url=raw_url,
            pdf_url=pdf_url,
            edit_key=toggle_key,
            visibility_value=visibility_value,
            expiry_text=_expiry_status_text(paste, current_language),
            backlinks=paste_backlinks(session, paste, current_user, key),
            pygments_css=pygments_theme_css(pygments_theme),
            unsafe_link=unsafe_link,
            public_url=public_url,
            share_raw_url=share_raw_url,
            share_pdf_url=share_pdf_url,
            share_edit_url=share_edit_url,
            revision_count=revision_count,
            copy_payload_b64=base64.b64encode(paste.content.encode("utf-8")).decode("ascii"),
        ),
    )
    if sensitive_view:
        response.headers["X-Robots-Tag"] = "noindex, nofollow"
    return response
