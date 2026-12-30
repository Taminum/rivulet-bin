from __future__ import annotations

import html as html_module
import json
import re

from markupsafe import Markup, escape
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.access import active_paste_conditions, can_read_paste
from app.i18n import translate
from app.models import Paste, PasteLink, Sticker, User
from app.rendering import extract_wiki_links
from app.task_lists import apply_task_editability

MAX_STICKER_LENGTH = 280
MAX_STICKERS_PER_PASTE = 20

_HTML_TOKEN_RE = re.compile(r"(<[^>]*>|[^<]+)")
_HTML_TAG_NAME_RE = re.compile(r"<\s*(/?)\s*([a-zA-Z0-9]+)")
_WIKI_CODE_TAGS = {"code", "pre"}
_WIKI_BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "br",
    "dd",
    "div",
    "dl",
    "dt",
    "figcaption",
    "figure",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "tr",
    "ul",
}
_WIKI_LINK_HTML_RE = re.compile(r"^\[\[([a-zA-Z0-9_-]{3,64})(?:\|([^\]\n]+))?\]\]$")
_WIKI_LOOKUP_BATCH_SIZE = 400


def sync_wiki_links(session: Session, paste: Paste, content: str) -> None:
    session.query(PasteLink).filter(PasteLink.source_paste_id == paste.id).delete()
    for slug in extract_wiki_links(content):
        if slug != paste.slug:
            session.add(PasteLink(source_paste_id=paste.id, target_slug=slug))


def transform_wiki_links(html: str, resolver) -> str:
    parts: list[str] = []
    pending: str | None = None
    code_depth = 0

    def flush_pending() -> None:
        nonlocal pending
        if pending is not None:
            parts.append(pending)
            pending = None

    def append_text(text: str) -> None:
        nonlocal pending
        index = 0
        while index < len(text):
            if pending is None:
                start = text.find("[[", index)
                if start == -1:
                    parts.append(text[index:])
                    return
                if start > index:
                    parts.append(text[index:start])
                pending = "[["
                index = start + 2
                continue
            close = text.find("]]", index)
            newline = text.find("\n", index)
            if newline != -1 and (close == -1 or newline < close):
                pending += text[index:newline]
                flush_pending()
                index = newline
                continue
            if close == -1:
                pending += text[index:]
                if len(pending) > 1024:
                    flush_pending()
                return
            pending += text[index : close + 2]
            rendered = resolver(pending)
            parts.append(rendered if rendered is not None else pending)
            pending = None
            index = close + 2

    for token in _HTML_TOKEN_RE.findall(html):
        if token.startswith("<") and token.endswith(">"):
            tag_match = _HTML_TAG_NAME_RE.match(token)
            if tag_match:
                closing, tag_name = tag_match.group(1), tag_match.group(2).lower()
                if tag_name in _WIKI_CODE_TAGS:
                    if pending is not None:
                        flush_pending()
                    code_depth = max(0, code_depth + (-1 if closing else 1))
                elif pending is not None and tag_name in _WIKI_BLOCK_TAGS:
                    flush_pending()
            if pending is not None:
                pending += token
            else:
                parts.append(token)
        elif code_depth > 0:
            parts.append(token)
        else:
            append_text(token)

    flush_pending()
    return "".join(parts)


def apply_wiki_links(
    html: str,
    session: Session,
    current_user: User | None = None,
    key: str | None = None,
    *,
    language: str = "en",
) -> Markup:
    if "[[" not in html:
        return Markup(html)

    slugs: set[str] = set()

    def _collect_slugs(raw: str) -> None:
        match = _WIKI_LINK_HTML_RE.match(raw)
        if match:
            slugs.add(match.group(1))
        return None

    transform_wiki_links(html, _collect_slugs)

    existing: set[str] = set()
    slug_list = sorted(slugs)
    for start in range(0, len(slug_list), _WIKI_LOOKUP_BATCH_SIZE):
        batch = slug_list[start : start + _WIKI_LOOKUP_BATCH_SIZE]
        candidates = session.scalars(
            select(Paste).where(Paste.slug.in_(batch), *active_paste_conditions())
        ).all()
        existing.update(
            paste.slug for paste in candidates if can_read_paste(paste, current_user, key)
        )

    missing_title = str(escape(translate(language, "wiki.not_found")))

    def _resolve(raw: str) -> str | None:
        match = _WIKI_LINK_HTML_RE.match(raw)
        if not match:
            return None
        slug = match.group(1)
        raw_label = match.group(2)
        label_source = html_module.unescape(raw_label) if raw_label is not None else slug
        label = html_module.escape(label_source, quote=False)
        if slug in existing:
            return f'<a class="wiki-link" href="/{slug}">{label}</a>'
        return f'<span class="wiki-link-broken" title="{missing_title}">{label}</span>'

    return Markup(transform_wiki_links(html, _resolve))


def apply_task_lists(html: str, editable: bool) -> Markup:
    return Markup(apply_task_editability(html, editable))


def paste_backlinks(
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


def parse_sticker_texts(raw: str) -> list[str]:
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


def sync_stickers(session: Session, paste: Paste, raw_stickers: str) -> None:
    session.query(Sticker).filter(Sticker.paste_id == paste.id).delete()
    for text in parse_sticker_texts(raw_stickers):
        session.add(Sticker(paste_id=paste.id, text=text))


__all__ = [
    "MAX_STICKERS_PER_PASTE",
    "MAX_STICKER_LENGTH",
    "apply_task_lists",
    "apply_wiki_links",
    "parse_sticker_texts",
    "paste_backlinks",
    "sync_stickers",
    "sync_wiki_links",
    "transform_wiki_links",
]
