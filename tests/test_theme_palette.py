from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.i18n import TRANSLATIONS, client_messages
from tests.access_utils import new_client, register_user

ROOT = Path(__file__).resolve().parent.parent
STYLES_PATH = ROOT / "app" / "static" / "styles.css"
STYLES = STYLES_PATH.read_text(encoding="utf-8")
TOKEN_RE = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;]+);")
HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
NODE = shutil.which("node")
THEME_INIT_HARNESS = Path(__file__).with_name("theme_init_harness.mjs")


def _tokens(selector: str) -> dict[str, str]:
    pattern = re.compile(rf"(?m)^{re.escape(selector)}\s*\{{([^{{}}]*)\}}")
    match = pattern.search(STYLES)
    assert match, f"missing CSS block {selector}"
    return {name.lstrip("-"): value.strip() for name, value in TOKEN_RE.findall(match.group(1))}


def _palette_tokens(palette: str, theme: str) -> dict[str, str]:
    tokens = _tokens(":root")
    if theme == "dark":
        tokens.update(_tokens('html[data-theme="dark"]'))
    if palette == "workbench":
        tokens.update(_tokens('html[data-palette="workbench"]'))
        if theme == "dark":
            tokens.update(_tokens('html[data-palette="workbench"][data-theme="dark"]'))
    return tokens


def _luminance(hex_value: str) -> float:
    value = hex_value.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    channels = []
    for index in (0, 2, 4):
        channel = int(value[index:index + 2], 16) / 255
        channels.append(channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4)
    red, green, blue = channels
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(foreground: str, background: str) -> float:
    first, second = _luminance(foreground), _luminance(background)
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


TEXT_PAIRS = [
    ("ink", "bg"),
    ("ink-2", "panel-2"),
    ("soft", "bg"),
    ("soft", "panel"),
    ("soft", "panel-3"),
    ("faint", "bg"),
    ("faint", "panel"),
    ("faint", "panel-2"),
    ("faint", "panel-3"),
    ("code-faint", "code-bg"),
    ("code-ink", "code-bg"),
    ("accent-ink", "bg"),
    ("accent-ink", "panel"),
    ("accent-ink", "accent-soft"),
    ("accent-ink", "accent-softer"),
    ("on-accent", "accent"),
    ("on-accent", "accent-hover"),
    ("danger", "panel"),
    ("danger", "danger-soft"),
    ("warn", "panel"),
    ("warn", "warn-soft"),
    ("ok", "panel"),
    ("ok", "ok-soft"),
    ("kind-md-ink", "kind-md-bg"),
    ("kind-py-ink", "kind-py-bg"),
    ("kind-link-ink", "kind-link-bg"),
    ("kind-neutral-ink", "kind-neutral-bg"),
    ("tok-k", "code-bg"),
    ("tok-s", "code-bg"),
    ("tok-c", "code-bg"),
    ("tok-f", "code-bg"),
    ("tok-n", "code-bg"),
    ("tok-t", "code-bg"),
    ("tok-d", "code-bg"),
]

REQUIRED_TOKENS = {
    "bg-top", "bg", "panel", "panel-2", "panel-3", "ink", "ink-2", "soft", "faint",
    "line", "line-strong", "accent", "accent-hover", "accent-ink", "on-accent",
    "accent-soft", "accent-softer", "ok", "ok-soft", "warn", "warn-soft", "danger",
    "danger-soft", "kind-md-bg", "kind-md-ink", "kind-py-bg", "kind-py-ink",
    "kind-link-bg", "kind-link-ink", "kind-neutral-bg", "kind-neutral-ink",
    "shadow-1", "shadow-2", "shadow-pop", "ring", "code-bg", "code-ink", "code-line",
    "code-faint", "tok-k", "tok-s", "tok-c", "tok-f", "tok-n", "tok-t", "tok-d",
    "editor-selection", "editor-active-line",
}


def test_classic_palette_is_default_in_ssr_and_uses_original_logo(client):
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert 'data-palette="classic"' in html
    assert 'data-default-palette="classic"' in html
    assert 'class="mark-classic"' in html
    assert 'src="/static/brand-owl.svg"' in html
    assert 'class="mark-workbench"' in html

    login = client.get("/login")
    assert login.status_code == 200
    assert 'class="mark-classic"' in login.text
    assert 'src="/static/brand-owl.svg"' in login.text

    classic_logo_bytes = (ROOT / "app" / "static" / "brand-owl.svg").read_bytes()
    workbench_logo_bytes = (ROOT / "app" / "static" / "brand-owl-workbench.svg").read_bytes()
    classic_logo = classic_logo_bytes.decode("utf-8")
    workbench_logo = workbench_logo_bytes.decode("utf-8")
    assert 'viewBox="0 0 240 240"' in classic_logo
    assert "#caa155" in classic_logo
    assert 'viewBox="0 0 64 64"' in workbench_logo
    assert "#e8855a" in workbench_logo
    assert client.get("/static/brand-owl.svg").content == classic_logo_bytes
    assert client.get("/static/brand-owl-workbench.svg").content == workbench_logo_bytes


def test_palette_switch_controls_are_present_and_localized(client):
    home = client.get("/")
    assert home.status_code == 200
    assert 'data-command-action="palette"' in home.text
    assert "Palette: Classic / Workbench" in home.text

    russian_guest = new_client()
    russian_guest.cookies.set("rivulet_lang", "ru")
    home_ru = russian_guest.get("/")
    assert home_ru.status_code == 200
    assert "Палитра: Classic / Workbench" in home_ru.text

    register_user(client, "palette_user")
    account = client.get("/account?tab=settings")
    assert account.status_code == 200
    assert 'data-palette-set="classic"' in account.text
    assert 'data-palette-set="workbench"' in account.text
    assert "Palette: Classic / Workbench" in account.text
    assert ">Classic<" in account.text
    assert ">Workbench<" in account.text
    for key in TRANSLATIONS["en"]:
        assert key not in account.text, f"raw translation key {key!r} rendered on settings"

    for language in ("en", "ru"):
        messages = client_messages(language)
        assert set(messages["paletteLabels"]) == {"classic", "workbench"}
        assert messages["paletteLabels"]["classic"] == "Classic"
        assert messages["paletteLabels"]["workbench"] == "Workbench"
        assert "{palette}" in messages["paletteToggleLabel"]


def test_both_palettes_define_all_tokens_and_keep_b2_layout_tokens():
    root = _tokens(":root")
    for token in ("r-xs", "r-sm", "r-md", "r-lg", "r-xl", "sans", "mono", "dur-1", "dur-2", "ease"):
        assert token in root
    assert root["r-xs"] == "4px"
    assert root["r-sm"] == "5px"
    assert root["r-md"] == "6px"
    assert root["r-lg"] == "8px"
    assert root["r-xl"] == "10px"
    for selector in ('html[data-theme="dark"]', 'html[data-palette="workbench"]', 'html[data-palette="workbench"][data-theme="dark"]'):
        block = _tokens(selector)
        for token in ("r-xs", "r-sm", "r-md", "r-lg", "r-xl"):
            assert token not in block, f"{selector} must not change B.2 radii"

    for palette in ("classic", "workbench"):
        for theme in ("light", "dark"):
            tokens = _palette_tokens(palette, theme)
            missing = sorted(token for token in REQUIRED_TOKENS if token not in tokens)
            assert not missing, (palette, theme, missing)

    classic_light = _palette_tokens("classic", "light")
    classic_dark = _palette_tokens("classic", "dark")
    workbench_light = _palette_tokens("workbench", "light")
    workbench_dark = _palette_tokens("workbench", "dark")

    assert classic_light["accent"] == "#5e6ad2"
    assert classic_dark["accent"] == "#5e6ad2"
    assert classic_light["accent-2"] == "#0891b2"
    assert classic_dark["accent-2"] == "#06b6d4"
    assert classic_light["bg"] == "#f4f4f5"
    assert classic_dark["bg"] == "#08090a"
    assert classic_light["ink"] == "#18181b"
    assert classic_dark["ink"] == "#f7f8f8"

    assert workbench_light["accent"] == "#b4531f"
    assert workbench_dark["accent"] == "#e8855a"
    assert workbench_light["bg"] == "#edf1f0"
    assert workbench_dark["bg"] == "#10171b"
    assert workbench_light["accent-ink"] == "#9a4517"
    assert workbench_dark["accent-ink"] == "#f2a583"


@pytest.mark.parametrize("palette", ["classic", "workbench"])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_palette_text_contrast_meets_wcag_aa(palette, theme):
    tokens = _palette_tokens(palette, theme)
    failures = []
    for foreground_token, background_token in TEXT_PAIRS:
        foreground = tokens[foreground_token]
        background = tokens[background_token]
        assert HEX_RE.match(foreground), (palette, theme, foreground_token, foreground)
        assert HEX_RE.match(background), (palette, theme, background_token, background)
        ratio = _contrast(foreground, background)
        if ratio < 4.5:
            failures.append((foreground_token, background_token, round(ratio, 2)))
    assert not failures, (palette, theme, failures)

    accent_ratio = _contrast(tokens["accent"], tokens["bg"])
    assert accent_ratio >= 3.0, (palette, theme, "focus accent on bg", round(accent_ratio, 2))
    assert _contrast(tokens["accent"], tokens["panel"]) >= 3.0


def test_theme_init_and_app_script_wire_palette_switch():
    theme_init = (ROOT / "app" / "static" / "theme-init.js").read_text(encoding="utf-8")
    app_js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8")
    assert 'localStorage.getItem("colorPalette")' in theme_init
    assert "root.dataset.palette = palette" in theme_init
    assert 'const PALETTE_KEY = "colorPalette"' in app_js
    assert 'const PALETTE_VALUES = ["classic", "workbench"]' in app_js
    assert 'data-palette-set' in app_js
    assert 'action === "palette"' in app_js
    assert 'cyclePalette()' in app_js
    assert 'data-command-action="palette"' in (ROOT / "app" / "templates" / "base.html").read_text(encoding="utf-8")
    assert 'data-palette-set="classic"' in (ROOT / "app" / "templates" / "account.html").read_text(encoding="utf-8")


def test_manifest_offline_and_service_worker_follow_classic_default():
    import json

    manifest = json.loads((ROOT / "app" / "static" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["theme_color"] == "#08090a"
    assert manifest["background_color"] == "#08090a"
    offline = (ROOT / "app" / "static" / "offline.html").read_text(encoding="utf-8")
    assert "--bg: #08090a;" in offline
    assert "--bg: #f4f4f5;" in offline
    assert "--accent: #8f97ea;" in offline
    assert "--accent: #4b57c4;" in offline
    sw = (ROOT / "app" / "static" / "sw.js").read_text(encoding="utf-8")
    assert '"/static/brand-owl.svg"' in sw
    assert '"/static/brand-owl-workbench.svg"' in sw


def test_palette_pages_keep_strict_csp_without_inline_scripts(client):
    register_user(client, "palette_csp_user")
    for path in ("/", "/account?tab=settings", "/login"):
        response = client.get(path)
        assert response.status_code == 200
        csp = response.headers["content-security-policy"]
        directives = {}
        for part in csp.split(";"):
            part = part.strip()
            if not part:
                continue
            name, _, value = part.partition(" ")
            directives[name] = value.strip()
        assert directives["script-src"] == "'self'"
        assert "unsafe-inline" not in directives["script-src"]
        script_tags = re.findall(r"<script\b[^>]*>", response.text, flags=re.IGNORECASE)
        assert script_tags
        for tag in script_tags:
            assert re.search(r'\bsrc="', tag), tag


@pytest.mark.skipif(NODE is None, reason="Node.js is required to run the theme-init harness")
def test_theme_init_harness_applies_palette_before_paint():
    result = subprocess.run(
        [NODE, str(THEME_INIT_HARNESS)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert "Theme init harness: 4/4 checks passed" in result.stdout
