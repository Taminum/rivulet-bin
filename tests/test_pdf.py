from __future__ import annotations

import re

from sqlalchemy import select

from app.database import SessionLocal
from app.models import Paste
from app.routers.paste_routes import _sanitize_pdf_text
from tests.access_utils import get_paste_row, new_client, set_expire_at
from tests.helpers import publish_paste
from tests.session_helpers import edit_key_from_success

PDF_PAGE_RE = re.compile(rb"/Type\s*/Page\b")


def _page_count(pdf_bytes: bytes) -> int:
    return len(PDF_PAGE_RE.findall(pdf_bytes))


def _assert_pdf(response) -> bytes:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/pdf")
    data = response.content
    assert data.startswith(b"%PDF")
    assert _page_count(data) >= 1
    return data


def test_pdf_renders_cyrillic_and_unicode(client):
    content = "Привет мир! Это тестовый текст на русском.\n日本語と emoji 😀 и стрелка → ✓"
    published = publish_paste(
        client,
        content=content,
        title="Кириллица и Unicode",
        custom_slug="pdf-cyrillic",
        syntax="text",
        mode="code",
    )
    slug, _ = edit_key_from_success(published)
    response = client.get(f"/raw/{slug}/pdf")
    data = _assert_pdf(response)
    assert len(data) > 5000
    assert _page_count(data) == 1


def test_pdf_handles_empty_content(client):
    published = publish_paste(client, content="placeholder", custom_slug="pdf-empty", syntax="text", mode="code")
    slug, _ = edit_key_from_success(published)
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        paste.content = ""
        session.commit()
    response = client.get(f"/raw/{slug}/pdf")
    data = _assert_pdf(response)
    assert _page_count(data) == 1


def test_pdf_wraps_long_unbroken_line_without_truncation(client):
    content = "A" * 20_000
    published = publish_paste(client, content=content, custom_slug="pdf-longline", syntax="text", mode="code")
    slug, _ = edit_key_from_success(published)
    response = client.get(f"/raw/{slug}/pdf")
    data = _assert_pdf(response)
    assert _page_count(data) > 1


def test_pdf_multipage_large_content(client):
    content = "\n".join(f"line {index:04d}: " + "текст " * 8 for index in range(1500))
    assert len(content) < 200_000
    published = publish_paste(client, content=content, custom_slug="pdf-multipage", syntax="text", mode="code")
    slug, _ = edit_key_from_success(published)
    response = client.get(f"/raw/{slug}/pdf")
    data = _assert_pdf(response)
    assert _page_count(data) >= 5


def test_pdf_handles_control_and_extreme_characters_without_500(client):
    published = publish_paste(client, content="placeholder", custom_slug="pdf-extreme", syntax="text", mode="code")
    slug, _ = edit_key_from_success(published)
    with SessionLocal() as session:
        paste = session.scalar(select(Paste).where(Paste.slug == slug))
        assert paste is not None
        paste.content = "control \x00\x01\x02\x7f chars\n\tТабы и \u200b zero width\n😀😀 漢字"
        session.commit()
    response = client.get(f"/raw/{slug}/pdf")
    _assert_pdf(response)

    sanitized = _sanitize_pdf_text("Привет\x00\x7f\n\tмир\ud800")
    assert "Привет" in sanitized
    assert "мир" in sanitized
    assert "\x00" not in sanitized
    assert "\x7f" not in sanitized
    assert "\ud800" not in sanitized
    assert "\t" not in sanitized


def test_pdf_refuses_unavailable_material_without_500(client):
    expired = publish_paste(client, content="expired pdf", custom_slug="pdf-expired", expires="1h")
    expired_slug, _ = edit_key_from_success(expired)
    set_expire_at(expired_slug, past=True)
    assert client.get(f"/raw/{expired_slug}/pdf").status_code == 404

    private = publish_paste(
        client,
        content="private pdf",
        custom_slug="pdf-private",
        visibility="private",
    )
    private_slug, private_key = edit_key_from_success(private)
    assert client.get(f"/raw/{private_slug}/pdf").status_code == 403
    _assert_pdf(client.get(f"/raw/{private_slug}/pdf", params={"key": private_key}))

    burn = publish_paste(client, content="burn pdf", custom_slug="pdf-burn", expires="burn")
    burn_slug, _ = edit_key_from_success(burn)
    assert client.get(f"/raw/{burn_slug}/pdf").status_code == 403

    assert client.get("/raw/missing-slug/pdf").status_code == 404


def test_pdf_encrypted_paste_does_not_leak_ciphertext(client):
    ciphertext = "ENCRYPTED_CIPHERTEXT_BLOB_99"
    published = publish_paste(
        client,
        content=ciphertext,
        custom_slug="pdf-encrypted",
        encrypted="true",
    )
    slug, key = edit_key_from_success(published)
    response = client.get(f"/raw/{slug}/pdf")
    data = _assert_pdf(response)
    assert ciphertext.encode() not in data
    assert get_paste_row(slug).is_encrypted
