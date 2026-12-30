from __future__ import annotations

import re
import secrets
from dataclasses import dataclass
from functools import lru_cache
from html import escape

import markdown
import nh3
from markupsafe import Markup
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import TextLexer, get_lexer_by_name, guess_lexer
from pygments.styles import get_all_styles
from pygments.util import ClassNotFound

from app.task_lists import (
    inject_task_tokens,
    render_task_tokens,
    toggle_task_item as toggle_task_item,
)
from app.urls import normalize_external_url

SLUG_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{3,64}$")
SLUG_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"

WIKI_LINK_RE = re.compile(r"\[\[([a-zA-Z0-9_-]{3,64})(?:\|([^\]\n]+))?\]\]")

# "rivulet" is the hand-tuned palette shipped in styles.css; every other
# entry must exist in the installed Pygments (filtered at import time).
DEFAULT_PYGMENTS_THEME = "rivulet"
_PYGMENTS_THEME_CANDIDATES = (
    "monokai",
    "dracula",
    "nord",
    "github-dark",
    "one-dark",
    "gruvbox-dark",
    "solarized-dark",
    "solarized-light",
    "friendly",
    "vs",
)
_AVAILABLE_STYLES = set(get_all_styles())
PYGMENTS_THEMES = (DEFAULT_PYGMENTS_THEME,) + tuple(
    name for name in _PYGMENTS_THEME_CANDIDATES if name in _AVAILABLE_STYLES
)

MARKDOWN_TAGS = frozenset(
    {
        "a",
        "abbr",
        "acronym",
        "b",
        "blockquote",
        "code",
        "em",
        "i",
        "li",
        "ol",
        "strong",
        "ul",
        "p",
        "pre",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "hr",
        "table",
        "thead",
        "tbody",
        "tr",
        "th",
        "td",
    }
)

MARKDOWN_ATTRIBUTES = {
    "a": {"href", "title", "rel", "target"},
    "abbr": {"title"},
    "acronym": {"title"},
    "th": {"align"},
    "td": {"align"},
}


@dataclass(frozen=True)
class CodeLine:
    number: int
    html: Markup


def normalize_slug(value: str) -> str:
    return value.strip()


def validate_slug(value: str) -> bool:
    return bool(SLUG_PATTERN.fullmatch(value))


def generate_slug(length: int = 7) -> str:
    return "".join(secrets.choice(SLUG_ALPHABET) for _ in range(length))


def generate_edit_key() -> str:
    return secrets.token_urlsafe(24)


def looks_like_url(value: str) -> bool:
    cleaned = value.strip()
    if not cleaned.lower().startswith(("http://", "https://")):
        return False
    return normalize_external_url(cleaned) is not None


def decide_view_mode(content: str, requested_mode: str, syntax: str) -> tuple[bool, str]:
    if requested_mode == "link":
        if looks_like_url(content):
            return True, "link"
        return False, "code"

    if requested_mode == "markdown":
        return False, "markdown"

    if requested_mode == "code":
        return False, "code"

    if looks_like_url(content):
        return True, "link"

    if syntax == "markdown":
        return False, "markdown"

    return False, "code"


def render_markdown(content: str) -> Markup:
    prepared, task_nonce = inject_task_tokens(content)
    rendered = markdown.markdown(
        prepared,
        extensions=[
            "extra",
            "nl2br",
            "sane_lists",
        ],
        output_format="html5",
    )
    cleaned = nh3.clean(
        rendered,
        tags=MARKDOWN_TAGS,
        attributes=MARKDOWN_ATTRIBUTES,
        url_schemes={"http", "https", "mailto"},
        link_rel=None,
    )
    cleaned = render_task_tokens(cleaned, task_nonce)
    return Markup(cleaned)


def render_code_lines(content: str, syntax: str, style: str = DEFAULT_PYGMENTS_THEME) -> list[CodeLine]:
    lexer = _resolve_lexer(content, syntax)
    formatter = _build_formatter(style)
    highlighted = highlight(content or " ", lexer, formatter)
    source_lines = content.split("\n") or [content]
    highlighted_lines = highlighted.split("\n")
    if len(highlighted_lines) < len(source_lines):
        highlighted_lines.extend([""] * (len(source_lines) - len(highlighted_lines)))
    if len(highlighted_lines) > len(source_lines):
        highlighted_lines = highlighted_lines[: len(source_lines)]
    if not highlighted_lines:
        highlighted_lines = [escape(content) or " "]

    return [
        CodeLine(
            number=index,
            html=Markup(
                nh3.clean(line, tags={"span", "code"}, attributes={"span": {"class"}}, link_rel=None) or " "
            ),
        )
        for index, line in enumerate(highlighted_lines, start=1)
    ]


def render_preview_html(content: str, syntax: str) -> Markup:
    lexer = _resolve_lexer(content, syntax)
    formatter = HtmlFormatter(nowrap=True)
    highlighted = highlight(content or " ", lexer, formatter)
    return Markup(
        nh3.clean(highlighted, tags={"span", "code"}, attributes={"span": {"class"}}, link_rel=None) or " "
    )


def normalize_pygments_theme(value: str | None) -> str:
    candidate = (value or "").strip().lower()
    return candidate if candidate in PYGMENTS_THEMES else DEFAULT_PYGMENTS_THEME


@lru_cache(maxsize=64)
def pygments_theme_css(style: str, scope: str = ".code-view") -> str:
    # The default theme's colors live in styles.css; nothing to inject.
    if style not in PYGMENTS_THEMES or style == DEFAULT_PYGMENTS_THEME:
        return ""
    formatter = HtmlFormatter(style=style)
    # get_style_defs also emits unscoped rules (pre, td.linenos, ...) that
    # would leak outside the paste block - keep only the scoped ones.
    scoped_lines = [
        line for line in formatter.get_style_defs(scope).splitlines()
        if line.startswith(f"{scope} ")
    ]
    background = formatter.style.background_color
    if background:
        scoped_lines.insert(0, f"{scope} {{ background: {background}; }}")
    return "\n".join(scoped_lines)


def _build_formatter(style: str) -> HtmlFormatter:
    if style in _AVAILABLE_STYLES:
        return HtmlFormatter(nowrap=True, style=style)
    return HtmlFormatter(nowrap=True)


_WIKI_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")


def _mask_inline_code(line: str) -> str:
    chars = list(line)
    index = 0
    length = len(line)
    while index < length:
        if line[index] != "`":
            index += 1
            continue
        run_end = index
        while run_end < length and line[run_end] == "`":
            run_end += 1
        run = line[index:run_end]
        closing = line.find(run, run_end)
        if closing == -1:
            index = run_end
            continue
        for position in range(index, closing + len(run)):
            chars[position] = " "
        index = closing + len(run)
    return "".join(chars)


def extract_wiki_links(content: str) -> list[str]:
    seen: list[str] = []
    in_fence = False
    fence_char = ""
    fence_length = 0
    visible_lines: list[str] = []
    for raw_line in (content or "").split("\n"):
        line = raw_line[:-1] if raw_line.endswith("\r") else raw_line
        stripped = line.lstrip()
        fence_match = _WIKI_FENCE_RE.match(line)
        if in_fence:
            if fence_match and fence_match.group(1)[0] == fence_char and len(fence_match.group(1)) >= fence_length:
                if not stripped[len(fence_match.group(1)) :].strip():
                    in_fence = False
            visible_lines.append("")
            continue
        if fence_match:
            fence = fence_match.group(1)
            in_fence = True
            fence_char = fence[0]
            fence_length = len(fence)
            visible_lines.append("")
            continue
        visible_lines.append(line)

    visible = "\n".join(visible_lines)
    visible = re.sub(
        r"<pre\b[^>]*>.*?</pre>",
        lambda match: " " * len(match.group(0)),
        visible,
        flags=re.DOTALL | re.IGNORECASE,
    )
    visible = re.sub(
        r"<code\b[^>]*>.*?</code>",
        lambda match: " " * len(match.group(0)),
        visible,
        flags=re.DOTALL | re.IGNORECASE,
    )
    for line in visible.split("\n"):
        masked = _mask_inline_code(line)
        for match in WIKI_LINK_RE.finditer(masked):
            slug = match.group(1)
            if slug not in seen:
                seen.append(slug)
    return seen


def _resolve_lexer(content: str, syntax: str):
    if syntax == "text":
        return TextLexer(stripnl=False)

    if syntax not in {"", "auto"}:
        try:
            return get_lexer_by_name(syntax, stripnl=False)
        except ClassNotFound:
            return TextLexer(stripnl=False)

    try:
        return guess_lexer(content[:10000] or "text")
    except ClassNotFound:
        return TextLexer(stripnl=False)
