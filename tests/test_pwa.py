from __future__ import annotations

import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from app.services import (
    ASSET_VERSION,
    STATIC_DIRECTORY,
    compute_asset_version,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
NODE = shutil.which("node")
SW_HARNESS = Path(__file__).with_name("sw_harness.mjs")


def _png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG file"
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def test_service_worker_route_has_root_scope_and_no_cache(client):
    response = client.get("/sw.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/javascript")
    assert response.headers.get("service-worker-allowed") == "/"
    assert "no-cache" in response.headers.get("cache-control", "").lower()
    assert "rivulet-static-" in response.text
    assert "/static/sw.js" in response.text


def test_manifest_and_installable_png_icons(client):
    manifest_response = client.get("/static/manifest.json")
    assert manifest_response.status_code == 200
    manifest = json.loads(manifest_response.text)
    assert manifest["name"] == "Rivulet Bin"
    assert manifest["short_name"]
    assert manifest["start_url"] == "/"
    assert manifest["scope"] == "/"
    assert manifest["display"] == "standalone"
    assert manifest["theme_color"] and manifest["background_color"]

    icons = manifest["icons"]
    png_icons = [icon for icon in icons if icon["type"] == "image/png"]
    sizes = {icon["sizes"]: icon for icon in png_icons if "any" in icon.get("purpose", "")}
    assert "192x192" in sizes
    assert "512x512" in sizes
    maskable = [icon for icon in png_icons if "maskable" in icon.get("purpose", "")]
    assert maskable and maskable[0]["sizes"] == "512x512"

    for icon in icons:
        icon_response = client.get(icon["src"])
        assert icon_response.status_code == 200, icon["src"]
        if icon["type"] == "image/png":
            width, height = _png_size(icon_response.content)
            expected_width, expected_height = (int(part) for part in icon["sizes"].split("x"))
            assert (width, height) == (expected_width, expected_height), icon["src"]

    offline = client.get("/static/offline.html")
    assert offline.status_code == 200
    assert "You are offline" in offline.text
    assert "not available offline" in offline.text


def test_base_template_wires_manifest_icons_and_asset_version(client):
    page = client.get("/")
    assert page.status_code == 200
    assert 'rel="manifest" href="/static/manifest.json"' in page.text
    assert 'rel="apple-touch-icon" href="/static/icons/icon-192.png"' in page.text
    assert f'data-asset-version="{ASSET_VERSION}"' in page.text
    assert "data-ui=" in page.text
    assert f"/static/app.js?v={ASSET_VERSION}" in page.text

    app_js = (STATIC_DIRECTORY / "app.js").read_text(encoding="utf-8")
    assert 'register(swUrl, { scope: "/" })' in app_js
    assert 'swUrl = assetVersion ? `/sw.js?v=${encodeURIComponent(assetVersion)}` : "/sw.js"' in app_js
    assert 'scriptUrl.endsWith("/static/sw.js")' in app_js
    assert "rivulet-static-" in app_js


def test_asset_version_is_content_based_and_stable_across_processes(tmp_path):
    assert ASSET_VERSION == compute_asset_version(STATIC_DIRECTORY)
    assert ASSET_VERSION == compute_asset_version(STATIC_DIRECTORY)
    assert len(ASSET_VERSION) == 12
    int(ASSET_VERSION, 16)

    temp_static = tmp_path / "static"
    temp_static.mkdir()
    (temp_static / "app.js").write_text("console.log('one');", encoding="utf-8")
    first = compute_asset_version(temp_static)
    assert compute_asset_version(temp_static) == first
    (temp_static / "app.js").write_text("console.log('two');", encoding="utf-8")
    assert compute_asset_version(temp_static) != first

    script = "from app.services import ASSET_VERSION; print(ASSET_VERSION)"
    runs = [
        subprocess.run(
            [sys.executable, "-c", script],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        for _ in range(2)
    ]
    for run in runs:
        assert run.returncode == 0, run.stderr
    assert runs[0].stdout.strip() == runs[1].stdout.strip() == ASSET_VERSION


def test_service_worker_source_never_precaches_pages():
    source = (STATIC_DIRECTORY / "sw.js").read_text(encoding="utf-8")
    assert 'url.pathname.startsWith("/static/")' in source
    for sensitive in ("/account", "/export", "/edit", "/revisions", "/open", "/raw", "/login", "/register"):
        assert f'"{sensitive}' not in source
    assert "PRECACHE_URLS" in source
    assert "CACHE_PREFIX" in source


@pytest.mark.skipif(NODE is None, reason="Node.js is required to run the service worker harness")
def test_service_worker_node_harness():
    result = subprocess.run(
        [NODE, str(SW_HARNESS)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert "SW harness:" in result.stdout
    assert "FAIL" not in result.stdout
