from __future__ import annotations

import logging
import os
import re
import secrets
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlparse


logger = logging.getLogger(__name__)

HOST_HEADER_RE = re.compile(
    r"^(?:(?:[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?\.)*"
    r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?\.?|\[[0-9A-Fa-f:.]+\])"
    r"(?::\d{1,5})?$"
)

INSECURE_SECRET_SALTS = frozenset(
    {
        "",
        "change-me",
        "change-me-before-production",
        "change-me-in-production",
        "changeme",
        "password",
        "secret",
    }
)

SECRET_SALT_HELP = 'Generate one with: python -c "import secrets; print(secrets.token_hex(32))"'

# Every top-level route segment the application serves. A custom paste slug
# must never shadow one of these paths, so the set is kept in sync with the
# router table and asserted by tests/test_reserved_slugs.py.
SYSTEM_RESERVED_SLUGS = frozenset(
    {
        "about",
        "account",
        "api",
        "detect-syntax",
        "docs",
        "edit",
        "healthz",
        "login",
        "logout",
        "open",
        "openapi.json",
        "preview",
        "publish",
        "raw",
        "redoc",
        "register",
        "revisions",
        "search",
        "static",
        "success",
        "sw.js",
        "toggle",
    }
)


@dataclass(frozen=True)
class Settings:
    site_name: str
    tagline: str | None
    database_url: str
    secret_salt: str
    max_content_size: int
    reserved_slugs: frozenset[str]
    environment: str = "development"
    enable_api_docs: bool = True
    public_base_url: str | None = None
    enable_title_fetch: bool = True


PUBLIC_BASE_URL_HELP = "Set PUBLIC_BASE_URL to an absolute http(s) URL, e.g. https://rivulet.example.com"


def _normalize_public_base_url(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise RuntimeError(f"PUBLIC_BASE_URL is invalid. {PUBLIC_BASE_URL_HELP}")
    if parsed.username is not None or parsed.password is not None:
        raise RuntimeError(f"PUBLIC_BASE_URL must not contain credentials. {PUBLIC_BASE_URL_HELP}")
    if parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
        raise RuntimeError(f"PUBLIC_BASE_URL must not include a path, query or fragment. {PUBLIC_BASE_URL_HELP}")
    try:
        parsed.netloc.encode("ascii")
    except UnicodeEncodeError as exc:
        raise RuntimeError(f"PUBLIC_BASE_URL host must be ASCII. {PUBLIC_BASE_URL_HELP}") from exc
    if not HOST_HEADER_RE.fullmatch(parsed.netloc):
        raise RuntimeError(f"PUBLIC_BASE_URL has an invalid host. {PUBLIC_BASE_URL_HELP}")
    return f"{parsed.scheme}://{parsed.netloc}"


def _parse_bool_env(value: str | None, name: str = "ENABLE_API_DOCS") -> bool | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if not normalized:
        return None
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} must be a boolean value (1/0, true/false).")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    reserved_slugs = SYSTEM_RESERVED_SLUGS
    environment = (os.getenv("ENVIRONMENT") or "development").strip().lower() or "development"
    raw_secret_salt = os.getenv("SECRET_SALT")
    if raw_secret_salt is None:
        if environment == "production":
            raise RuntimeError(f"SECRET_SALT must be set in production. {SECRET_SALT_HELP}")
        secret_salt = secrets.token_hex(32)
        logger.warning(
            "SECRET_SALT is not set; using an ephemeral random salt for development. "
            "Sessions will be invalidated on restart. %s",
            SECRET_SALT_HELP,
        )
    else:
        normalized_salt = raw_secret_salt.strip().lower()
        if not normalized_salt or normalized_salt in INSECURE_SECRET_SALTS:
            raise RuntimeError(f"SECRET_SALT must be set to a unique random value. {SECRET_SALT_HELP}")
        secret_salt = raw_secret_salt

    enable_docs_override = _parse_bool_env(os.getenv("ENABLE_API_DOCS"), "ENABLE_API_DOCS")
    enable_api_docs = (environment != "production") if enable_docs_override is None else enable_docs_override
    enable_title_fetch_override = _parse_bool_env(os.getenv("ENABLE_TITLE_FETCH"), "ENABLE_TITLE_FETCH")
    enable_title_fetch = True if enable_title_fetch_override is None else enable_title_fetch_override
    public_base_url = _normalize_public_base_url(os.getenv("PUBLIC_BASE_URL"))
    raw_tagline = os.getenv("SITE_TAGLINE")
    tagline = raw_tagline if raw_tagline is not None and raw_tagline.strip() else None

    return Settings(
        site_name=os.getenv("SITE_NAME", "Rivulet Bin"),
        tagline=tagline,
        database_url=os.getenv("DATABASE_URL", "sqlite:///./pastebin.db"),
        secret_salt=secret_salt,
        max_content_size=int(os.getenv("MAX_CONTENT_SIZE", "200000")),
        reserved_slugs=reserved_slugs,
        environment=environment,
        enable_api_docs=enable_api_docs,
        public_base_url=public_base_url,
        enable_title_fetch=enable_title_fetch,
    )
