"""Frozen target schema for the e1ac0da baseline revision.

The baseline migration must stay stable even if app.models changes later;
new changes belong in new Alembic revisions.
"""

from __future__ import annotations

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
    UniqueConstraint,
    false,
    func,
)

metadata = MetaData()

users = Table(
    "users",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("username", String(32), nullable=False, unique=True, index=True),
    Column("password_hash", String(255), nullable=False),
    Column("session_version", Integer, nullable=False, server_default="0"),
    Column("session_epoch", String(64), nullable=False),
    Column("preferred_language", String(5), nullable=False),
    Column("theme_preference", String(16), nullable=False),
    Column("pygments_theme", String(40), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

pastes = Table(
    "pastes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("slug", String(64), nullable=False, unique=True, index=True),
    Column("title", String(120), nullable=True),
    Column("tags_json", Text(), nullable=False),
    Column("content", Text(), nullable=False),
    Column("syntax", String(40), nullable=False),
    Column("view_mode", String(20), nullable=False),
    Column("is_url", Boolean(), nullable=False, server_default=false()),
    Column("is_encrypted", Boolean(), nullable=False, server_default=false()),
    Column("visibility", String(16), nullable=False, server_default="unlisted", index=True),
    Column("edit_key", String(64), nullable=False, index=True),
    Column("view_count", Integer(), nullable=False),
    Column("last_viewed_at", DateTime(timezone=True), nullable=True),
    Column("expire_at", DateTime(timezone=True), nullable=True),
    Column("expire_after_views", Integer(), nullable=True),
    Column("owner_id", Integer(), ForeignKey("users.id"), nullable=True, index=True),
    Column("creator_id", Integer(), ForeignKey("users.id"), nullable=True, index=True),
    Column("last_editor_id", Integer(), ForeignKey("users.id"), nullable=True, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

paste_links = Table(
    "paste_links",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("source_paste_id", Integer(), ForeignKey("pastes.id"), nullable=False, index=True),
    Column("target_slug", String(64), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("source_paste_id", "target_slug", name="uq_paste_links_source_target"),
)

stickers = Table(
    "stickers",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("paste_id", Integer(), ForeignKey("pastes.id"), nullable=False, index=True),
    Column("text", Text(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

paste_collaborators = Table(
    "paste_collaborators",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("paste_id", Integer(), ForeignKey("pastes.id"), nullable=False, index=True),
    Column("user_id", Integer(), ForeignKey("users.id"), nullable=False, index=True),
    Column("joined_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint("paste_id", "user_id", name="uq_paste_collaborators_paste_user"),
)

paste_revisions = Table(
    "paste_revisions",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("paste_id", Integer(), ForeignKey("pastes.id"), nullable=False, index=True),
    Column("revision_number", Integer(), nullable=False, index=True),
    Column("event", String(24), nullable=False),
    Column("title", String(120), nullable=True),
    Column("content", Text(), nullable=False),
    Column("syntax", String(40), nullable=False),
    Column("view_mode", String(20), nullable=False),
    Column("editor_id", Integer(), ForeignKey("users.id"), nullable=True, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    UniqueConstraint(
        "paste_id",
        "revision_number",
        name="uq_paste_revisions_paste_revision_number",
    ),
)

bookmarks = Table(
    "bookmarks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer(), ForeignKey("users.id"), nullable=False, index=True),
    Column("title", String(120), nullable=True),
    Column("url", String(2048), nullable=False),
    Column("description", Text(), nullable=True),
    Column("tags_json", Text(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)

notes = Table(
    "notes",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("user_id", Integer(), ForeignKey("users.id"), nullable=False, index=True),
    Column("title", String(120), nullable=True),
    Column("content", Text(), nullable=False),
    Column("tags_json", Text(), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    Column("updated_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
