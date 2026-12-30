from __future__ import annotations

import base64
import json
from collections import Counter
from difflib import SequenceMatcher
from typing import Any

DEFAULT_CONTEXT_LINES = 3
EXACT_DIFF_CELLS = 1_000_000
SEQUENCE_MATCHER_PAIR_LIMIT = 500_000
MAX_MYERS_EDITS = 1_000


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


def _myers_edits(
    base_lines: list[str], target_lines: list[str], max_edits: int
) -> list[tuple[str, int | None, int | None]] | None:
    base_count = len(base_lines)
    target_count = len(target_lines)
    max_d = min(max_edits, base_count + target_count)
    offset = max_d + 1
    frontier = [0] * (2 * max_d + 3)
    trace: list[list[int]] = []
    for distance in range(max_d + 1):
        trace.append(frontier.copy())
        for diagonal in range(-distance, distance + 1, 2):
            if diagonal == -distance or (
                diagonal != distance
                and frontier[offset + diagonal - 1] < frontier[offset + diagonal + 1]
            ):
                base_index = frontier[offset + diagonal + 1]
            else:
                base_index = frontier[offset + diagonal - 1] + 1
            target_index = base_index - diagonal
            while (
                base_index < base_count
                and target_index < target_count
                and base_lines[base_index] == target_lines[target_index]
            ):
                base_index += 1
                target_index += 1
            frontier[offset + diagonal] = base_index
            if base_index >= base_count and target_index >= target_count:
                return _myers_backtrack(trace, base_lines, target_lines, distance, offset)
    return None


def _myers_backtrack(
    trace: list[list[int]],
    base_lines: list[str],
    target_lines: list[str],
    distance: int,
    offset: int,
) -> list[tuple[str, int | None, int | None]]:
    edits: list[tuple[str, int | None, int | None]] = []
    base_index = len(base_lines)
    target_index = len(target_lines)
    for step in range(distance, 0, -1):
        frontier = trace[step]
        diagonal = base_index - target_index
        if diagonal == -step or (
            diagonal != step
            and frontier[offset + diagonal - 1] < frontier[offset + diagonal + 1]
        ):
            previous_diagonal = diagonal + 1
        else:
            previous_diagonal = diagonal - 1
        previous_base = frontier[offset + previous_diagonal]
        previous_target = previous_base - previous_diagonal
        while base_index > previous_base and target_index > previous_target:
            edits.append(("equal", base_index - 1, target_index - 1))
            base_index -= 1
            target_index -= 1
        if base_index == previous_base:
            edits.append(("insert", None, target_index - 1))
            target_index -= 1
        else:
            edits.append(("delete", base_index - 1, None))
            base_index -= 1
    while base_index > 0 and target_index > 0:
        edits.append(("equal", base_index - 1, target_index - 1))
        base_index -= 1
        target_index -= 1
    while base_index > 0:
        edits.append(("delete", base_index - 1, None))
        base_index -= 1
    while target_index > 0:
        edits.append(("insert", None, target_index - 1))
        target_index -= 1
    edits.reverse()
    return edits


def _edits_to_opcodes(
    edits: list[tuple[str, int | None, int | None]],
) -> list[tuple[str, int, int, int, int]]:
    opcodes: list[tuple[str, int, int, int, int]] = []
    base_cursor = 0
    target_cursor = 0
    delete_start: int | None = None
    delete_end: int | None = None
    insert_start: int | None = None
    insert_end: int | None = None

    def flush() -> None:
        nonlocal delete_start, delete_end, insert_start, insert_end
        if delete_start is not None and insert_start is not None:
            opcodes.append(("replace", delete_start, delete_end, insert_start, insert_end))
        elif delete_start is not None:
            opcodes.append(("delete", delete_start, delete_end, target_cursor, target_cursor))
        elif insert_start is not None:
            opcodes.append(("insert", base_cursor, base_cursor, insert_start, insert_end))
        delete_start = None
        delete_end = None
        insert_start = None
        insert_end = None

    for tag, base_index, target_index in edits:
        if tag == "equal":
            flush()
            if (
                opcodes
                and opcodes[-1][0] == "equal"
                and opcodes[-1][2] == base_index
                and opcodes[-1][4] == target_index
            ):
                opcodes[-1] = (
                    "equal",
                    opcodes[-1][1],
                    base_index + 1,
                    opcodes[-1][3],
                    target_index + 1,
                )
            else:
                opcodes.append(("equal", base_index, base_index + 1, target_index, target_index + 1))
            base_cursor += 1
            target_cursor += 1
        elif tag == "delete":
            if delete_start is None:
                delete_start = base_index
            delete_end = base_index + 1
            base_cursor += 1
        else:
            if insert_start is None:
                insert_start = target_index
            insert_end = target_index + 1
            target_cursor += 1
    flush()
    return opcodes


def _middle_opcodes(
    base_mid: list[str], target_mid: list[str]
) -> list[tuple[str, int, int, int, int]]:
    if not base_mid:
        return [("insert", 0, 0, 0, len(target_mid))]
    if not target_mid:
        return [("delete", 0, len(base_mid), 0, 0)]
    if len(base_mid) * len(target_mid) <= EXACT_DIFF_CELLS:
        return SequenceMatcher(None, base_mid, target_mid, autojunk=False).get_opcodes()
    base_counts = Counter(base_mid)
    target_counts = Counter(target_mid)
    matching_pairs = sum(
        count * target_counts.get(line, 0) for line, count in base_counts.items()
    )
    if matching_pairs <= SEQUENCE_MATCHER_PAIR_LIMIT:
        return SequenceMatcher(None, base_mid, target_mid, autojunk=False).get_opcodes()
    edits = _myers_edits(base_mid, target_mid, MAX_MYERS_EDITS)
    if edits is not None:
        return _edits_to_opcodes(edits)
    return [("replace", 0, len(base_mid), 0, len(target_mid))]


def _empty_diff(base_lines: list[str], target_lines: list[str]) -> dict[str, Any]:
    return {
        "rows": [],
        "stats": {"added": 0, "removed": 0, "modified": 0},
        "has_changes": False,
        "base_line_count": len(base_lines),
        "target_line_count": len(target_lines),
    }


def build_revision_diff(
    base_text: str,
    target_text: str,
    *,
    context: int = DEFAULT_CONTEXT_LINES,
) -> dict[str, Any]:
    base_lines = _split_source_lines(base_text)
    target_lines = _split_source_lines(target_text)
    if base_lines == target_lines:
        return _empty_diff(base_lines, target_lines)

    limit = min(len(base_lines), len(target_lines))
    prefix = 0
    while prefix < limit and base_lines[prefix] == target_lines[prefix]:
        prefix += 1
    suffix = 0
    max_suffix = limit - prefix
    while (
        suffix < max_suffix
        and base_lines[len(base_lines) - 1 - suffix] == target_lines[len(target_lines) - 1 - suffix]
    ):
        suffix += 1

    base_mid = base_lines[prefix : len(base_lines) - suffix]
    target_mid = target_lines[prefix : len(target_lines) - suffix]
    stats = {"added": 0, "removed": 0, "modified": 0}
    full_rows: list[dict[str, Any]] = []

    for offset in range(prefix):
        full_rows.append(
            {
                "k": "ctx",
                "o": offset + 1,
                "n": offset + 1,
                "t": base_lines[offset],
            }
        )

    for tag, i1, i2, j1, j2 in _middle_opcodes(base_mid, target_mid):
        i1 += prefix
        i2 += prefix
        j1 += prefix
        j2 += prefix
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

    base_suffix_start = len(base_lines) - suffix
    target_suffix_start = len(target_lines) - suffix
    for offset in range(suffix):
        full_rows.append(
            {
                "k": "ctx",
                "o": base_suffix_start + offset + 1,
                "n": target_suffix_start + offset + 1,
                "t": base_lines[base_suffix_start + offset],
            }
        )

    has_changes = any(row["k"] != "ctx" for row in full_rows)
    if not has_changes:
        return _empty_diff(base_lines, target_lines)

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
