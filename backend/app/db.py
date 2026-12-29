"""Shared session boundary: service code must not commit independently."""

from collections.abc import Iterator
from pathlib import Path

from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import Request
from redis import Redis
from sqlalchemy import Connection, Engine, create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import DeclarativeBase, Session

from app.config import Settings


class Base(DeclarativeBase):
    pass


def database_schema_current(connection: Connection) -> bool:
    """A reachable database is usable only after all bundled migrations ran."""
    migrations = ScriptDirectory(str(Path(__file__).resolve().parents[1] / "migrations"))
    expected = set(migrations.get_heads())
    current = set(MigrationContext.configure(connection).get_current_heads())
    return bool(expected) and current == expected


def database_target(settings: Settings):
    if settings.database_url is None:
        return None
    try:
        url = make_url(settings.database_url.get_secret_value())
    except (ArgumentError, ValueError):
        # URL parsers may echo fragments of a malformed connection string.
        raise ValueError("Invalid database connection settings") from None
    if url.drivername != "mysql+pymysql":
        raise ValueError("The platform requires mysql+pymysql (MySQL 8.4)")
    return url


def create_redis_client(settings: Settings) -> Redis | None:
    if settings.redis_url is None:
        return None
    try:
        return Redis.from_url(
            settings.redis_url.get_secret_value(), socket_timeout=3, socket_connect_timeout=3
        )
    except (ValueError, TypeError):
        raise ValueError("Invalid Redis connection settings") from None


def create_db_engine(settings: Settings) -> Engine | None:
    url = database_target(settings)
    if url is None:
        return None
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=1800,
        connect_args={"connect_timeout": 3, "read_timeout": 3, "write_timeout": 3},
        hide_parameters=True,
    )


def get_session(request: Request) -> Iterator[Session]:
    """One request, one shared session; caller owns commit, close rolls back otherwise."""
    engine = request.app.state.engine
    if engine is None:
        raise RuntimeError("Database is not configured")
    with Session(
        engine,
        expire_on_commit=False,
        info={"read_only_request": request.method in {"GET", "HEAD", "OPTIONS"}},
    ) as session:
        yield session
