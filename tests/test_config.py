from __future__ import annotations

import pytest

from app.config import get_settings


@pytest.fixture
def settings_env(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


@pytest.mark.parametrize(
    ("environment", "salt"),
    [
        ("development", ""),
        ("production", ""),
        ("development", "   "),
        ("development", "change-me-in-production"),
        ("production", "change-me-in-production"),
        ("development", "change-me-before-production"),
        ("production", "change-me-before-production"),
    ],
)
def test_rejects_empty_or_known_salt(settings_env, environment, salt):
    settings_env.setenv("ENVIRONMENT", environment)
    settings_env.setenv("SECRET_SALT", salt)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="SECRET_SALT"):
        get_settings()


def test_rejects_missing_salt_in_production(settings_env):
    settings_env.setenv("ENVIRONMENT", "production")
    settings_env.delenv("SECRET_SALT", raising=False)
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="SECRET_SALT"):
        get_settings()


def test_development_without_salt_uses_ephemeral_random_salt(settings_env, caplog):
    settings_env.delenv("SECRET_SALT", raising=False)
    settings_env.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    with caplog.at_level("WARNING"):
        first = get_settings()
    assert len(first.secret_salt) >= 32
    assert "SECRET_SALT" in caplog.text
    get_settings.cache_clear()
    second = get_settings()
    assert first.secret_salt != second.secret_salt


def test_accepts_custom_salt(settings_env):
    settings_env.setenv("SECRET_SALT", "a-unique-random-value-for-tests-123456")
    get_settings.cache_clear()
    assert get_settings().secret_salt == "a-unique-random-value-for-tests-123456"


def test_enable_title_fetch_flag(settings_env):
    settings_env.setenv("SECRET_SALT", "a-unique-random-value-for-tests-123456")
    settings_env.delenv("ENABLE_TITLE_FETCH", raising=False)
    get_settings.cache_clear()
    assert get_settings().enable_title_fetch is True

    settings_env.setenv("ENABLE_TITLE_FETCH", "0")
    get_settings.cache_clear()
    assert get_settings().enable_title_fetch is False

    settings_env.setenv("ENABLE_TITLE_FETCH", "yes")
    get_settings.cache_clear()
    assert get_settings().enable_title_fetch is True

    settings_env.setenv("ENABLE_TITLE_FETCH", "not-a-bool")
    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="ENABLE_TITLE_FETCH"):
        get_settings()
