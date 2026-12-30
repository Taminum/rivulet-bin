"""Frozen f2acec5 legacy schema and synthetic data for migration tests."""

from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    false,
    func,
)

from migrations.schema import metadata as target_metadata

HEAD_REVISION = "0002_revitalization_schema"
BASELINE_REVISION = "0001_baseline"

legacy_metadata = MetaData()

legacy_users = Table(
    "users",
    legacy_metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(32), nullable=False, unique=True, index=True),
    Column("password_hash", String(255), nullable=False),
    Column("preferred_language", String(5), nullable=False),
    Column("theme_preference", String(16), nullable=False),
    Column("pygments_theme", String(40), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

legacy_pastes = Table(
    "pastes",
    legacy_metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("slug", String(64), nullable=False, unique=True, index=True),
    Column("title", String(120), nullable=True),
    Column("tags_json", Text(), nullable=False),
    Column("content", Text(), nullable=False),
    Column("syntax", String(40), nullable=False),
    Column("view_mode", String(20), nullable=False),
    Column("is_url", Boolean(), nullable=False),
    Column("is_encrypted", Boolean(), nullable=False, server_default=false()),
    Column("edit_key", String(64), nullable=False, index=True),
    Column("view_count", Integer(), nullable=False),
    Column("last_viewed_at", DateTime(timezone=True), nullable=True),
    Column("expire_at", DateTime(timezone=False), nullable=True),
    Column("expire_after_views", Integer(), nullable=True),
    Column("owner_id", Integer(), ForeignKey("users.id"), nullable=True, index=True),
    Column("creator_id", Integer(), ForeignKey("users.id"), nullable=True, index=True),
    Column("last_editor_id", Integer(), ForeignKey("users.id"), nullable=True, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

for _name in (
    "paste_links",
    "stickers",
    "paste_collaborators",
    "paste_revisions",
    "bookmarks",
    "notes",
):
    target_metadata.tables[_name].to_metadata(legacy_metadata)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)


LEGACY_DATA: dict[str, list[dict[str, object]]] = {
    "users": [
        {
            "id": 1,
            "username": "alice",
            "password_hash": "pbkdf2_sha256$200000$saltA$hashA",
            "preferred_language": "ru",
            "theme_preference": "light",
            "pygments_theme": "monokai",
            "created_at": _utc(2025, 1, 2, 3, 4, 5),
        },
        {
            "id": 2,
            "username": "bob",
            "password_hash": "pbkdf2_sha256$200000$saltB$hashB",
            "preferred_language": "en",
            "theme_preference": "dark",
            "pygments_theme": "rivulet",
            "created_at": _utc(2025, 1, 5, 6, 7, 8),
        },
    ],
    "pastes": [
        {
            "id": 10,
            "slug": "legacy-code",
            "title": "Legacy Code",
            "tags_json": '["python","legacy"]',
            "content": "print('привет')\n# markdown [[legacy-md]]",
            "syntax": "python",
            "view_mode": "code",
            "is_url": False,
            "is_encrypted": False,
            "edit_key": "edit-key-code-10",
            "view_count": 7,
            "last_viewed_at": _utc(2025, 2, 1, 10, 0, 0),
            "expire_at": datetime(2030, 1, 2, 3, 4, 5),
            "expire_after_views": None,
            "owner_id": 1,
            "creator_id": 1,
            "last_editor_id": 2,
            "created_at": _utc(2025, 1, 3, 4, 5, 6),
            "updated_at": _utc(2025, 1, 4, 5, 6, 7),
        },
        {
            "id": 11,
            "slug": "legacy-md",
            "title": "Legacy Markdown",
            "tags_json": '["docs"]',
            "content": "# Heading\n\nSome **markdown** with wiki link [[legacy-code]] and checklist\n- [ ] task",
            "syntax": "markdown",
            "view_mode": "markdown",
            "is_url": False,
            "is_encrypted": False,
            "edit_key": "edit-key-md-11",
            "view_count": 3,
            "last_viewed_at": None,
            "expire_at": None,
            "expire_after_views": None,
            "owner_id": 2,
            "creator_id": 2,
            "last_editor_id": 2,
            "created_at": _utc(2025, 1, 6, 7, 8, 9),
            "updated_at": _utc(2025, 1, 6, 7, 8, 9),
        },
        {
            "id": 12,
            "slug": "legacy-encrypted",
            "title": "Encrypted note",
            "tags_json": "[]",
            "content": "base64-ciphertext-АБВ-==",
            "syntax": "text",
            "view_mode": "code",
            "is_url": False,
            "is_encrypted": True,
            "edit_key": "edit-key-enc-12",
            "view_count": 1,
            "last_viewed_at": _utc(2025, 2, 2, 11, 0, 0),
            "expire_at": None,
            "expire_after_views": None,
            "owner_id": 1,
            "creator_id": 1,
            "last_editor_id": 1,
            "created_at": _utc(2025, 1, 7, 8, 9, 10),
            "updated_at": _utc(2025, 1, 7, 8, 9, 10),
        },
        {
            "id": 13,
            "slug": "legacy-expired",
            "title": "Expired",
            "tags_json": "[]",
            "content": "expired content",
            "syntax": "text",
            "view_mode": "code",
            "is_url": False,
            "is_encrypted": False,
            "edit_key": "edit-key-exp-13",
            "view_count": 2,
            "last_viewed_at": None,
            "expire_at": datetime(2020, 1, 1, 0, 0, 0),
            "expire_after_views": None,
            "owner_id": 1,
            "creator_id": 1,
            "last_editor_id": 1,
            "created_at": _utc(2025, 1, 8, 9, 10, 11),
            "updated_at": _utc(2025, 1, 8, 9, 10, 11),
        },
        {
            "id": 14,
            "slug": "legacy-burn",
            "title": "Burn",
            "tags_json": "[]",
            "content": "burn content",
            "syntax": "text",
            "view_mode": "code",
            "is_url": False,
            "is_encrypted": False,
            "edit_key": "edit-key-burn-14",
            "view_count": 0,
            "last_viewed_at": None,
            "expire_at": None,
            "expire_after_views": 1,
            "owner_id": None,
            "creator_id": None,
            "last_editor_id": None,
            "created_at": _utc(2025, 1, 9, 10, 11, 12),
            "updated_at": _utc(2025, 1, 9, 10, 11, 12),
        },
        {
            "id": 15,
            "slug": "legacy-link",
            "title": "Short link",
            "tags_json": "[]",
            "content": "https://example.com/path?q=1",
            "syntax": "text",
            "view_mode": "link",
            "is_url": True,
            "is_encrypted": False,
            "edit_key": "edit-key-link-15",
            "view_count": 5,
            "last_viewed_at": None,
            "expire_at": None,
            "expire_after_views": None,
            "owner_id": 2,
            "creator_id": 2,
            "last_editor_id": 2,
            "created_at": _utc(2025, 1, 10, 11, 12, 13),
            "updated_at": _utc(2025, 1, 10, 11, 12, 13),
        },
        {
            "id": 16,
            "slug": "legacy-anon",
            "title": None,
            "tags_json": "[]",
            "content": "anonymous legacy content",
            "syntax": "text",
            "view_mode": "code",
            "is_url": False,
            "is_encrypted": False,
            "edit_key": "edit-key-anon-16",
            "view_count": 0,
            "last_viewed_at": None,
            "expire_at": None,
            "expire_after_views": None,
            "owner_id": None,
            "creator_id": None,
            "last_editor_id": None,
            "created_at": _utc(2025, 1, 11, 12, 13, 14),
            "updated_at": _utc(2025, 1, 11, 12, 13, 14),
        },
    ],
    "paste_collaborators": [
        {"id": 1, "paste_id": 10, "user_id": 2, "joined_at": _utc(2025, 1, 3, 5, 0, 0)},
        {"id": 2, "paste_id": 11, "user_id": 1, "joined_at": _utc(2025, 1, 6, 8, 0, 0)},
    ],
    "paste_revisions": [
        {
            "id": 1,
            "paste_id": 10,
            "revision_number": 1,
            "event": "created",
            "title": "Legacy Code",
            "content": "print('привет')",
            "syntax": "python",
            "view_mode": "code",
            "editor_id": 1,
            "created_at": _utc(2025, 1, 3, 4, 5, 6),
        },
        {
            "id": 2,
            "paste_id": 10,
            "revision_number": 2,
            "event": "saved",
            "title": "Legacy Code",
            "content": "print('привет')\n# markdown [[legacy-md]]",
            "syntax": "python",
            "view_mode": "code",
            "editor_id": 2,
            "created_at": _utc(2025, 1, 4, 5, 6, 7),
        },
        {
            "id": 3,
            "paste_id": 11,
            "revision_number": 1,
            "event": "created",
            "title": "Legacy Markdown",
            "content": "# Heading\n\nSome **markdown** with wiki link [[legacy-code]] and checklist\n- [ ] task",
            "syntax": "markdown",
            "view_mode": "markdown",
            "editor_id": 2,
            "created_at": _utc(2025, 1, 6, 7, 8, 9),
        },
        {
            "id": 4,
            "paste_id": 12,
            "revision_number": 1,
            "event": "created",
            "title": "Encrypted note",
            "content": "base64-ciphertext-АБВ-==",
            "syntax": "text",
            "view_mode": "code",
            "editor_id": 1,
            "created_at": _utc(2025, 1, 7, 8, 9, 10),
        },
    ],
    "paste_links": [
        {"id": 1, "source_paste_id": 10, "target_slug": "legacy-md", "created_at": _utc(2025, 1, 3, 4, 5, 6)},
        {"id": 2, "source_paste_id": 11, "target_slug": "legacy-code", "created_at": _utc(2025, 1, 6, 7, 8, 9)},
    ],
    "stickers": [
        {"id": 1, "paste_id": 10, "text": "note on code", "created_at": _utc(2025, 1, 3, 4, 10, 0)},
        {"id": 2, "paste_id": 11, "text": "note on md", "created_at": _utc(2025, 1, 6, 7, 10, 0)},
    ],
    "bookmarks": [
        {
            "id": 1,
            "user_id": 1,
            "title": "Docs",
            "url": "https://docs.example.com",
            "description": "desc",
            "tags_json": '["ref"]',
            "created_at": _utc(2025, 1, 12, 13, 14, 15),
            "updated_at": _utc(2025, 1, 12, 13, 14, 15),
        },
        {
            "id": 2,
            "user_id": 2,
            "title": None,
            "url": "https://example.org",
            "description": None,
            "tags_json": "[]",
            "created_at": _utc(2025, 1, 13, 14, 15, 16),
            "updated_at": _utc(2025, 1, 13, 14, 15, 16),
        },
    ],
    "notes": [
        {
            "id": 1,
            "user_id": 1,
            "title": "Private",
            "content": "secret note\n- [ ] todo",
            "tags_json": '["n"]',
            "created_at": _utc(2025, 1, 14, 15, 16, 17),
            "updated_at": _utc(2025, 1, 14, 15, 16, 17),
        },
        {
            "id": 2,
            "user_id": 2,
            "title": None,
            "content": "bob note",
            "tags_json": "[]",
            "created_at": _utc(2025, 1, 15, 16, 17, 18),
            "updated_at": _utc(2025, 1, 15, 16, 17, 18),
        },
    ],
}


def create_legacy_schema(engine) -> None:
    legacy_metadata.create_all(engine)


def seed_legacy_data(engine) -> None:
    with engine.begin() as connection:
        for table_name in (
            "users",
            "pastes",
            "paste_collaborators",
            "paste_revisions",
            "paste_links",
            "stickers",
            "bookmarks",
            "notes",
        ):
            table = legacy_metadata.tables[table_name]
            connection.execute(table.insert(), LEGACY_DATA[table_name])


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _assert_value_equal(actual: object, expected: object, label: str) -> None:
    if isinstance(expected, datetime):
        assert isinstance(actual, datetime), f"{label}: expected datetime, got {actual!r}"
        assert _as_utc(actual) == _as_utc(expected), f"{label}: {actual!r} != {expected!r}"
        return
    if isinstance(expected, bool):
        assert isinstance(actual, (bool, int)) and bool(actual) is expected, (
            f"{label}: expected {expected!r}, got {actual!r}"
        )
        return
    assert actual == expected, f"{label}: {actual!r} != {expected!r}"


def _fetch_rows(connection, table: Table) -> list[dict[str, object]]:
    statement = sa.select(table).order_by(table.c.id)
    return [dict(row._mapping) for row in connection.execute(statement)]


def _assert_legacy_rows(engine, metadata: MetaData, *, expect_new_columns: bool) -> None:
    with engine.connect() as connection:
        for table_name, expected_rows in LEGACY_DATA.items():
            table = metadata.tables[table_name]
            actual_rows = _fetch_rows(connection, table)
            assert len(actual_rows) == len(expected_rows), table_name
            by_id = {row["id"]: row for row in actual_rows}
            for expected in expected_rows:
                actual = by_id[expected["id"]]
                for key, expected_value in expected.items():
                    _assert_value_equal(actual[key], expected_value, f"{table_name}[{expected['id']}].{key}")
        if expect_new_columns:
            pastes = metadata.tables["pastes"]
            for row in _fetch_rows(connection, pastes):
                assert row["visibility"] == "unlisted", row
            users = metadata.tables["users"]
            epochs = set()
            for row in _fetch_rows(connection, users):
                assert row["session_version"] == 0, row
                assert isinstance(row["session_epoch"], str) and len(row["session_epoch"]) == 32, row
                epochs.add(row["session_epoch"])
            assert len(epochs) == len(LEGACY_DATA["users"])


def verify_legacy_restored(engine) -> None:
    _assert_legacy_rows(engine, legacy_metadata, expect_new_columns=False)
    inspector = sa.inspect(engine)
    assert "alembic_version" not in inspector.get_table_names()
    assert "visibility" not in {column["name"] for column in inspector.get_columns("pastes")}
    assert "session_version" not in {column["name"] for column in inspector.get_columns("users")}


def verify_migrated_data(engine, *, expect_new_columns: bool = True) -> None:
    _assert_legacy_rows(engine, target_metadata, expect_new_columns=expect_new_columns)
    inspector = sa.inspect(engine)
    with engine.connect() as connection:
        version = connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
        assert version == HEAD_REVISION

    for table in target_metadata.sorted_tables:
        columns = {column["name"]: column for column in inspector.get_columns(table.name)}
        assert set(columns) == {column.name for column in table.columns}, table.name
        for column in table.columns:
            info = columns[column.name]
            if column.nullable is False:
                assert not info["nullable"], f"{table.name}.{column.name} should be NOT NULL"
            if isinstance(column.type, sa.Boolean):
                assert isinstance(info["type"], sa.Boolean), f"{table.name}.{column.name}: {info['type']!r}"
            if engine.dialect.name == "postgresql" and isinstance(column.type, sa.DateTime):
                assert getattr(info["type"], "timezone", False) is True, (
                    f"{table.name}.{column.name} should be TIMESTAMPTZ, got {info['type']!r}"
                )
            if column.server_default is not None:
                assert info["default"] is not None, f"{table.name}.{column.name} lost server default"
        existing_indexes = {index["name"] for index in inspector.get_indexes(table.name)}
        expected_indexes = {index.name for index in table.indexes}
        assert expected_indexes <= existing_indexes, (
            f"{table.name}: missing indexes {sorted(expected_indexes - existing_indexes)}"
        )

    with engine.connect() as connection:
        pastes = target_metadata.tables["pastes"]
        defaults = {column["name"]: column for column in inspector.get_columns("pastes")}
        assert defaults["is_encrypted"]["default"] is not None
        assert defaults["is_url"]["default"] is not None
        assert defaults["visibility"]["default"] is not None
        if engine.dialect.name == "postgresql":
            assert "false" in str(defaults["is_encrypted"]["default"]).lower()
            assert "false" in str(defaults["is_url"]["default"]).lower()
        else:
            assert str(defaults["is_encrypted"]["default"]).strip() in {"0", "false", "FALSE"}
        assert connection.execute(sa.select(sa.func.count()).select_from(pastes)).scalar_one() == len(
            LEGACY_DATA["pastes"]
        )
