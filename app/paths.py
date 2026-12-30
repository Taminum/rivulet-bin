from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIRECTORY = BASE_DIR / "static"
TEMPLATES_DIRECTORY = BASE_DIR / "templates"
VENDOR_DIRECTORY = STATIC_DIRECTORY / "vendor"
PDF_FONT_PATH = VENDOR_DIRECTORY / "dejavu" / "DejaVuSans.ttf"

__all__ = [
    "BASE_DIR",
    "PDF_FONT_PATH",
    "STATIC_DIRECTORY",
    "TEMPLATES_DIRECTORY",
    "VENDOR_DIRECTORY",
]
