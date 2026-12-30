from __future__ import annotations

import pytest

from app.i18n import syntax_options
from app.services import (
    VALID_SYNTAX_VALUES,
    _resolve_effective_syntax,
    _resolve_view_syntax,
)
from app.syntaxes import SYNTAX_VALUES
from app.validation import detect_syntax, validate_content
from tests.access_utils import get_paste_row, new_client
from tests.helpers import extract_csrf_token, publish_paste
from tests.session_helpers import edit_key_from_success

DETECT_CASES = [
    ("json_object", '{"name": "rivulet", "items": [1, 2, 3]}', "json"),
    ("json_array", '[1, 2, 3]', "json"),
    ("json_invalid_looks_json", '{"name": "rivulet",}', "json"),
    ("yaml_config", "host: localhost\nport: 5432\n", "yaml"),
    ("yaml_nested", "server:\n  host: localhost\n  port: 5432\n", "yaml"),
    ("yaml_list", "items:\n  - one\n  - two\n", "yaml"),
    ("yaml_document", "---\nname: test\n", "yaml"),
    ("yaml_invalid_document", "---\nkey: [unclosed\n", "yaml"),
    ("python_annotation", "name: str", "python"),
    ("python_annotations_block", "name: str\nage: int", "python"),
    ("python_function", "def greet(name: str) -> str:\n    return f'Hello, {name}'", "python"),
    ("python_loop", "for i in range(3):\n    print(i)", "python"),
    ("javascript_object", 'const obj = {\n  foo: "bar"\n};', "javascript"),
    ("typescript_interface", "interface User {\n  id: number;\n}\nconst user: User = { id: 1 };", "typescript"),
    ("bash_script", "#!/bin/bash\nexport FOO=1\necho \"hello\"", "bash"),
    ("bash_loop", 'for f in *.txt; do\n  echo "$f"\ndone', "bash"),
    ("rust", "use std::io;\nfn main() {\n    println!(\"hi\");\n}", "rust"),
    ("go", "package main\n\nfunc main() {\n}", "go"),
    ("toml", "[server]\nhost = \"localhost\"\nport = 5432", "toml"),
    (
        "log_lines",
        "2026-12-29 12:00:00 INFO: server started on port 8080\n"
        "2026-12-29 12:00:01 INFO: database connection established\n"
        "2026-12-29 12:00:02 WARN: slow query took 1200ms\n",
        "text",
    ),
    ("html", '<div class="card">hello</div>', "html"),
    ("sql", "SELECT * FROM users WHERE id = 1;", "sql"),
]


@pytest.mark.parametrize(("name", "content", "expected"), DETECT_CASES, ids=[case[0] for case in DETECT_CASES])
def test_detect_syntax_representative_cases(name, content, expected):
    detected = detect_syntax(content)
    assert detected == expected
    assert detected in VALID_SYNTAX_VALUES


@pytest.mark.parametrize(
    ("content", "forbidden"),
    [
        ("Error: connection refused\nPlease check port 5432", "yaml"),
        ("const obj = {\n  foo: \"bar\"\n};", "yaml"),
        ("name: str", "yaml"),
        ("2026-12-29 12:00:00 INFO: started\n2026-12-29 12:00:01 WARN: slow", "yaml"),
    ],
)
def test_yaml_does_not_swallow_logs_js_or_python(content, forbidden):
    assert detect_syntax(content) != forbidden


def test_detect_syntax_never_returns_unknown_value():
    samples = [
        "",
        "hello world",
        "Error: connection refused\nPlease check port 5432",
        "const obj = {\n  foo: \"bar\"\n};",
        "name: str",
        "http://example.com",
        "1) [ ] paren",
    ]
    for sample in samples:
        assert detect_syntax(sample) in VALID_SYNTAX_VALUES


def test_manual_syntax_always_wins_over_auto_detection():
    json_content = '{"name": "manual"}'
    assert _resolve_effective_syntax(json_content, "auto", "code") == "json"
    assert _resolve_effective_syntax(json_content, "python", "code") == "python"
    assert _resolve_effective_syntax("anything", "auto", "markdown") == "auto"

    assert _resolve_view_syntax(json_content, "auto", "code") == "json"
    assert _resolve_view_syntax(json_content, "python", "code") == "python"
    assert _resolve_view_syntax(json_content, "javascript", "code") == "javascript"
    assert _resolve_view_syntax(json_content, "yaml", "code") == "yaml"
    assert _resolve_view_syntax("markdown", "markdown", "markdown") == "markdown"


def test_validation_reports_invalid_json_yaml_and_python():
    json_issue = validate_content('{"name": }', "json")
    assert json_issue is not None
    assert json_issue.line is not None

    yaml_issue = validate_content("---\nkey: [unclosed\n", "yaml")
    assert yaml_issue is not None
    assert yaml_issue.line is not None

    python_issue = validate_content("def broken(:\n    pass", "python")
    assert python_issue is not None
    assert python_issue.line == 1

    assert validate_content('{"ok": true}', "json") is None
    assert validate_content("key: value\nother: value\n", "yaml") is None
    assert validate_content("def ok():\n    return 1", "python") is None


def test_syntax_options_have_single_source_of_truth():
    english_values = [value for value, _label in syntax_options("en")]
    russian_values = [value for value, _label in syntax_options("ru")]
    assert english_values == list(SYNTAX_VALUES)
    assert russian_values == list(SYNTAX_VALUES)
    assert len(set(SYNTAX_VALUES)) == len(SYNTAX_VALUES)
    assert VALID_SYNTAX_VALUES == set(SYNTAX_VALUES)
    labels = dict(syntax_options("en"))
    assert labels["python"] == "Python"
    assert labels["yaml"] == "YAML"
    assert labels["shell"] == "Bash"
    ru_labels = dict(syntax_options("ru"))
    assert ru_labels["text"] == "Обычный текст"
    assert ru_labels["auto"] == "Автоопределение"


def test_detect_syntax_endpoint_matches_server_detector_and_checks_csrf_and_size(client):
    token = extract_csrf_token(client.get("/").text)
    samples = {
        '{"a": 1}': "json",
        "host: localhost\nport: 5432\n": "yaml",
        "def f(x: int) -> int:\n    return x": "python",
        "const obj = {\n  foo: \"bar\"\n};": "javascript",
        "Error: connection refused\nPlease check port 5432": detect_syntax("Error: connection refused\nPlease check port 5432"),
    }
    for content, expected in samples.items():
        response = client.post("/detect-syntax", data={"content": content, "csrf_token": token})
        assert response.status_code == 200
        assert response.json() == {"syntax": expected}

    missing_csrf = client.post("/detect-syntax", data={"content": "x"})
    assert missing_csrf.status_code == 403

    oversized = client.post("/detect-syntax", data={"content": "a" * 200_001, "csrf_token": token})
    assert oversized.status_code == 413


def test_publish_and_view_respect_manual_syntax(client):
    json_content = '{"name": "manual"}'
    manual = publish_paste(client, content=json_content, custom_slug="manual-syntax", syntax="python", mode="code")
    slug, key = edit_key_from_success(manual)
    assert get_paste_row(slug).syntax == "python"
    view = client.get(f"/{slug}")
    assert view.status_code == 200
    assert 'data-view-syntax="python"' in view.text

    automatic = publish_paste(client, content=json_content, custom_slug="auto-syntax", syntax="auto", mode="code")
    auto_slug, _ = edit_key_from_success(automatic)
    assert get_paste_row(auto_slug).syntax == "json"
    auto_view = client.get(f"/{auto_slug}")
    assert auto_view.status_code == 200
    assert 'data-view-syntax="json"' in auto_view.text


def test_client_has_no_duplicate_detection_regexes():
    source = open("app/static/app.js", encoding="utf-8").read()
    assert "detectSyntaxFromText" not in source
    assert "looksLikeYaml" not in source
    assert "TYPESCRIPT_RE" not in source
    assert '"/detect-syntax"' in source
