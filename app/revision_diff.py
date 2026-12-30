from __future__ import annotations

import base64
import json
from difflib import SequenceMatcher
from typing import Any

DEFAULT_CONTEXT_LINES = 3


def _split_source_lines(text: str) -> list[str]:
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return normalized.split("\n")


def _separator(hidden_rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "k": "sep",
        "c": len(hidden_rows),
        "from": hidden_rows[0]["o"],
        "to": hidden_rows[-1]["o"],
        "h": hidden_rows,
    }


def _collapse_context(full_rows: list[dict[str, Any]], *, context: int) -> list[dict[str, Any]]:
    total = len(full_rows)
    result: list[dict[str, Any]] = []
    index = 0
    while index < total:
        if full_rows[index]["k"] != "ctx":
            result.append(full_rows[index])
            index += 1
            continue
        run_start = index
        while index < total and full_rows[index]["k"] == "ctx":
            index += 1
        run = full_rows[run_start:index]
        length = len(run)
        leading = run_start == 0
        trailing = index == total
        if leading and trailing:
            result.extend(run)
            continue
        if leading:
            keep = min(context, length)
            hidden = run[: length - keep]
            visible = run[length - keep :]
            if hidden:
                result.append(_separator(hidden))
            result.extend(visible)
            continue
        if trailing:
            keep = min(context, length)
            visible = run[:keep]
            hidden = run[keep:]
            result.extend(visible)
            if hidden:
                result.append(_separator(hidden))
            continue
        keep_head = min(context, length)
        keep_tail = min(context, max(0, length - keep_head))
        hidden_count = length - keep_head - keep_tail
        if hidden_count > 0:
            result.extend(run[:keep_head])
            result.append(_separator(run[keep_head : keep_head + hidden_count]))
            result.extend(run[keep_head + hidden_count :])
        else:
            result.extend(run)
    return result


def build_revision_diff(
    base_text: str,
    target_text: str,
    *,
    context: int = DEFAULT_CONTEXT_LINES,
) -> dict[str, Any]:
    base_lines = _split_source_lines(base_text)
    target_lines = _split_source_lines(target_text)
    stats = {"added": 0, "removed": 0, "modified": 0}
    full_rows: list[dict[str, Any]] = []

    matcher = SequenceMatcher(None, base_lines, target_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                full_rows.append(
                    {
                        "k": "ctx",
                        "o": i1 + offset + 1,
                        "n": j1 + offset + 1,
                        "t": base_lines[i1 + offset],
                    }
                )
        elif tag == "delete":
            for index in range(i1, i2):
                full_rows.append({"k": "del", "o": index + 1, "n": None, "t": base_lines[index]})
                stats["removed"] += 1
        elif tag == "insert":
            for index in range(j1, j2):
                full_rows.append({"k": "add", "o": None, "n": index + 1, "t": target_lines[index]})
                stats["added"] += 1
        elif tag == "replace":
            old_count = i2 - i1
            new_count = j2 - j1
            for index in range(i1, i2):
                full_rows.append({"k": "del", "o": index + 1, "n": None, "t": base_lines[index]})
                stats["removed"] += 1
            for index in range(j1, j2):
                full_rows.append({"k": "add", "o": None, "n": index + 1, "t": target_lines[index]})
                stats["added"] += 1
            stats["modified"] += min(old_count, new_count)

    has_changes = any(row["k"] != "ctx" for row in full_rows)
    if not has_changes:
        return {
            "rows": [],
            "stats": stats,
            "has_changes": False,
            "base_line_count": len(base_lines),
            "target_line_count": len(target_lines),
        }

    return {
        "rows": _collapse_context(full_rows, context=context),
        "stats": stats,
        "has_changes": True,
        "base_line_count": len(base_lines),
        "target_line_count": len(target_lines),
    }


def encode_revision_diff(diff: dict[str, Any]) -> str:
    payload = json.dumps(diff, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(payload).decode("ascii")
