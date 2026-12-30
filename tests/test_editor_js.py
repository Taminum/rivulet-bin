from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
HARNESS = Path(__file__).with_name("editor_js_harness.mjs")


@pytest.mark.skipif(NODE is None, reason="Node.js is required to run the editor JS harness")
def test_editor_preview_syntax_and_task_js_flow():
    result = subprocess.run(
        [NODE, str(HARNESS)],
        cwd=HARNESS.parent.parent,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
    assert "10/10 editor JS harness checks passed" in result.stdout
