"""Test databases: real Postgres, copied from a template.

The migrations run once into a template database named with a hash of the
migration files, so it is rebuilt only when a migration changes. Each test
file gets its own copy, dropped afterwards, and each test a new account.
"""

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import make_conninfo

from budgie import config, db


@pytest.fixture(scope="session")
def server_url() -> str:
    """The server tests create their databases on."""
    return config.load().test_database_url


@pytest.fixture(scope="session")
def template_name(server_url: str) -> str:
    """A migrated database to copy, built only if this set of migrations has none yet."""
    name = f"budgie_template_{_migrations_hash()}"
    with psycopg.connect(server_url, autocommit=True) as server:
        if not _exists(server, name):
            # Built under another name and renamed, so a half-built template is never copied.
            building = f"{name}_building"
            _drop(server, building)
            _create(server, building)
            with db.connect(make_conninfo(server_url, dbname=building)) as conn:
                db.migrate(conn)
            server.execute(
                sql.SQL("ALTER DATABASE {} RENAME TO {}").format(
                    sql.Identifier(building), sql.Identifier(name)
                )
            )
    return name


@pytest.fixture(scope="module")
def database_url(server_url: str, template_name: str) -> Iterator[str]:
    """This test file's own copy of the migrated database."""
    with _temporary_database(server_url, template=template_name) as url:
        yield url


@pytest.fixture
def conn(database_url: str) -> Iterator[psycopg.Connection]:
    with db.connect(database_url) as connection:
        yield connection


@pytest.fixture
def reader(database_url: str) -> Iterator[psycopg.Connection]:
    """A second connection, so a test sees only what an import committed."""
    with psycopg.connect(database_url, autocommit=True) as connection:
        yield connection


@pytest.fixture
def account_id(conn: psycopg.Connection) -> int:
    """A new account, so tests in one file cannot see each other's rows."""
    row = conn.execute(
        "INSERT INTO accounts (name) VALUES ('Test account') RETURNING id"
    ).fetchone()
    conn.commit()
    assert row is not None
    account: int = row[0]
    return account


@pytest.fixture
def empty_database_url(server_url: str) -> Iterator[str]:
    """A database with no migrations run, for tests of the migration runner."""
    with _temporary_database(server_url) as url:
        yield url


@contextmanager
def _temporary_database(server_url: str, template: str | None = None) -> Iterator[str]:
    """Create a database, give its address, and drop it afterwards."""
    name = f"budgie_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server_url, autocommit=True) as server:
        _create(server, name, template=template)
    try:
        yield make_conninfo(server_url, dbname=name)
    finally:
        with psycopg.connect(server_url, autocommit=True) as server:
            _drop(server, name)


def _migrations_hash() -> str:
    digest = hashlib.sha256()
    for path in sorted(db.MIGRATIONS_DIR.glob("*.sql")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def _exists(server: psycopg.Connection, name: str) -> bool:
    found = server.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
    return found.fetchone() is not None


def _create(server: psycopg.Connection, name: str, template: str | None = None) -> None:
    statement = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    if template is not None:
        statement += sql.SQL(" TEMPLATE {}").format(sql.Identifier(template))
    server.execute(statement)


def _drop(server: psycopg.Connection, name: str) -> None:
    server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
