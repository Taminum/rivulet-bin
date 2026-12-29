from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.access import get_paste_access, is_paste_expired
from app.db_base import Base
from app.models import Paste
from migrations.schema import metadata as target_metadata
from tests.legacy_schema import (
    BASELINE_REVISION,
    HEAD_REVISION,
    create_legacy_schema,
    seed_legacy_data,
    verify_migrated_data,
)
from tests.migration_helpers import (
    current_revision,
    downgrade_database,
    stamp_database,
    temporary_database_url,
    upgrade_database,
)


def _assert_schema_matches_models(url: str) -> None:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            diffs = compare_metadata(context, Base.metadata)
        assert diffs == [], diffs
        inspector = inspect(engine)
        paste_columns = {column["name"]: column for column in inspector.get_columns("pastes")}
        user_columns = {column["name"]: column for column in inspector.get_columns("users")}
        assert paste_columns["is_encrypted"]["default"] is not None
        assert paste_columns["is_url"]["default"] is not None
        assert paste_columns["visibility"]["default"] is not None
        assert user_columns["session_version"]["default"] is not None
        assert "unlisted" in str(paste_columns["visibility"]["default"]).lower()
        assert "0" in str(user_columns["session_version"]["default"])
        if engine.dialect.name == "postgresql":
            assert "false" in str(paste_columns["is_encrypted"]["default"]).lower()
            assert "false" in str(paste_columns["is_url"]["default"]).lower()
        else:
            for name in ("is_encrypted", "is_url"):
                value = str(paste_columns[name]["default"]).strip().strip("'").lower()
                assert value in {"0", "false"}, (name, value)
    finally:
        engine.dispose()


def _create_minimal_legacy_schema(engine) -> None:
    metadata = sa.MetaData()
    sa.Table(
        "users",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("username", sa.String(32), unique=True, index=True),
        sa.Column("password_hash", sa.String(255)),
        sa.Column("created_at", sa.DateTime),
    )
    sa.Table(
        "pastes",
        metadata,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("slug", sa.String(64), unique=True, index=True),
        sa.Column("title", sa.String(120)),
        sa.Column("content", sa.Text),
        sa.Column("syntax", sa.String(40)),
        sa.Column("view_mode", sa.String(20)),
        sa.Column("is_url", sa.Boolean),
        sa.Column("edit_key", sa.String(64)),
        sa.Column("view_count", sa.Integer),
        sa.Column("last_viewed_at", sa.DateTime),
        sa.Column("created_at", sa.DateTime),
        sa.Column("updated_at", sa.DateTime),
    )
    metadata.create_all(engine)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO users (id, username, password_hash) VALUES (:id, :username, :password_hash)"
            ),
            {"id": 1, "username": "legacy", "password_hash": "hash"},
        )
        connection.execute(
            sa.text(
                "INSERT INTO pastes (id, slug, title, content, syntax, view_mode, is_url, edit_key, view_count) "
                "VALUES (:id, :slug, :title, :content, :syntax, :view_mode, :is_url, :edit_key, :view_count)"
            ),
            {
                "id": 1,
                "slug": "legacy-slug",
                "title": "Legacy title",
                "content": "legacy secret",
                "syntax": "text",
                "view_mode": "code",
                "is_url": False,
                "edit_key": "legacy-key",
                "view_count": 0,
            },
        )


def test_upgrade_head_on_empty_database_creates_current_schema():
    with temporary_database_url() as url:
        upgrade_database(url, "head")
        assert current_revision(url) == HEAD_REVISION
        _assert_schema_matches_models(url)

        upgrade_database(url, "head")
        assert current_revision(url) == HEAD_REVISION
        _assert_schema_matches_models(url)


def test_legacy_f2acec5_schema_upgrade_preserves_data_and_is_idempotent():
    with temporary_database_url() as url:
        engine = create_engine(url)
        try:
            create_legacy_schema(engine)
            seed_legacy_data(engine)
        finally:
            engine.dispose()

        upgrade_database(url, "head")
        assert current_revision(url) == HEAD_REVISION

        engine = create_engine(url)
        try:
            verify_migrated_data(engine)
            _assert_schema_matches_models(url)

            with Session(engine) as session:
                code = session.scalar(sa.select(Paste).where(Paste.slug == "legacy-code"))
                assert code is not None
                assert code.content == "print('привет')\n# markdown [[legacy-md]]"
                assert code.edit_key == "edit-key-code-10"
                assert code.visibility == "unlisted"
                assert not is_paste_expired(code)
                assert get_paste_access(code).can_read

                expired = session.scalar(sa.select(Paste).where(Paste.slug == "legacy-expired"))
                assert expired is not None
                assert is_paste_expired(expired)
                assert not get_paste_access(expired).can_read
                assert expired.expire_at is not None

                burn = session.scalar(sa.select(Paste).where(Paste.slug == "legacy-burn"))
                assert burn is not None
                assert burn.expire_after_views == 1
                assert burn.view_count == 0
                assert not is_paste_expired(burn)

                encrypted = session.scalar(sa.select(Paste).where(Paste.slug == "legacy-encrypted"))
                assert encrypted is not None
                assert encrypted.is_encrypted is True
                assert encrypted.content == "base64-ciphertext-АБВ-=="
        finally:
            engine.dispose()

        upgrade_database(url, "head")
        engine = create_engine(url)
        try:
            verify_migrated_data(engine)
            _assert_schema_matches_models(url)
        finally:
            engine.dispose()


def test_legacy_upgrade_accepts_new_rows_and_defaults():
    with temporary_database_url() as url:
        engine = create_engine(url)
        try:
            create_legacy_schema(engine)
            seed_legacy_data(engine)
        finally:
            engine.dispose()

        upgrade_database(url, "head")
        engine = create_engine(url)
        try:
            pastes = target_metadata.tables["pastes"]
            with engine.begin() as connection:
                connection.execute(
                    pastes.insert().values(
                        slug="post-upgrade-row",
                        title="Post upgrade",
                        tags_json="[]",
                        content="created after migration",
                        syntax="text",
                        view_mode="code",
                        edit_key="edit-key-new",
                        view_count=0,
                    )
                )
                row = connection.execute(
                    sa.select(pastes).where(pastes.c.slug == "post-upgrade-row")
                ).one()
            assert row.id > 16
            assert row.visibility == "unlisted"
            assert bool(row.is_encrypted) is False
            assert bool(row.is_url) is False
            assert isinstance(row.created_at, datetime)
        finally:
            engine.dispose()


def test_legacy_stamped_baseline_upgrades_to_head():
    with temporary_database_url() as url:
        engine = create_engine(url)
        try:
            create_legacy_schema(engine)
            seed_legacy_data(engine)
        finally:
            engine.dispose()

        stamp_database(url, BASELINE_REVISION)
        assert current_revision(url) == BASELINE_REVISION
        upgrade_database(url, "head")
        assert current_revision(url) == HEAD_REVISION
        engine = create_engine(url)
        try:
            verify_migrated_data(engine)
            _assert_schema_matches_models(url)
        finally:
            engine.dispose()


def test_minimal_legacy_schema_upgrade_adds_missing_columns_and_tables():
    with temporary_database_url() as url:
        engine = create_engine(url)
        try:
            _create_minimal_legacy_schema(engine)
        finally:
            engine.dispose()

        upgrade_database(url, "head")
        assert current_revision(url) == HEAD_REVISION

        engine = create_engine(url)
        try:
            inspector = inspect(engine)
            assert {
                "users",
                "pastes",
                "paste_links",
                "stickers",
                "paste_collaborators",
                "paste_revisions",
                "bookmarks",
                "notes",
            } <= set(inspector.get_table_names())
            paste_columns = {column["name"] for column in inspector.get_columns("pastes")}
            assert {"visibility", "is_encrypted", "tags_json", "expire_at", "owner_id"} <= paste_columns
            user_columns = {column["name"] for column in inspector.get_columns("users")}
            assert {"session_version", "session_epoch", "preferred_language"} <= user_columns
            with engine.connect() as connection:
                paste_row = connection.execute(
                    sa.text(
                        "SELECT slug, content, edit_key, visibility, is_encrypted, tags_json "
                        "FROM pastes WHERE slug = 'legacy-slug'"
                    )
                ).one()
                assert paste_row.slug == "legacy-slug"
                assert paste_row.content == "legacy secret"
                assert paste_row.edit_key == "legacy-key"
                assert paste_row.visibility == "unlisted"
                assert bool(paste_row.is_encrypted) is False
                assert paste_row.tags_json == "[]"
                user_row = connection.execute(
                    sa.text(
                        "SELECT username, session_version, session_epoch, preferred_language, "
                        "theme_preference, pygments_theme FROM users WHERE username = 'legacy'"
                    )
                ).one()
                assert user_row.session_version == 0
                assert isinstance(user_row.session_epoch, str) and len(user_row.session_epoch) == 32
                assert user_row.preferred_language == "en"
                assert user_row.theme_preference == "dark"
                assert user_row.pygments_theme == "rivulet"
            _assert_schema_matches_models(url)
        finally:
            engine.dispose()

        upgrade_database(url, "head")
        engine = create_engine(url)
        try:
            with engine.connect() as connection:
                count = connection.execute(
                    sa.text("SELECT COUNT(*) FROM pastes WHERE slug = 'legacy-slug'")
                ).scalar_one()
                assert count == 1
        finally:
            engine.dispose()


def test_downgrade_baseline_and_upgrade_again():
    with temporary_database_url() as url:
        upgrade_database(url, "head")
        downgrade_database(url, BASELINE_REVISION)
        assert current_revision(url) == BASELINE_REVISION

        engine = create_engine(url)
        try:
            inspector = inspect(engine)
            assert "visibility" not in {column["name"] for column in inspector.get_columns("pastes")}
            assert "session_version" not in {column["name"] for column in inspector.get_columns("users")}
            assert "session_epoch" not in {column["name"] for column in inspector.get_columns("users")}
        finally:
            engine.dispose()

        upgrade_database(url, "head")
        assert current_revision(url) == HEAD_REVISION
        _assert_schema_matches_models(url)
