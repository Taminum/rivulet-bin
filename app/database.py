from __future__ import annotations

import secrets

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()

engine_kwargs: dict[str, object] = {
    "pool_pre_ping": True,
}
_is_sqlite = settings.database_url.startswith("sqlite")
if _is_sqlite:
    engine_kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}

engine = create_engine(settings.database_url, **engine_kwargs)

if _is_sqlite:

    @event.listens_for(engine, "connect")
    def _configure_sqlite_connection(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=15000")
        finally:
            cursor.close()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def init_database() -> None:
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)
    _ensure_runtime_schema()


def get_session():
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def _ensure_runtime_schema() -> None:
    inspector = inspect(engine)
    user_columns = {column["name"] for column in inspector.get_columns("users")} if inspector.has_table("users") else set()
    if not inspector.has_table("pastes"):
        with engine.begin() as connection:
            if "preferred_language" not in user_columns:
                connection.execute(text("ALTER TABLE users ADD COLUMN preferred_language TEXT DEFAULT 'en'"))
            if "theme_preference" not in user_columns:
                connection.execute(text("ALTER TABLE users ADD COLUMN theme_preference TEXT DEFAULT 'dark'"))
            if "session_version" not in user_columns:
                connection.execute(text("ALTER TABLE users ADD COLUMN session_version INTEGER DEFAULT 0"))
            if "session_epoch" not in user_columns:
                connection.execute(text("ALTER TABLE users ADD COLUMN session_epoch VARCHAR(64)"))
            connection.execute(text("UPDATE users SET preferred_language = 'en' WHERE preferred_language IS NULL"))
            connection.execute(text("UPDATE users SET theme_preference = 'dark' WHERE theme_preference IS NULL"))
            connection.execute(text("UPDATE users SET session_version = 0 WHERE session_version IS NULL"))
            _backfill_session_epochs(connection)
        return

    paste_columns = {column["name"] for column in inspector.get_columns("pastes")}
    with engine.begin() as connection:
        if "preferred_language" not in user_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN preferred_language TEXT DEFAULT 'en'"))
        if "theme_preference" not in user_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN theme_preference TEXT DEFAULT 'dark'"))
        if "pygments_theme" not in user_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN pygments_theme TEXT DEFAULT 'rivulet'"))
        if "session_version" not in user_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN session_version INTEGER DEFAULT 0"))
        if "session_epoch" not in user_columns:
            connection.execute(text("ALTER TABLE users ADD COLUMN session_epoch VARCHAR(64)"))
        connection.execute(text("UPDATE users SET preferred_language = 'en' WHERE preferred_language IS NULL"))
        connection.execute(text("UPDATE users SET theme_preference = 'dark' WHERE theme_preference IS NULL"))
        connection.execute(text("UPDATE users SET pygments_theme = 'rivulet' WHERE pygments_theme IS NULL"))
        connection.execute(text("UPDATE users SET session_version = 0 WHERE session_version IS NULL"))
        _backfill_session_epochs(connection)
        if "tags_json" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN tags_json TEXT DEFAULT '[]'"))
        if "owner_id" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN owner_id INTEGER"))
        if "creator_id" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN creator_id INTEGER"))
        if "last_editor_id" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN last_editor_id INTEGER"))
        if "expire_at" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN expire_at TIMESTAMP"))
        if "expire_after_views" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN expire_after_views INTEGER"))
        if "is_encrypted" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN is_encrypted BOOLEAN DEFAULT FALSE"))
        connection.execute(text("UPDATE pastes SET is_encrypted = FALSE WHERE is_encrypted IS NULL"))
        if "visibility" not in paste_columns:
            connection.execute(text("ALTER TABLE pastes ADD COLUMN visibility VARCHAR(16) DEFAULT 'unlisted'"))
        connection.execute(
            text(
                "UPDATE pastes SET visibility = 'unlisted' "
                "WHERE visibility IS NULL OR visibility NOT IN ('unlisted', 'public', 'private')"
            )
        )
        connection.execute(text("UPDATE pastes SET tags_json = '[]' WHERE tags_json IS NULL"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_pastes_owner_id ON pastes (owner_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_pastes_creator_id ON pastes (creator_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_pastes_last_editor_id ON pastes (last_editor_id)"))
        connection.execute(text("CREATE INDEX IF NOT EXISTS ix_pastes_visibility ON pastes (visibility)"))
        connection.execute(
            text(
                "UPDATE pastes "
                "SET creator_id = owner_id "
                "WHERE creator_id IS NULL AND owner_id IS NOT NULL"
            )
        )
        connection.execute(
            text(
                "UPDATE pastes "
                "SET last_editor_id = owner_id "
                "WHERE last_editor_id IS NULL AND owner_id IS NOT NULL"
            )
        )


def _backfill_session_epochs(connection) -> None:
    rows = connection.execute(
        text("SELECT id FROM users WHERE session_epoch IS NULL OR session_epoch = ''")
    ).fetchall()
    for row in rows:
        connection.execute(
            text("UPDATE users SET session_epoch = :epoch WHERE id = :user_id"),
            {"epoch": secrets.token_hex(16), "user_id": row[0]},
        )
