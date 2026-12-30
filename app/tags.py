from __future__ import annotations

import json
import re

from app.models import Bookmark, Note, Paste

TAG_SPLIT_RE = re.compile(r"[\s,]+")
TAG_SANITIZE_RE = re.compile(r"[^\w-]+", re.UNICODE)
MAX_TAGS = 8
MAX_TAG_LENGTH = 32


def normalize_tag(value: str) -> str | None:
    cleaned = TAG_SANITIZE_RE.sub("", value.strip().lstrip("#")).strip("-_").lower()
    if not cleaned:
        return None
    return cleaned[:MAX_TAG_LENGTH]


def normalize_tags(value: str) -> list[str]:
    if not value.strip():
        return []

    tags: list[str] = []
    seen: set[str] = set()
    for token in TAG_SPLIT_RE.split(value):
        normalized = normalize_tag(token)
        if normalized is None or normalized in seen:
            continue
        seen.add(normalized)
        tags.append(normalized)
        if len(tags) >= MAX_TAGS:
            break
    return tags


def serialize_tags(tags: list[str]) -> str:
    return json.dumps(tags[:MAX_TAGS], ensure_ascii=False, separators=(",", ":"))


def deserialize_tags(raw_value: str | None) -> list[str]:
    if not raw_value:
        return []

    try:
        parsed = json.loads(raw_value)
    except (TypeError, ValueError):
        return normalize_tags(str(raw_value))

    if not isinstance(parsed, list):
        return normalize_tags(str(raw_value))

    tags: list[str] = []
    seen: set[str] = set()
    for item in parsed:
        normalized = normalize_tag(str(item))
        if normalized is None or normalized in seen:
            continue
        seen.add(normalized)
        tags.append(normalized)
        if len(tags) >= MAX_TAGS:
            break
    return tags


def paste_tags(paste: Paste) -> list[str]:
    return deserialize_tags(getattr(paste, "tags_json", "[]"))


def bookmark_tags(bookmark: Bookmark) -> list[str]:
    return deserialize_tags(getattr(bookmark, "tags_json", "[]"))


def note_tags(note: Note) -> list[str]:
    return deserialize_tags(getattr(note, "tags_json", "[]"))


def format_tags_input(tags: list[str]) -> str:
    return " ".join(f"#{tag}" for tag in tags)


__all__ = [
    "MAX_TAGS",
    "MAX_TAG_LENGTH",
    "TAG_SANITIZE_RE",
    "TAG_SPLIT_RE",
    "bookmark_tags",
    "deserialize_tags",
    "format_tags_input",
    "normalize_tag",
    "normalize_tags",
    "note_tags",
    "paste_tags",
    "serialize_tags",
]
