from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from datetime import datetime, timezone

import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.access import get_paste_access, is_paste_expired
from app.models import Bookmark, Note, Paste, PasteCollaborator, PasteLink, PasteRevision, Sticker, User
from migrations.schema import metadata as target_metadata
from tests.legacy_schema import (
    HEAD_REVISION,
    LEGACY_DATA,
    create_legacy_schema,
    seed_legacy_data,
    verify_legacy_restored,
    verify_migrated_data,
)
from tests.migration_helpers import current_revision, is_postgres_url, libpq_url, upgrade_database

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not (TEST_DATABASE_URL and is_postgres_url(TEST_DATABASE_URL)),
    reason="PostgreSQL rehearsal requires TEST_DATABASE_URL pointing to PostgreSQL (CI postgres job)",
)


def _require_tool(name: str) -> str:
    path = shutil.which(name)
    if not path:
        pytest.skip(f"{name} is not installed; PostgreSQL client tools are required for backup/restore")
    return path


def _run(command: list[str]) -> None:
    completed = subprocess.run(command, capture_output=True, text=True, timeout=180)
    if completed.returncode != 0:
        raise AssertionError(
            f"Command failed ({completed.returncode}): {' '.join(command)}\n"
            f"stdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )


def test_postgres_legacy_migration_backup_and_restore(tmp_path):
    pg_dump = _require_tool("pg_dump")
    pg_restore = _require_tool("pg_restore")

    base_url = make_url(TEST_DATABASE_URL)
    admin_engine = create_engine(
        base_url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
    )
    created_databases: list[str] = []
    engines = []

    def create_database(prefix: str) -> tuple[str, str]:
        name = f"rivulet_{prefix}_{uuid.uuid4().hex[:10]}"
        with admin_engine.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{name}"'))
        created_databases.append(name)
        return name, base_url.set(database=name).render_as_string(hide_password=False)

    try:
        rehearsal_name, rehearsal_url = create_database("rehearsal")
        legacy_engine = create_engine(rehearsal_url)
        engines.append(legacy_engine)
        create_legacy_schema(legacy_engine)
        seed_legacy_data(legacy_engine)

        before_dump = tmp_path / "before-migration.dump"
        _run(
            [
                pg_dump,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--file",
                str(before_dump),
                libpq_url(rehearsal_url),
            ]
        )
        assert before_dump.stat().st_size > 0

        restore_before_name, restore_before_url = create_database("restore_before")
        _run(
            [
                pg_restore,
                "--no-owner",
                "--no-privileges",
                "--dbname",
                libpq_url(restore_before_url),
                str(before_dump),
            ]
        )
        restore_before_engine = create_engine(restore_before_url)
        engines.append(restore_before_engine)
        verify_legacy_restored(restore_before_engine)
        restore_before_engine.dispose()

        legacy_engine.dispose()
        upgrade_database(rehearsal_url, "head")
        assert current_revision(rehearsal_url) == HEAD_REVISION

        migrated_engine = create_engine(rehearsal_url)
        engines.append(migrated_engine)
        verify_migrated_data(migrated_engine)

        with Session(migrated_engine) as session:
            users = session.scalars(sa.select(User).order_by(User.id)).all()
            assert [user.username for user in users] == ["alice", "bob"]
            assert all(user.session_version == 0 for user in users)
            assert all(len(user.session_epoch) == 32 for user in users)
            assert users[0].preferred_language == "ru"
            assert users[0].theme_preference == "light"
            assert users[0].pygments_theme == "monokai"

            pastes = session.scalars(sa.select(Paste).order_by(Paste.id)).all()
            assert len(pastes) == len(LEGACY_DATA["pastes"])
            by_slug = {paste.slug: paste for paste in pastes}
            code = by_slug["legacy-code"]
            assert code.owner is not None and code.owner.username == "alice"
            assert code.creator is not None and code.creator.username == "alice"
            assert code.last_editor is not None and code.last_editor.username == "bob"
            assert {collaborator.user.username for collaborator in code.collaborators} == {"bob"}
            assert [revision.revision_number for revision in code.revisions] == [2, 1]
            assert {link.target_slug for link in code.outgoing_links} == {"legacy-md"}
            assert [sticker.text for sticker in code.stickers] == ["note on code"]
            assert code.visibility == "unlisted"
            assert code.is_encrypted is False
            assert code.expire_at == datetime(2030, 1, 2, 3, 4, 5, tzinfo=timezone.utc)
            assert not is_paste_expired(code)
            assert get_paste_access(code).can_read

            expired = by_slug["legacy-expired"]
            assert is_paste_expired(expired)
            assert not get_paste_access(expired).can_read

            encrypted = by_slug["legacy-encrypted"]
            assert encrypted.is_encrypted is True
            assert encrypted.content == "base64-ciphertext-АБВ-=="
            assert encrypted.edit_key == "edit-key-enc-12"

            burn = by_slug["legacy-burn"]
            assert burn.expire_after_views == 1 and burn.view_count == 0
            assert not is_paste_expired(burn)

            link = by_slug["legacy-link"]
            assert link.is_url is True
            assert link.content == "https://example.com/path?q=1"

            markdown = by_slug["legacy-md"]
            assert "[[legacy-code]]" in markdown.content
            assert markdown.view_mode == "markdown"
            assert markdown.syntax == "markdown"

            assert session.scalar(sa.select(sa.func.count()).select_from(Bookmark)) == 2
            assert session.scalar(sa.select(sa.func.count()).select_from(Note)) == 2
            assert session.scalar(sa.select(sa.func.count()).select_from(Sticker)) == 2
            assert session.scalar(sa.select(sa.func.count()).select_from(PasteLink)) == 2
            assert session.scalar(sa.select(sa.func.count()).select_from(PasteCollaborator)) == 2
            assert session.scalar(sa.select(sa.func.count()).select_from(PasteRevision)) == 4

        migrated_engine.dispose()
        upgrade_database(rehearsal_url, "head")
        recheck_engine = create_engine(rehearsal_url)
        engines.append(recheck_engine)
        verify_migrated_data(recheck_engine)
        recheck_engine.dispose()

        after_dump = tmp_path / "after-migration.dump"
        _run(
            [
                pg_dump,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--file",
                str(after_dump),
                libpq_url(rehearsal_url),
            ]
        )
        assert after_dump.stat().st_size > 0

        restore_after_name, restore_after_url = create_database("restore_after")
        _run(
            [
                pg_restore,
                "--no-owner",
                "--no-privileges",
                "--dbname",
                libpq_url(restore_after_url),
                str(after_dump),
            ]
        )
        restore_after_engine = create_engine(restore_after_url)
        engines.append(restore_after_engine)
        verify_migrated_data(restore_after_engine)

        pastes_table = target_metadata.tables["pastes"]
        with restore_after_engine.begin() as connection:
            connection.execute(
                pastes_table.insert().values(
                    slug="post-restore-row",
                    title="Post restore",
                    tags_json="[]",
                    content="inserted after restore",
                    syntax="text",
                    view_mode="code",
                    edit_key="edit-key-post-restore",
                    view_count=0,
                )
            )
            inserted = connection.execute(
                sa.select(pastes_table).where(pastes_table.c.slug == "post-restore-row")
            ).one()
        assert inserted.id > 16
        assert inserted.visibility == "unlisted"
        assert inserted.is_encrypted is False
        assert inserted.is_url is False
        restore_after_engine.dispose()
    finally:
        for engine in engines:
            try:
                engine.dispose()
            except Exception:
                pass
        for name in created_databases:
            try:
                with admin_engine.connect() as connection:
                    connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            except Exception:
                pass
        admin_engine.dispose()
