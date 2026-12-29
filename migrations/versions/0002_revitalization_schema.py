"""Upgrade legacy pre-Alembic schemas to the e1ac0da baseline.

Supports the f2acec5 schema (visibility, session_version/session_epoch and
boolean/timestamp defaults missing) as well as older installations that were
previously patched by the handwritten runtime DDL. Existing rows and IDs are
preserved; the upgrade is safe to run on both SQLite and PostgreSQL.
"""

from __future__ import annotations

import secrets

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import sqlite as sqlite_dialect

from migrations.schema import metadata as target_metadata

revision = "0002_revitalization_schema"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


TEXT_FALLBACKS: dict[tuple[str, str], str] = {
    ("users", "username"): "",
    ("users", "password_hash"): "",
    ("users", "preferred_language"): "en",
    ("users", "theme_preference"): "dark",
    ("users", "pygments_theme"): "rivulet",
    ("pastes", "slug"): "",
    ("pastes", "tags_json"): "[]",
    ("pastes", "content"): "",
    ("pastes", "syntax"): "auto",
    ("pastes", "view_mode"): "code",
    ("pastes", "edit_key"): "",
    ("paste_links", "target_slug"): "",
    ("stickers", "text"): "",
    ("paste_revisions", "event"): "saved",
    ("paste_revisions", "content"): "",
    ("paste_revisions", "syntax"): "auto",
    ("paste_revisions", "view_mode"): "code",
    ("bookmarks", "url"): "",
    ("bookmarks", "tags_json"): "[]",
    ("notes", "content"): "",
    ("notes", "tags_json"): "[]",
}

INT_FALLBACKS: dict[tuple[str, str], int] = {
    ("users", "session_version"): 0,
    ("pastes", "view_count"): 0,
    ("paste_revisions", "revision_number"): 1,
}

BOOL_FALLBACKS: dict[tuple[str, str], bool] = {
    ("pastes", "is_url"): False,
    ("pastes", "is_encrypted"): False,
}


def _normalized_type(value: str) -> str:
    return " ".join(value.upper().split())


def _normalize_default(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    while cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned = cleaned[1:-1].strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {"'", '"'}:
        cleaned = cleaned[1:-1]
    return cleaned.lower()


def _target_default_sql(column: sa.Column, dialect) -> str | None:
    if column.server_default is None:
        return None
    arg = column.server_default.arg
    if isinstance(arg, str):
        return arg
    if hasattr(arg, "compile"):
        return str(arg.compile(dialect=dialect, compile_kwargs={"literal_binds": True}))
    return str(arg)


def _sqlite_table_needs_rebuild(bind, table: sa.Table) -> bool:
    inspector = sa.inspect(bind)
    existing = {column["name"]: column for column in inspector.get_columns(table.name)}
    target_names = [column.name for column in table.columns]
    if any(name not in existing for name in target_names):
        return True
    unexpected = set(existing) - set(target_names)
    if unexpected:
        raise RuntimeError(
            f"Unsupported legacy schema: unexpected columns in {table.name}: {sorted(unexpected)}"
        )
    dialect = sqlite_dialect.dialect()
    for column in table.columns:
        info = existing[column.name]
        if bool(info["nullable"]) != bool(column.nullable):
            return True
        if _normalized_type(str(column.type.compile(dialect=dialect))) != _normalized_type(str(info["type"])):
            return True
        target_default = column.server_default is not None
        existing_default = info.get("default")
        if target_default != (existing_default is not None):
            return True
        if target_default and existing_default is not None:
            if _normalize_default(str(existing_default)) != _normalize_default(
                _target_default_sql(column, dialect)
            ):
                return True
    return False


def _sqlite_copy_expression(table: sa.Table, column: sa.Column, old_table: sa.Table) -> sa.ColumnElement:
    key = (table.name, column.name)
    old_column = old_table.c.get(column.name)
    if old_column is not None:
        if column.name == "visibility":
            return sa.case(
                (old_column.in_(("unlisted", "public", "private")), old_column),
                else_="unlisted",
            ).label(column.name)
        if column.name == "session_epoch":
            return sa.func.coalesce(sa.func.nullif(old_column, ""), "").label(column.name)
        if column.name == "session_version":
            return sa.func.coalesce(old_column, 0).label(column.name)
        if column.nullable is False:
            if isinstance(column.type, sa.Boolean):
                return sa.func.coalesce(old_column, sa.false()).label(column.name)
            if isinstance(column.type, sa.Integer):
                return sa.func.coalesce(old_column, 0).label(column.name)
            if isinstance(column.type, sa.DateTime):
                return sa.func.coalesce(old_column, sa.func.now()).label(column.name)
            if isinstance(column.type, (sa.String, sa.Text)):
                return sa.func.coalesce(old_column, TEXT_FALLBACKS.get(key, "")).label(column.name)
        return old_column.label(column.name)

    if column.name == "session_epoch":
        return sa.literal("").label(column.name)
    if column.name == "visibility":
        return sa.literal("unlisted").label(column.name)
    if key in TEXT_FALLBACKS:
        return sa.literal(TEXT_FALLBACKS[key]).label(column.name)
    if key in INT_FALLBACKS:
        return sa.literal(INT_FALLBACKS[key]).label(column.name)
    if key in BOOL_FALLBACKS:
        return sa.literal(BOOL_FALLBACKS[key]).label(column.name)
    if column.nullable:
        return sa.null().label(column.name)
    if isinstance(column.type, sa.Boolean):
        return sa.literal(False).label(column.name)
    if isinstance(column.type, sa.Integer):
        return sa.literal(0).label(column.name)
    if isinstance(column.type, sa.DateTime):
        return sa.func.now().label(column.name)
    if isinstance(column.type, (sa.String, sa.Text)):
        return sa.literal("").label(column.name)
    return sa.null().label(column.name)


def _sqlite_rebuild_table(bind, table: sa.Table) -> None:
    temp_name = f"_alembic_new_{table.name}"
    original_name = table.name
    old_table = sa.Table(original_name, sa.MetaData(), autoload_with=bind)
    bind.execute(sa.text(f'DROP TABLE IF EXISTS "{temp_name}"'))

    try:
        table.name = temp_name
        bind.execute(sa.schema.CreateTable(table))
    finally:
        table.name = original_name

    columns = [column.name for column in table.columns]
    select_expressions = [
        _sqlite_copy_expression(table, column, old_table) for column in table.columns
    ]
    select_statement = sa.select(*select_expressions)
    try:
        table.name = temp_name
        bind.execute(table.insert().from_select(columns, select_statement))
    finally:
        table.name = original_name

    bind.execute(sa.text(f'DROP TABLE "{original_name}"'))
    bind.execute(sa.text(f'ALTER TABLE "{temp_name}" RENAME TO "{original_name}"'))

    for index in sorted(table.indexes, key=lambda item: item.name or ""):
        bind.execute(sa.schema.CreateIndex(index))


def _pg_add_missing_column(table: sa.Table, column: sa.Column) -> None:
    add_nullable = (not column.nullable) and column.server_default is None
    copy = sa.Column(
        column.name,
        column.type,
        nullable=True if add_nullable else column.nullable,
        server_default=column.server_default.arg if column.server_default is not None else None,
    )
    op.add_column(table.name, copy)
    for foreign_key in column.foreign_keys:
        op.create_foreign_key(
            None,
            table.name,
            foreign_key.column.table.name,
            [column.name],
            [foreign_key.column.name],
        )


def _pg_normalize_types(bind) -> None:
    inspector = sa.inspect(bind)
    for table in target_metadata.sorted_tables:
        existing_columns = {column["name"]: column for column in inspector.get_columns(table.name)}
        for column in table.columns:
            info = existing_columns[column.name]
            existing_type = info["type"]
            target_type = column.type
            if isinstance(target_type, sa.DateTime) and isinstance(existing_type, sa.DateTime):
                if not getattr(existing_type, "timezone", False):
                    op.alter_column(
                        table.name,
                        column.name,
                        type_=sa.DateTime(timezone=True),
                        existing_type=existing_type,
                        postgresql_using=f'"{column.name}" AT TIME ZONE \'UTC\'',
                    )
            elif isinstance(target_type, sa.Boolean) and not isinstance(existing_type, sa.Boolean):
                op.alter_column(
                    table.name,
                    column.name,
                    type_=sa.Boolean(),
                    existing_type=existing_type,
                    postgresql_using=f'"{column.name}" <> 0',
                )
            elif (
                isinstance(target_type, sa.String)
                and target_type.length
                and isinstance(existing_type, sa.String)
                and existing_type.length != target_type.length
            ):
                op.alter_column(
                    table.name,
                    column.name,
                    type_=target_type,
                    existing_type=existing_type,
                    postgresql_using=f'"{column.name}"::varchar({target_type.length})',
                )


def _normalize_data(bind) -> None:
    users = target_metadata.tables["users"]
    pastes = target_metadata.tables["pastes"]
    paste_links = target_metadata.tables["paste_links"]
    stickers = target_metadata.tables["stickers"]
    paste_collaborators = target_metadata.tables["paste_collaborators"]
    paste_revisions = target_metadata.tables["paste_revisions"]
    bookmarks = target_metadata.tables["bookmarks"]
    notes = target_metadata.tables["notes"]

    bind.execute(
        sa.update(users)
        .where(users.c.session_version.is_(None))
        .values(session_version=0)
    )
    bind.execute(
        sa.update(users)
        .where(sa.or_(users.c.preferred_language.is_(None), users.c.preferred_language == ""))
        .values(preferred_language="en")
    )
    bind.execute(
        sa.update(users)
        .where(sa.or_(users.c.theme_preference.is_(None), users.c.theme_preference == ""))
        .values(theme_preference="dark")
    )
    bind.execute(
        sa.update(users)
        .where(sa.or_(users.c.pygments_theme.is_(None), users.c.pygments_theme == ""))
        .values(pygments_theme="rivulet")
    )

    bind.execute(
        sa.update(pastes)
        .where(
            sa.or_(
                pastes.c.visibility.is_(None),
                pastes.c.visibility.notin_(("unlisted", "public", "private")),
            )
        )
        .values(visibility="unlisted")
    )
    bind.execute(
        sa.update(pastes).where(pastes.c.is_encrypted.is_(None)).values(is_encrypted=False)
    )
    bind.execute(sa.update(pastes).where(pastes.c.is_url.is_(None)).values(is_url=False))
    bind.execute(sa.update(pastes).where(pastes.c.view_count.is_(None)).values(view_count=0))
    bind.execute(
        sa.update(pastes)
        .where(sa.or_(pastes.c.tags_json.is_(None), pastes.c.tags_json == ""))
        .values(tags_json="[]")
    )
    bind.execute(
        sa.update(pastes)
        .where(sa.or_(pastes.c.syntax.is_(None), pastes.c.syntax == ""))
        .values(syntax="auto")
    )
    bind.execute(
        sa.update(pastes)
        .where(sa.or_(pastes.c.view_mode.is_(None), pastes.c.view_mode == ""))
        .values(view_mode="code")
    )
    bind.execute(
        sa.update(pastes)
        .where(sa.and_(pastes.c.creator_id.is_(None), pastes.c.owner_id.is_not(None)))
        .values(creator_id=pastes.c.owner_id)
    )
    bind.execute(
        sa.update(pastes)
        .where(sa.and_(pastes.c.last_editor_id.is_(None), pastes.c.owner_id.is_not(None)))
        .values(last_editor_id=pastes.c.owner_id)
    )

    for table in target_metadata.sorted_tables:
        for column in table.columns:
            if isinstance(column.type, sa.DateTime) and column.nullable is False:
                bind.execute(
                    sa.update(table).where(column.is_(None)).values({column.name: sa.func.now()})
                )

    bind.execute(
        sa.update(paste_revisions)
        .where(sa.or_(paste_revisions.c.event.is_(None), paste_revisions.c.event == ""))
        .values(event="saved")
    )
    bind.execute(
        sa.update(paste_revisions)
        .where(sa.or_(paste_revisions.c.syntax.is_(None), paste_revisions.c.syntax == ""))
        .values(syntax="auto")
    )
    bind.execute(
        sa.update(paste_revisions)
        .where(sa.or_(paste_revisions.c.view_mode.is_(None), paste_revisions.c.view_mode == ""))
        .values(view_mode="code")
    )
    bind.execute(
        sa.update(bookmarks)
        .where(sa.or_(bookmarks.c.tags_json.is_(None), bookmarks.c.tags_json == ""))
        .values(tags_json="[]")
    )
    bind.execute(
        sa.update(notes)
        .where(sa.or_(notes.c.tags_json.is_(None), notes.c.tags_json == ""))
        .values(tags_json="[]")
    )

    pending_epochs = bind.execute(
        sa.select(users.c.id).where(
            sa.or_(users.c.session_epoch.is_(None), users.c.session_epoch == "")
        )
    ).fetchall()
    for (user_id,) in pending_epochs:
        bind.execute(
            sa.update(users)
            .where(users.c.id == user_id)
            .values(session_epoch=secrets.token_hex(16))
        )


def _pg_normalize_constraints(bind) -> None:
    inspector = sa.inspect(bind)
    for table in target_metadata.sorted_tables:
        existing_columns = {column["name"]: column for column in inspector.get_columns(table.name)}
        for column in table.columns:
            info = existing_columns[column.name]
            existing_type = info["type"]
            if not column.primary_key:
                if column.server_default is not None:
                    op.alter_column(
                        table.name,
                        column.name,
                        server_default=column.server_default.arg,
                        existing_type=existing_type,
                    )
                else:
                    op.alter_column(
                        table.name,
                        column.name,
                        server_default=None,
                        existing_type=existing_type,
                    )
            if bool(info["nullable"]) != bool(column.nullable):
                op.alter_column(
                    table.name,
                    column.name,
                    nullable=bool(column.nullable),
                    existing_type=existing_type,
                )


def _pg_sync_sequences(bind) -> None:
    for table in target_metadata.sorted_tables:
        if "id" not in table.c or not table.c.id.primary_key:
            continue
        sequence_name = bind.execute(
            sa.text("SELECT pg_get_serial_sequence(:table_name, 'id')"),
            {"table_name": table.name},
        ).scalar()
        if not sequence_name:
            continue
        max_id = bind.execute(sa.select(sa.func.max(table.c.id))).scalar()
        if max_id is None:
            bind.execute(
                sa.text("SELECT setval(CAST(:sequence_name AS regclass), 1, false)"),
                {"sequence_name": sequence_name},
            )
        else:
            bind.execute(
                sa.text("SELECT setval(CAST(:sequence_name AS regclass), :value, true)"),
                {"sequence_name": sequence_name, "value": int(max_id)},
            )


def _ensure_indexes(bind) -> None:
    inspector = sa.inspect(bind)
    for table in target_metadata.sorted_tables:
        existing_names = {index["name"] for index in inspector.get_indexes(table.name)}
        for index in sorted(table.indexes, key=lambda item: item.name or ""):
            if index.name in existing_names:
                continue
            op.create_index(
                index.name,
                table.name,
                [column.name for column in index.columns],
                unique=bool(index.unique),
            )


def upgrade() -> None:
    bind = op.get_bind()
    target_metadata.create_all(bind=bind, checkfirst=True)
    inspector = sa.inspect(bind)
    dialect_name = bind.dialect.name

    if dialect_name == "sqlite":
        for table in target_metadata.sorted_tables:
            if _sqlite_table_needs_rebuild(bind, table):
                _sqlite_rebuild_table(bind, table)
        _normalize_data(bind)
        _ensure_indexes(bind)
        return

    for table in target_metadata.sorted_tables:
        existing_names = {column["name"] for column in inspector.get_columns(table.name)}
        for column in table.columns:
            if column.name not in existing_names:
                _pg_add_missing_column(table, column)

    _pg_normalize_types(bind)
    _normalize_data(bind)
    _pg_normalize_constraints(bind)
    _ensure_indexes(bind)
    _pg_sync_sequences(bind)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    if "pastes" in inspector.get_table_names():
        paste_indexes = {index["name"] for index in inspector.get_indexes("pastes")}
        if "ix_pastes_visibility" in paste_indexes:
            op.drop_index("ix_pastes_visibility", table_name="pastes")
        with op.batch_alter_table("pastes") as batch_op:
            if "visibility" in {column["name"] for column in inspector.get_columns("pastes")}:
                batch_op.drop_column("visibility")
            batch_op.alter_column("is_url", server_default=None)
            batch_op.alter_column("is_encrypted", server_default=None)

    if "users" in inspector.get_table_names():
        user_columns = {column["name"] for column in inspector.get_columns("users")}
        with op.batch_alter_table("users") as batch_op:
            if "session_epoch" in user_columns:
                batch_op.drop_column("session_epoch")
            if "session_version" in user_columns:
                batch_op.drop_column("session_version")
