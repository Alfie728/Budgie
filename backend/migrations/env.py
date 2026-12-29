"""Alembic's entry point.

`budgie migrate` passes in its own connection, and is the one way to run the
migrations (decision 84). Run from the `alembic` command, this only drafts a
migration, checks for differences or reports the current revision, on this
profile's database.
"""

from alembic import context
from sqlalchemy import Connection

import budgie.accounts  # noqa: F401  Each module with mapped classes, so the
import budgie.categorise.tables  # noqa: F401
import budgie.cycles  # noqa: F401
import budgie.ledger.tables  # noqa: F401  comparison sees all of Budgie's tables.
import budgie.money.tables  # noqa: F401
import budgie.recurring.tables  # noqa: F401
import budgie.threads.tables  # noqa: F401
from budgie import config, db

# The `alembic` commands that change no table.
_READ_ONLY_COMMANDS = {"revision", "check", "current"}


def _run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=db.Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


given = context.config.attributes.get("connection")
if given is not None:
    _run(given)
else:
    options = context.config.cmd_opts
    command = options.cmd[0].__name__ if options is not None else None
    if command not in _READ_ONLY_COMMANDS:
        raise SystemExit(
            f"Run the migrations with `budgie migrate` (or `make dev`), not `alembic {command}`."
        )
    engine = db.engine(config.load().database_url.get_secret_value())
    with engine.connect() as connection:
        _run(connection)
    engine.dispose()
