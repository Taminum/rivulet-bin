from __future__ import annotations

import base64
import json

from app.revision_diff import build_revision_diff, encode_revision_diff


def test_identical_versions_have_no_changes() -> None:
    diff = build_revision_diff("alpha\nbeta\n", "alpha\nbeta\n")
    assert diff["has_changes"] is False
    assert diff["rows"] == []
    assert diff["stats"] == {"added": 0, "removed": 0, "modified": 0}
    assert diff["base_line_count"] == 3
    assert diff["target_line_count"] == 3


def test_replace_counts_modified_and_emits_delete_before_add() -> None:
    diff = build_revision_diff("one\ntwo\nthree", "one\nTWO\nthree")
    assert diff["has_changes"] is True
    assert diff["stats"] == {"added": 1, "removed": 1, "modified": 1}
    kinds = [row["k"] for row in diff["rows"]]
    assert kinds == ["ctx", "del", "add", "ctx"]
    deleted = diff["rows"][1]
    added = diff["rows"][2]
    assert deleted["o"] == 2 and deleted["n"] is None and deleted["t"] == "two"
    assert added["o"] is None and added["n"] == 2 and added["t"] == "TWO"


def test_context_is_collapsed_around_changes() -> None:
    base_lines = [f"line-{index}" for index in range(1, 21)]
    target_lines = list(base_lines)
    target_lines[9] = "line-10 changed"
    diff = build_revision_diff("\n".join(base_lines), "\n".join(target_lines), context=2)
    rows = diff["rows"]
    kinds = [row["k"] for row in rows]
    assert kinds == ["sep", "ctx", "ctx", "del", "add", "ctx", "ctx", "sep"]
    leading = rows[0]
    assert leading["k"] == "sep"
    assert leading["c"] == 7
    assert leading["from"] == 1 and leading["to"] == 7
    assert [item["o"] for item in leading["h"]] == [1, 2, 3, 4, 5, 6, 7]
    trailing = rows[-1]
    assert trailing["c"] == 8
    assert trailing["from"] == 13 and trailing["to"] == 20
    assert [item["n"] for item in trailing["h"]] == list(range(13, 21))


def test_additions_at_start_and_end_keep_leading_and_trailing_context_visible() -> None:
    diff = build_revision_diff("a\nb\nc\nd", "x\na\nb\nc\nd\ny", context=3)
    rows = diff["rows"]
    assert rows[0] == {"k": "add", "o": None, "n": 1, "t": "x"}
    assert rows[-1] == {"k": "add", "o": None, "n": 6, "t": "y"}
    assert all(row["k"] != "sep" for row in rows)
    assert diff["stats"] == {"added": 2, "removed": 0, "modified": 0}


def test_encoded_payload_round_trips_and_hides_raw_markup() -> None:
    malicious = '<script>alert(1)</script>\n<img src=x onerror=alert(2)>\n[click](javascript:alert(3))'
    diff = build_revision_diff("clean line", malicious)
    encoded = encode_revision_diff(diff)
    assert isinstance(encoded, str)
    assert "<script" not in encoded
    assert "onerror" not in encoded
    assert "javascript:" not in encoded
    decoded = json.loads(base64.b64decode(encoded).decode("utf-8"))
    assert decoded["stats"] == diff["stats"]
    assert decoded["rows"] == diff["rows"]
    assert any("onerror" in row.get("t", "") for row in decoded["rows"] if row["k"] == "add")


def test_identical_large_repetitive_input_skips_matcher(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise AssertionError("SequenceMatcher should not run for identical sources")

    monkeypatch.setattr("app.revision_diff.SequenceMatcher", fail)
    text = "\n".join(["same"] * 20000)
    diff = build_revision_diff(text, text)
    assert diff["has_changes"] is False
    assert diff["rows"] == []
    assert diff["base_line_count"] == 20000


def test_repetitive_source_only_matches_changed_middle(monkeypatch) -> None:
    from difflib import SequenceMatcher

    calls: list[tuple[int, int]] = []

    class GuardedMatcher(SequenceMatcher):
        def __init__(self, isjunk, a, b, autojunk=True):
            calls.append((len(a), len(b)))
            super().__init__(isjunk, a, b, autojunk=autojunk)

    monkeypatch.setattr("app.revision_diff.SequenceMatcher", GuardedMatcher)
    base = ["repeat"] * 10000
    target = list(base)
    target[5000] = "changed"
    diff = build_revision_diff("\n".join(base), "\n".join(target))
    assert calls == [(1, 1)]
    assert diff["has_changes"] is True
    assert diff["stats"] == {"added": 1, "removed": 1, "modified": 1}


def test_large_document_with_two_distant_edits_stays_precise() -> None:
    base_lines = [f"line-{index}" for index in range(5000)]
    target_lines = list(base_lines)
    target_lines[9] = "changed-10"
    target_lines[4989] = "changed-4990"
    diff = build_revision_diff("\n".join(base_lines), "\n".join(target_lines))
    assert diff["has_changes"] is True
    assert diff["stats"] == {"added": 2, "removed": 2, "modified": 2}
    assert sum(1 for row in diff["rows"] if row["k"] == "del") == 2
    assert sum(1 for row in diff["rows"] if row["k"] == "add") == 2
    deleted_lines = [row["o"] for row in diff["rows"] if row["k"] == "del"]
    assert deleted_lines == [10, 4990]


def test_large_repetitive_document_with_distant_edits_uses_bounded_matcher(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise AssertionError("SequenceMatcher should not run for repetitive huge middle")

    monkeypatch.setattr("app.revision_diff.SequenceMatcher", fail)
    base_lines = ["repeat"] * 5000
    target_lines = list(base_lines)
    target_lines[9] = "alpha"
    target_lines[4989] = "omega"
    diff = build_revision_diff("\n".join(base_lines), "\n".join(target_lines))
    assert diff["has_changes"] is True
    assert diff["stats"]["added"] == 2
    assert diff["stats"]["removed"] == 2
    assert sum(1 for row in diff["rows"] if row["k"] == "del") == 2
    assert sum(1 for row in diff["rows"] if row["k"] == "add") == 2


def test_genuine_large_fallback_when_edit_distance_exceeds_cap(monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise AssertionError("SequenceMatcher should not run for high-edit repetitive input")

    monkeypatch.setattr("app.revision_diff.SequenceMatcher", fail)
    base_lines = ["x"] * 5000
    target_lines = list(base_lines)
    for index in range(600):
        target_lines[10 + index * 8] = f"changed-{index}"
    diff = build_revision_diff("\n".join(base_lines), "\n".join(target_lines))
    assert diff["has_changes"] is True
    assert diff["stats"]["added"] == diff["stats"]["removed"]
    assert diff["stats"]["added"] > 1000
    assert sum(1 for row in diff["rows"] if row["k"] == "del") > 1000
    assert sum(1 for row in diff["rows"] if row["k"] == "add") > 1000
