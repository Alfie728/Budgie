"""Connecting, and the migrations.

Database access goes through SQLAlchemy 2 on `psycopg` 3, with sync sessions
(decisions 76 and 82). No module holds an engine or a session of its own:
every function that touches the database takes its session as an argument.

The migrations are Alembic's, in `migrations/`, drafted from the mapped classes
and reviewed by hand. `migrate` is the one way to run them (decision 84).
Forward only: undoing one means restoring a backup. A database built before
Alembic, by the runner of our own that came first, is not adopted: start from a
new database (decision 103).
"""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection, Engine, MetaData, create_engine
from sqlalchemy.orm import DeclarativeBase

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


class Base(DeclarativeBase):
    """The base for every mapped class. Each one is private to its module (decision 76)."""

    # Postgres's own names, so the tables match what `0001_ledger.sql` built before Alembic.
    metadata = MetaData(
        naming_convention={
            "pk": "%(table_name)s_pkey",
            "uq": "%(table_name)s_%(column_0_N_name)s_key",
            "fk": "%(table_name)s_%(column_0_name)s_fkey",
            "ck": "%(table_name)s_%(constraint_name)s_check",
        }
    )


def engine(url: str) -> Engine:
    """An engine whose pool checks each connection before handing it out (decision 83).

    A hosted database drops idle connections, and the check replaces a dropped
    one rather than failing the next query.

    A failed query's error leaves out the values it was given, which can be a
    row's description or amount.
    """
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def name(engine: Engine) -> str:
    """The database an engine connects to, worked out without connecting."""
    options = engine.dialect.create_connect_args(engine.url)[1]
    # Postgres falls back to the user's name.
    return str(options.get("dbname") or options.get("user") or "")


def migrate(engine: Engine) -> list[str]:
    """Run every migration not yet applied. Returns the revisions it ran, in order."""
    with engine.begin() as connection:
        config = _alembic_config(connection)
        before = MigrationContext.configure(connection).get_current_heads()
        command.upgrade(config, "head")
        after = MigrationContext.configure(connection).get_current_heads()
    scripts = ScriptDirectory.from_config(config)
    ran = scripts.iterate_revisions(after, before or "base")
    return [script.revision for script in reversed(list(ran)) if script.revision not in before]


def _alembic_config(connection: Connection) -> Config:
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["connection"] = connection
    return config
