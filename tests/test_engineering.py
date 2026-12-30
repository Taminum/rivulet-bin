from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from app import paths
from app import services

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_asset_and_template_paths_are_absolute_and_exist():
    assert paths.BASE_DIR.is_absolute()
    assert paths.STATIC_DIRECTORY == paths.BASE_DIR / "static"
    assert paths.TEMPLATES_DIRECTORY == paths.BASE_DIR / "templates"
    assert paths.STATIC_DIRECTORY.is_dir()
    assert paths.TEMPLATES_DIRECTORY.is_dir()
    assert paths.PDF_FONT_PATH.is_file()
    assert paths.PDF_FONT_PATH.is_absolute()
    assert services.STATIC_DIRECTORY == paths.STATIC_DIRECTORY
    assert list(services.templates.env.loader.searchpath) == [str(paths.TEMPLATES_DIRECTORY)]


def test_app_serves_pages_and_static_assets_from_another_working_directory(tmp_path):
    db_path = tmp_path / "cwd.db"
    script = """
import app.models  # noqa: F401
from app.database import Base, engine
Base.metadata.create_all(bind=engine)
from fastapi.testclient import TestClient
from app.main import app
with TestClient(app) as client:
    assert client.get('/healthz').status_code == 200
    home = client.get('/')
    assert home.status_code == 200
    assert '/static/styles.css' in home.text
    assert client.get('/static/styles.css').status_code == 200
    assert client.get('/static/app.js').status_code == 200
print('ok')
"""
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(REPO_ROOT),
            "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
            "SECRET_SALT": "cwd-test-salt-0123456789abcdef0123456789abcdef",
            "ENVIRONMENT": "development",
            "ENABLE_TITLE_FETCH": "0",
        }
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert result.stdout.strip().splitlines()[-1] == "ok"


def test_unused_marked_bundle_is_removed():
    marked = paths.STATIC_DIRECTORY / "vendor" / "marked"
    assert not (marked / "marked.min.js").exists()
    assert (marked / "LICENSE.md").is_file()


def test_vendor_license_files_are_present():
    vendor = paths.STATIC_DIRECTORY / "vendor"
    for relative in (
        "dejavu/LICENSE.txt",
        "inter/LICENSE.txt",
        "codemirror/LICENSE.txt",
        "marked/LICENSE.md",
    ):
        license_path = vendor / relative
        assert license_path.is_file(), relative
        assert license_path.stat().st_size > 200, relative
