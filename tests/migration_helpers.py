from __future__ import annotations

import os
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]


def alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", (ROOT / "migrations").as_posix())
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def upgrade_database(url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(url), revision)


def downgrade_database(url: str, revision: str) -> None:
    command.downgrade(alembic_config(url), revision)


def stamp_database(url: str, revision: str) -> None:
    command.stamp(alembic_config(url), revision)


def current_revision(url: str) -> str:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            return connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    finally:
        engine.dispose()


def libpq_url(url: str) -> str:
    return make_url(url).set(drivername="postgresql").render_as_string(hide_password=False)


def is_postgres_url(url: str) -> bool:
    return make_url(url).get_backend_name() == "postgresql"


@contextmanager
def temporary_database_url():
    explicit = os.environ.get("TEST_DATABASE_URL", "").strip()
    if explicit and not explicit.startswith("sqlite"):
        base = make_url(explicit)
        admin_url = base.set(database="postgres")
        admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT", pool_pre_ping=True)
        name = f"rivulet_mig_{uuid.uuid4().hex[:12]}"
        try:
            with admin_engine.connect() as connection:
                connection.execute(text(f'CREATE DATABASE "{name}"'))
        except Exception as exc:
            admin_engine.dispose()
            pytest.skip(f"PostgreSQL role cannot create temporary databases: {exc}")
        temp_url = base.set(database=name).render_as_string(hide_password=False)
        try:
            yield temp_url
        finally:
            try:
                with admin_engine.connect() as connection:
                    connection.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            finally:
                admin_engine.dispose()
    else:
        directory = Path(tempfile.mkdtemp(prefix="rivulet-migrations-"))
        yield f"sqlite:///{(directory / 'migration.db').as_posix()}"
