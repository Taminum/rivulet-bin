from __future__ import annotations

import html as html_module
import re
import secrets
from dataclasses import dataclass

LIST_MARKER_RE = re.compile(r"^(?P<marker>[-*+]|\d{1,9}\.)(?P<space>[ \t]+|$)")
TASK_MARKER_RE = re.compile(r"^\[([ xX])\](?=\s|$)")
BLOCKQUOTE_PREFIX_RE = re.compile(r"^ {0,3}> ?")
FENCE_OPEN_RE = re.compile(r"^(?P<fence>`{3,}|~{3,})")
HTML_CODE_OPEN_RE = {
    "pre": re.compile(r"<pre\b", re.IGNORECASE),
    "code": re.compile(r"<code\b", re.IGNORECASE),
}
HTML_CODE_CLOSE_RE = {
    "pre": re.compile(r"</pre\s*>", re.IGNORECASE),
    "code": re.compile(r"</code\s*>", re.IGNORECASE),
}
TASK_TOKEN_RE_TEMPLATE = r"RIVTASKT{nonce}I(\d+)C([01])E"
TASK_CHECKBOX_INPUT_RE = re.compile(
    r'(<input type="checkbox" class="task-checkbox" data-task-index="\d+"(?: checked)?)( disabled)?>'
)
LI_WITH_TASK_INPUT_RE = re.compile(
    r'(<li(?:\s[^>]*)?>)(\s*(?:<p(?:\s[^>]*)?>)?\s*)(<input type="checkbox" class="task-checkbox")'
)


@dataclass(frozen=True)
class TaskItem:
    index: int
    line_index: int
    marker_char_index: int
    checked: bool


def _indent_width(value: str) -> int:
    width = 0
    for char in value:
        if char == "\t":
            width += 4 - (width % 4)
        else:
            width += 1
    return width


def _leading_whitespace_length(line: str) -> int:
    length = 0
    while length < len(line) and line[length] in {" ", "\t"}:
        length += 1
    return length


LINE_SPLIT_RE = re.compile(r"(\r\n|\r|\n)")


def _split_content_lines(content: str) -> tuple[list[str], list[str]]:
    parts = LINE_SPLIT_RE.split(content or "")
    lines = parts[0::2]
    endings = parts[1::2] + [""]
    return lines, endings


def _strip_inline_code(line: str) -> str:
    parts: list[str] = []
    index = 0
    length = len(line)
    while index < length:
        if line[index] == "`":
            end = index
            while end < length and line[end] == "`":
                end += 1
            ticks = line[index:end]
            close = line.find(ticks, end)
            if close == -1:
                parts.append(line[index:])
                break
            parts.append(" ")
            index = close + len(ticks)
            continue
        parts.append(line[index])
        index += 1
    return "".join(parts)


def _strip_blockquote_prefixes(line: str) -> tuple[str, int]:
    offset = 0
    while True:
        match = BLOCKQUOTE_PREFIX_RE.match(line[offset:])
        if not match:
            return line[offset:], offset
        offset += match.end()


def parse_task_items(content: str) -> list[TaskItem]:
    """Parse markdown checklist items with the same order as the renderer.

    Supports nested lists, ordered lists, loose list paragraphs and blockquotes.
    Code fences and indented code blocks are ignored.
    """
    lines, _ = _split_content_lines(content)
    last_html_close = {
        tag: max(
            (index for index, raw_line in enumerate(lines) if HTML_CODE_CLOSE_RE[tag].search(raw_line)),
            default=-1,
        )
        for tag in HTML_CODE_CLOSE_RE
    }
    items: list[TaskItem] = []
    list_stack: list[int] = []
    in_fence = False
    fence_char = ""
    fence_length = 0
    html_code_tag: str | None = None

    for line_index, raw_line in enumerate(lines):
        line = raw_line
        rest, quote_offset = _strip_blockquote_prefixes(line)
        stripped = rest.lstrip(" \t")
        leading_chars = len(rest) - len(stripped)
        indent_width = _indent_width(rest[:leading_chars])

        fence_match = FENCE_OPEN_RE.match(stripped)
        if in_fence:
            if fence_match and fence_match.group("fence")[0] == fence_char and len(fence_match.group("fence")) >= fence_length:
                tail = stripped[len(fence_match.group("fence")) :].strip()
                if not tail:
                    in_fence = False
            continue
        if html_code_tag:
            if HTML_CODE_CLOSE_RE[html_code_tag].search(line):
                html_code_tag = None
            continue
        if fence_match and (indent_width <= 3 or list_stack):
            fence = fence_match.group("fence")
            in_fence = True
            fence_char = fence[0]
            fence_length = len(fence)
            continue

        html_scan_line = _strip_inline_code(line)
        opened_html_code = None
        for tag_name in ("pre", "code"):
            open_match = HTML_CODE_OPEN_RE[tag_name].search(html_scan_line)
            if (
                open_match
                and not HTML_CODE_CLOSE_RE[tag_name].search(html_scan_line, open_match.end())
                and last_html_close[tag_name] > line_index
            ):
                opened_html_code = tag_name
                break
        if opened_html_code:
            html_code_tag = opened_html_code
            continue

        if not stripped:
            continue

        if indent_width >= 4 and not list_stack:
            continue

        list_match = LIST_MARKER_RE.match(stripped)
        if list_match:
            marker = list_match.group("marker")
            space = list_match.group("space")
            marker_len = len(marker)
            space_len = len(space)
            content_char_index = quote_offset + leading_chars + marker_len + space_len
            content_indent = indent_width + marker_len + _indent_width(space or " ")
            while list_stack and list_stack[-1] >= content_indent:
                list_stack.pop()
            if not list_stack and indent_width >= 4:
                continue
            list_stack.append(content_indent)

            remainder = line[content_char_index:]
            task_match = TASK_MARKER_RE.match(remainder)
            if task_match:
                items.append(
                    TaskItem(
                        index=len(items),
                        line_index=line_index,
                        marker_char_index=content_char_index + 1,
                        checked=task_match.group(1).lower() == "x",
                    )
                )
            continue

        while list_stack and indent_width < list_stack[-1]:
            list_stack.pop()

    return items


def toggle_task_item(content: str, index: int) -> tuple[str, bool] | None:
    items = parse_task_items(content)
    if index < 0 or index >= len(items):
        return None
    item = items[index]
    lines, endings = _split_content_lines(content)
    line = lines[item.line_index]
    new_checked = not item.checked
    new_char = "x" if new_checked else " "
    lines[item.line_index] = (
        line[: item.marker_char_index] + new_char + line[item.marker_char_index + 1 :]
    )
    return "".join(line + ending for line, ending in zip(lines, endings, strict=True)), new_checked


def inject_task_tokens(content: str) -> tuple[str, str | None]:
    items = parse_task_items(content)
    if not items:
        return content, None
    nonce = secrets.token_hex(4)
    while f"RIVTASKT{nonce}" in (content or ""):
        nonce = secrets.token_hex(4)
    lines, endings = _split_content_lines(content)
    for item in items:
        line = lines[item.line_index]
        token = f"RIVTASKT{nonce}I{item.index}C{1 if item.checked else 0}E"
        start = item.marker_char_index - 1
        end = item.marker_char_index + 2
        lines[item.line_index] = line[:start] + token + line[end:]
    return "".join(line + ending for line, ending in zip(lines, endings, strict=True)), nonce


def _add_task_list_class(li_open: str) -> str:
    if "task-list-item" in li_open:
        return li_open
    double_match = re.search(r'class="([^"]*)"', li_open)
    if double_match:
        return li_open.replace(double_match.group(0), f'class="task-list-item {double_match.group(1)}"', 1)
    single_match = re.search(r"class='([^']*)'", li_open)
    if single_match:
        return li_open.replace(single_match.group(0), f"class='task-list-item {single_match.group(1)}'", 1)
    return li_open[:-1] + ' class="task-list-item">'


def render_task_tokens(html: str, nonce: str | None) -> str:
    if not nonce:
        return html
    pattern = re.compile(TASK_TOKEN_RE_TEMPLATE.format(nonce=re.escape(nonce)))

    def _replace(match: re.Match) -> str:
        index = int(match.group(1))
        checked = match.group(2) == "1"
        checked_attr = " checked" if checked else ""
        return (
            f'<input type="checkbox" class="task-checkbox" data-task-index="{index}"'
            f'{checked_attr} disabled>'
        )

    rendered = pattern.sub(_replace, html)

    def _mark_li(match: re.Match) -> str:
        return _add_task_list_class(match.group(1)) + match.group(2) + match.group(3)

    return LI_WITH_TASK_INPUT_RE.sub(_mark_li, rendered)


_TASK_CHECKBOX_TAG_RE = re.compile(
    r'<input type="checkbox" class="task-checkbox"[^>]*>', re.IGNORECASE
)


def _add_task_checkbox_labels(html: str) -> str:
    if 'class="task-checkbox"' not in html:
        return html
    pieces: list[str] = []
    position = 0
    for match in _TASK_CHECKBOX_TAG_RE.finditer(html):
        tag = match.group(0)
        if "aria-label=" in tag:
            continue
        tail = html[match.end():]
        stop = len(tail)
        for stopper in ("</li>", "<ul", "<ol"):
            index = tail.find(stopper)
            if index != -1 and index < stop:
                stop = index
        text = html_module.unescape(re.sub(r"<[^>]+>", " ", tail[:stop]))
        text = " ".join(text.split()) or "Task"
        if len(text) > 100:
            text = text[:99].rstrip() + "…"
        label = html_module.escape(text, quote=True)
        pieces.append(html[position:match.start()])
        pieces.append(tag[:-1] + f' aria-label="{label}">')
        position = match.end()
    if not pieces:
        return html
    pieces.append(html[position:])
    return "".join(pieces)


def apply_task_editability(html: str, editable: bool) -> str:
    if editable:
        result = TASK_CHECKBOX_INPUT_RE.sub(lambda match: match.group(1) + ">", html)
    else:
        def _ensure_disabled(match: re.Match) -> str:
            return match.group(1) + (match.group(2) or " disabled") + ">"

        result = TASK_CHECKBOX_INPUT_RE.sub(_ensure_disabled, html)
    return _add_task_checkbox_labels(result)
