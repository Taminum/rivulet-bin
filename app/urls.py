from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlparse

from app.config import HOST_HEADER_RE

MAX_EXTERNAL_URL_LENGTH = 2048
BOOKMARK_URL_LIMIT = 2048

_EXPLICIT_SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*)://")
_SCHEME_LIKE_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*):")
_HOST_PORT_RE = re.compile(r"^[^/:?#\s]+:\d+(?:[/?#]|$)")
_HOST_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_FORBIDDEN_URL_CHARS = frozenset("\\\"<>")


def normalize_external_url(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > MAX_EXTERNAL_URL_LENGTH:
        return None
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in cleaned):
        return None
    if any(ch in _FORBIDDEN_URL_CHARS for ch in cleaned):
        return None
    if cleaned.startswith("//"):
        return None

    explicit_scheme = _EXPLICIT_SCHEME_RE.match(cleaned)
    if explicit_scheme:
        if explicit_scheme.group(1).lower() not in {"http", "https"}:
            return None
    else:
        scheme_like = _SCHEME_LIKE_RE.match(cleaned)
        if scheme_like:
            scheme = scheme_like.group(1).lower()
            if scheme in {"http", "https"}:
                return None
            if not _HOST_PORT_RE.match(cleaned):
                return None
        cleaned = f"https://{cleaned}"

    try:
        parsed = urlparse(cleaned)
    except ValueError:
        return None
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        return None
    if parsed.netloc.endswith(":"):
        return None
    if "@" in parsed.netloc or parsed.username is not None or parsed.password is not None:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is not None and not 1 <= port <= 65535:
        return None

    hostname = parsed.hostname
    if not hostname:
        return None

    ascii_hostname = _normalize_hostname(hostname)
    if ascii_hostname is None:
        return None
    netloc = f"[{ascii_hostname}]" if ":" in ascii_hostname else ascii_hostname
    if port is not None:
        netloc = f"{netloc}:{port}"
    if not HOST_HEADER_RE.fullmatch(netloc):
        return None

    return parsed._replace(netloc=netloc).geturl()


def _normalize_hostname(hostname: str) -> str | None:
    if ":" in hostname:
        try:
            return str(ipaddress.IPv6Address(hostname))
        except ValueError:
            return None

    candidate = hostname
    if not candidate.isascii():
        try:
            candidate = candidate.encode("idna").decode("ascii")
        except UnicodeError:
            return None
    candidate = candidate.rstrip(".")
    if not candidate or len(candidate) > 253:
        return None

    labels = candidate.split(".")
    if any(not _HOST_LABEL_RE.fullmatch(label) for label in labels):
        return None
    if all(label.isdigit() for label in labels):
        try:
            return str(ipaddress.IPv4Address(candidate))
        except ValueError:
            return None
    return candidate
