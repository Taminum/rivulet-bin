from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
RUN_BROWSER_E2E = os.environ.get("RUN_BROWSER_E2E") == "1"
ARTIFACTS_DIR = Path(
    os.environ.get("BROWSER_E2E_ARTIFACTS", str(REPO_ROOT / "test-results" / "browser"))
)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_health(base_url: str, timeout: float = 30.0) -> None:
    import urllib.request

    deadline = time.monotonic() + timeout
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/healthz", timeout=1.0) as response:
                if response.status == 200:
                    return
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        time.sleep(0.15)
    raise RuntimeError(f"uvicorn did not become healthy: {last_error}")


@pytest.fixture(scope="module")
def live_server():
    if not RUN_BROWSER_E2E:
        pytest.skip("Set RUN_BROWSER_E2E=1 and install Playwright Chromium to run browser smoke tests")
    workdir = Path(tempfile.mkdtemp(prefix="rivulet-browser-smoke-"))
    db_path = workdir / "smoke.db"
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": f"sqlite:///{db_path.as_posix()}",
            "SECRET_SALT": "browser-smoke-secret-salt-0123456789abcdef0123456789",
            "ENVIRONMENT": "development",
            "ENABLE_TITLE_FETCH": "0",
            "ENABLE_API_DOCS": "0",
            "PUBLIC_BASE_URL": "",
        }
    )
    migration = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert migration.returncode == 0, migration.stdout + "\n" + migration.stderr
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    log_path = workdir / "uvicorn.log"
    log_file = log_path.open("wb")
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        cwd=REPO_ROOT,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        _wait_health(base_url)
        yield base_url
    except Exception:
        log_file.flush()
        tail = log_path.read_text(encoding="utf-8", errors="replace")[-4000:]
        if tail:
            print(tail)
        raise
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=10)
        log_file.close()
        shutil.rmtree(workdir, ignore_errors=True)


@pytest.mark.skipif(not RUN_BROWSER_E2E, reason="Set RUN_BROWSER_E2E=1 to run Playwright browser smoke tests")
def test_critical_browser_smoke(live_server):
    from playwright.sync_api import expect, sync_playwright

    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    console_errors: list[str] = []
    page_errors: list[str] = []
    csp_violations: list[dict[str, str]] = []
    report: dict[str, object] = {"base_url": live_server, "steps": [], "screenshots": []}

    def screenshot(page, name: str) -> None:
        path = ARTIFACTS_DIR / name
        page.screenshot(path=str(path), full_page=True)
        report["screenshots"].append(str(path.relative_to(REPO_ROOT)) if path.is_relative_to(REPO_ROOT) else str(path))

    def assert_no_browser_errors(page, step: str) -> None:
        violations = page.evaluate("window.__cspViolations || []")
        csp_violations.extend(violations)
        assert not console_errors, f"{step}: console errors: {console_errors}"
        assert not page_errors, f"{step}: page errors: {page_errors}"
        assert not violations, f"{step}: CSP violations: {violations}"
        report["steps"].append(step)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        context.add_init_script(
            """
            window.__cspViolations = [];
            document.addEventListener("securitypolicyviolation", (event) => {
              window.__cspViolations.push({
                violatedDirective: event.violatedDirective,
                blockedURI: event.blockedURI,
                sourceFile: event.sourceFile || "",
              });
            });
            """
        )
        page = context.new_page()
        page.on(
            "console",
            lambda message: console_errors.append(message.text) if message.type == "error" else None,
        )
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        try:
            # 1. Home loads and publishes a markdown paste with a checklist.
            page.goto(f"{live_server}/", wait_until="networkidle")
            expect(page.locator("h1, .brand")).not_to_be_empty()
            page.wait_for_selector(".CodeMirror")
            assert_no_browser_errors(page, "home loaded")
            screenshot(page, "01-home.png")

            # B.2 keeps the publication panel collapsed on desktop by default.
            configure = page.locator(".editor-quickbar [data-panel-toggle]")
            if configure.is_visible():
                configure.click()
                expect(page.locator(".dispatch-body")).to_be_visible()

            page.fill('input[name="title"]', "Browser smoke paste")
            page.select_option('select[name="mode"]', "markdown")
            page.select_option('select[name="syntax"]', "markdown")
            publish_content = (
                "# Smoke Heading\n\n"
                "Smoke paste body marker 7f3a.\n\n"
                "- [ ] smoke task\n"
                "- [x] done task\n\n"
                '<img src=x onerror="window.__xss=1">\n'
            )
            page.evaluate(
                """(value) => {
                    const wrapper = document.querySelector('.CodeMirror');
                    if (wrapper && wrapper.CodeMirror) {
                        wrapper.CodeMirror.setValue(value);
                        wrapper.CodeMirror.save();
                    } else {
                        document.querySelector('textarea[name="content"]').value = value;
                    }
                }""",
                publish_content,
            )
            page.click('button[type="submit"][form="paste-form"]:visible')
            page.wait_for_url(re.compile(r"/success/"))
            parsed = urlparse(page.url)
            slug = parsed.path.rstrip("/").split("/")[-1]
            key = parse_qs(parsed.query).get("key", [""])[0]
            assert slug and key
            report["slug"] = slug
            expect(page.locator("body")).to_contain_text("Browser smoke paste")
            screenshot(page, "02-success.png")
            assert_no_browser_errors(page, "paste published")

            # 2. View the paste as its anonymous editor: sanitized content and checklist.
            page.goto(f"{live_server}/{slug}?key={key}", wait_until="networkidle")
            expect(page.locator("article.markdown-body")).to_contain_text("Smoke paste body marker 7f3a.")
            expect(page.locator("article.markdown-body h1")).to_have_text("Smoke Heading")
            assert "onerror" not in page.content()
            assert page.evaluate("window.__xss") is None
            checkboxes = page.locator(".task-checkbox")
            expect(checkboxes).to_have_count(2)
            expect(checkboxes.nth(0)).not_to_be_checked()
            expect(checkboxes.nth(1)).to_be_checked()
            screenshot(page, "03-view.png")
            assert_no_browser_errors(page, "paste viewed")

            # 3. Toggle a checklist item and verify it persists after reload.
            with page.expect_response(
                lambda response: f"/toggle/{slug}" in response.url and response.request.method == "POST"
            ) as toggle_info:
                checkboxes.nth(0).click()
            assert toggle_info.value.status == 200
            assert toggle_info.value.json() == {"checked": True}
            expect(checkboxes.nth(0)).to_be_checked()
            page.reload(wait_until="networkidle")
            expect(page.locator(".task-checkbox").nth(0)).to_be_checked()
            screenshot(page, "04-view-toggled.png")
            assert_no_browser_errors(page, "checklist toggled")

            # 4. Editor live preview (server-rendered/sanitized) and save.
            page.goto(f"{live_server}/edit/{slug}?key={key}", wait_until="networkidle")
            page.wait_for_selector(".CodeMirror")
            page.select_option('select[name="mode"]', "markdown")
            page.select_option('select[name="syntax"]', "markdown")
            edit_content = (
                "# Preview Heading\n\n"
                "**bold text**\n\n"
                "- [ ] preview task\n\n"
                "<script>window.__xss=2</script>\n"
            )
            page.evaluate(
                """(value) => {
                    const wrapper = document.querySelector('.CodeMirror');
                    if (wrapper && wrapper.CodeMirror) {
                        wrapper.CodeMirror.setValue(value);
                        wrapper.CodeMirror.save();
                    } else {
                        document.querySelector('textarea[name="content"]').value = value;
                    }
                }""",
                edit_content,
            )
            page.click("[data-preview-toggle]")
            preview = page.locator("[data-preview-content]")
            expect(preview).to_be_visible()
            expect(preview.locator("h1")).to_have_text("Preview Heading")
            expect(preview.locator("strong")).to_have_text("bold text")
            expect(preview.locator(".task-checkbox")).to_have_count(1)
            assert preview.locator("script").count() == 0
            assert page.evaluate("window.__xss") is None
            screenshot(page, "05-editor-preview.png")
            assert_no_browser_errors(page, "editor preview")

            page.click('button[type="submit"][form="edit-form"]')
            page.wait_for_load_state("networkidle")
            page.goto(f"{live_server}/{slug}?key={key}", wait_until="networkidle")
            expect(page.locator("article.markdown-body h1")).to_have_text("Preview Heading")
            expect(page.locator("article.markdown-body strong")).to_have_text("bold text")
            assert_no_browser_errors(page, "editor saved")

            # 5. Register, logout, login through real forms and session cookies.
            username = f"smoke_{uuid.uuid4().hex[:10]}"
            password = "password123"
            page.goto(f"{live_server}/register", wait_until="networkidle")
            page.fill('input[name="username"]', username)
            page.fill('input[name="password"]', password)
            page.fill('input[name="confirm_password"]', password)
            page.click('button[type="submit"]')
            page.wait_for_url(re.compile(r"/account"))
            expect(page.locator("body")).to_contain_text(f"@{username}")
            screenshot(page, "06-account.png")
            assert_no_browser_errors(page, "registered and account loaded")

            page.click(".topbar-logout-button")
            page.wait_for_url(re.compile(r"/$"))
            expect(page.locator('a[href="/login"]').first).to_be_visible()
            assert_no_browser_errors(page, "logged out")

            page.goto(f"{live_server}/login", wait_until="networkidle")
            page.fill('input[name="username"]', username)
            page.fill('input[name="password"]', password)
            page.click('button[type="submit"]')
            page.wait_for_url(re.compile(r"/account"))
            expect(page.locator("body")).to_contain_text(f"@{username}")
            screenshot(page, "07-logged-in.png")
            assert_no_browser_errors(page, "logged in")
        except Exception:
            try:
                screenshot(page, "failure.png")
            except Exception:
                pass
            report["console_errors"] = console_errors
            report["page_errors"] = page_errors
            report["csp_violations"] = csp_violations
            (ARTIFACTS_DIR / "report.json").write_text(
                json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
            )
            raise
        finally:
            context.close()
            browser.close()

    report["console_errors"] = console_errors
    report["page_errors"] = page_errors
    report["csp_violations"] = csp_violations
    report["result"] = "passed"
    (ARTIFACTS_DIR / "report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )

@pytest.mark.skipif(not RUN_BROWSER_E2E, reason="Set RUN_BROWSER_E2E=1 to run Playwright browser smoke tests")
def test_palette_switch_default_and_persistence(live_server):
    from playwright.sync_api import expect, sync_playwright

    console_errors: list[str] = []
    page_errors: list[str] = []

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        context.add_init_script(
            """
            window.__cspViolations = [];
            document.addEventListener("securitypolicyviolation", (event) => {
              window.__cspViolations.push({
                violatedDirective: event.violatedDirective,
                blockedURI: event.blockedURI,
                sourceFile: event.sourceFile || "",
              });
            });
            """
        )
        page = context.new_page()
        page.on(
            "console",
            lambda message: console_errors.append(message.text) if message.type == "error" else None,
        )
        page.on("pageerror", lambda error: page_errors.append(str(error)))

        def read_state():
            return page.evaluate(
                """() => ({
                    palette: document.documentElement.dataset.palette,
                    theme: document.documentElement.dataset.theme,
                    accent: getComputedStyle(document.documentElement).getPropertyValue("--accent").trim(),
                    bg: getComputedStyle(document.documentElement).getPropertyValue("--bg").trim(),
                    stored: localStorage.getItem("colorPalette"),
                    themeColor: document.querySelector('meta[name="theme-color"]')?.getAttribute("content"),
                    classicDisplay: getComputedStyle(document.querySelector(".mark-classic")).display,
                    workbenchDisplay: getComputedStyle(document.querySelector(".mark-workbench")).display,
                    iconHref: document.querySelector('link[rel="icon"]')?.getAttribute("href"),
                })"""
            )

        try:
            page.goto(f"{live_server}/", wait_until="networkidle")
            state = read_state()
            assert state["palette"] == "classic", state
            assert state["theme"] == "dark", state
            assert state["accent"] == "#5e6ad2", state
            assert state["bg"] == "#08090a", state
            assert state["stored"] is None, state
            assert state["classicDisplay"] != "none", state
            assert state["workbenchDisplay"] == "none", state
            assert state["iconHref"] == "/static/brand-owl.svg", state
            assert state["themeColor"] == "#08090a", state

            page.click("[data-command-open]")
            expect(page.locator("[data-command-palette]")).to_have_attribute("data-open", "true")
            expect(page.locator('[data-command-action="palette"]')).to_be_visible()
            page.click('[data-command-action="palette"]')
            expect(page.locator("html")).to_have_attribute("data-palette", "workbench")
            state = read_state()
            assert state["palette"] == "workbench", state
            assert state["accent"] == "#e8855a", state
            assert state["bg"] == "#10171b", state
            assert state["stored"] == "workbench", state
            assert state["classicDisplay"] == "none", state
            assert state["workbenchDisplay"] != "none", state
            assert state["iconHref"] == "/static/brand-owl-workbench.svg", state
            assert state["themeColor"] == "#10171b", state

            page.reload(wait_until="networkidle")
            state = read_state()
            assert state["palette"] == "workbench", state
            assert state["accent"] == "#e8855a", state
            assert state["stored"] == "workbench", state

            page.click("[data-command-open]")
            expect(page.locator("[data-command-palette]")).to_have_attribute("data-open", "true")
            page.click('[data-command-action="palette"]')
            expect(page.locator("html")).to_have_attribute("data-palette", "classic")
            state = read_state()
            assert state["palette"] == "classic", state
            assert state["accent"] == "#5e6ad2", state
            assert state["stored"] == "classic", state
            assert state["iconHref"] == "/static/brand-owl.svg", state

            violations = page.evaluate("window.__cspViolations || []")
            assert not console_errors, f"console errors: {console_errors}"
            assert not page_errors, f"page errors: {page_errors}"
            assert not violations, f"CSP violations: {violations}"
        finally:
            context.close()
            browser.close()
