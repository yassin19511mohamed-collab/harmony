"""Database engine and session helpers.

SQLite is the zero-cost default. The same SQLAlchemy models work against
PostgreSQL / Supabase by changing ``HARMONY_DATABASE_URL`` — no application
code changes required.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


POSTGRES_SCHEMES = ("postgres://", "postgresql://")


def normalize_url(database_url: str) -> str:
    """Point Postgres URLs at the psycopg driver.

    Hosts hand out ``postgres://`` (Heroku-era) and plain ``postgresql://``
    URLs; SQLAlchemy needs the driver spelled out, and rewriting the scheme
    keeps ``HARMONY_DATABASE_URL`` copy-pasteable from any dashboard.
    """
    for scheme in POSTGRES_SCHEMES:
        if database_url.startswith(scheme):
            return "postgresql+psycopg://" + database_url[len(scheme) :]
    return database_url


def _build_engine(database_url: str):
    database_url = normalize_url(database_url)
    if database_url.startswith("sqlite"):
        path = database_url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            Path(path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        engine = create_engine(
            database_url,
            connect_args={"check_same_thread": False},
            future=True,
        )

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):  # pragma: no cover - driver hook
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine

    return create_engine(database_url, pool_pre_ping=True, future=True)


settings = get_settings()
engine = _build_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# (table, column, DDL type) pairs added after the first release. ``create_all``
# only creates missing tables, so an existing database needs these spelled out.
_ADDED_COLUMNS = (
    ("couples", "visitor_key", "VARCHAR(64)"),
    ("profiles", "account_id", "INTEGER REFERENCES accounts(id) ON DELETE SET NULL"),
)


def _add_missing_columns() -> None:
    """Add columns introduced after a database was created.

    SQLite and PostgreSQL both accept ``ALTER TABLE ... ADD COLUMN``; the
    indexes are created with ``IF NOT EXISTS`` so a rerun is harmless.
    """
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    for table, column, ddl in _ADDED_COLUMNS:
        if table not in tables:
            continue
        if column in {item["name"] for item in inspector.get_columns(table)}:
            continue
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
            connection.execute(
                text(
                    f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} "
                    f"ON {table} ({column})"
                )
            )


def init_db() -> None:
    from . import models  # noqa: F401  (register mappers before create_all)

    Base.metadata.create_all(bind=engine)
    _add_missing_columns()
