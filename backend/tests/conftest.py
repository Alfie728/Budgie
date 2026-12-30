"""Test databases: real Postgres, copied from a template.

The migrations run once into a template database named with a hash of the
migration files, so it is rebuilt only when a migration changes. It is built
by `db.migrate`, the same function `budgie migrate` runs (decision 84). Each
test file gets its own copy, dropped afterwards, and each test a new account.
"""

import hashlib
from collections.abc import Iterator
from importlib.metadata import version
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import accounts, config, db, testing


@pytest.fixture(scope="session")
def server_url() -> str:
    """The server tests create their databases on."""
    return config.load().test_database_url.get_secret_value()


@pytest.fixture(scope="session")
def template_name(server_url: str) -> str:
    """A migrated database to copy, built only if this set of migrations has none yet."""
    name = f"budgie_template_{_migrations_hash()}"
    with psycopg.connect(server_url, autocommit=True) as server:
        if not _exists(server, name):
            # Built under another name and renamed, so a half-built template is never copied.
            building = f"{name}_building"
            testing.drop(server, building)
            testing.create(server, building)
            engine = db.engine(testing.database_url(server_url, building))
            try:
                db.migrate(engine)
            finally:
                engine.dispose()
            server.execute(
                sql.SQL("ALTER DATABASE {} RENAME TO {}").format(
                    sql.Identifier(building), sql.Identifier(name)
                )
            )
    return name


@pytest.fixture(scope="module")
def database_url(server_url: str, template_name: str) -> Iterator[str]:
    """This test file's own copy of the migrated database."""
    with testing.temporary_database(server_url, template=template_name) as url:
        yield url


@pytest.fixture(scope="module")
def engine(database_url: str) -> Iterator[Engine]:
    engine = db.engine(database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine) as session:
        yield session


@pytest.fixture
def reader(database_url: str) -> Iterator[psycopg.Connection]:
    """A second connection, so a test sees only what an import committed."""
    with psycopg.connect(database_url, autocommit=True) as connection:
        yield connection


@pytest.fixture
def account_id(session: Session) -> int:
    """A new account, so tests in one file cannot see each other's rows."""
    account = accounts.create(session)
    session.commit()
    return account


@pytest.fixture
def empty_database_url(server_url: str) -> Iterator[str]:
    """A database with no migrations run, for tests of the migrations."""
    with testing.temporary_database(server_url) as url:
        yield url


# The migration that came before Alembic, kept to compare the schema against.
OLD_SQL_0001 = Path(__file__).parent / "fixtures" / "before_alembic" / "0001_ledger.sql"


@pytest.fixture
def old_sql_database_url(server_url: str) -> Iterator[str]:
    """A database built from `0001_ledger.sql`, as the tables were made before Alembic."""
    with testing.temporary_database(server_url) as url:
        with psycopg.connect(url) as conn:
            conn.execute(OLD_SQL_0001.read_bytes())
        yield url


def _migrations_hash() -> str:
    # The chat's own tables come from its library, so a new version rebuilds them.
    digest = hashlib.sha256(version("langgraph-checkpoint-postgres").encode())
    for path in sorted(db.MIGRATIONS_DIR.rglob("*.py")):
        digest.update(path.relative_to(db.MIGRATIONS_DIR).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def _exists(server: psycopg.Connection, name: str) -> bool:
    found = server.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
    return found.fetchone() is not None
