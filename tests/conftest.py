from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_EXPLICIT_TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
if _EXPLICIT_TEST_DATABASE_URL:
    os.environ["DATABASE_URL"] = _EXPLICIT_TEST_DATABASE_URL
else:
    _DB_PATH = Path(tempfile.mkdtemp(prefix="rivulet-tests-")) / "test.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{_DB_PATH.as_posix()}"
os.environ["SECRET_SALT"] = "test-secret-salt-0123456789abcdef0123456789abcdef"
os.environ["ENVIRONMENT"] = "development"

from fastapi.testclient import TestClient  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import _rate_limit_store  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_database():
    get_settings.cache_clear()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    _rate_limit_store.clear()
    yield
    _rate_limit_store.clear()
    get_settings.cache_clear()


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
