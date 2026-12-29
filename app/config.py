from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass
from functools import lru_cache


logger = logging.getLogger(__name__)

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


@dataclass(frozen=True)
class Settings:
    site_name: str
    tagline: str
    database_url: str
    secret_salt: str
    max_content_size: int
    reserved_slugs: frozenset[str]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    reserved_slugs = frozenset(
        {
            "about",
            "account",
            "api",
            "docs",
            "edit",
            "healthz",
            "login",
            "logout",
            "openapi.json",
            "publish",
            "raw",
            "register",
            "static",
            "success",
        }
    )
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

    return Settings(
        site_name=os.getenv("SITE_NAME", "Rivulet Bin"),
        tagline=os.getenv(
            "SITE_TAGLINE",
            "Create pastes, publish notes, and shorten links without the clutter.",
        ),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./pastebin.db"),
        secret_salt=secret_salt,
        max_content_size=int(os.getenv("MAX_CONTENT_SIZE", "200000")),
        reserved_slugs=reserved_slugs,
    )
