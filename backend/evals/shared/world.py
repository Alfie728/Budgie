"""The throwaway database that an eval runs in."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Engine

from budgie import db, testing

from ..guard import Guard


@contextmanager
def database(guard: Guard) -> Iterator[Engine]:
    """A new, migrated database on the test server. It is dropped afterwards."""
    server = guard.settings.test_database_url.get_secret_value()
    with testing.temporary_database(server) as url:
        engine = db.engine(url)
        try:
            db.migrate(engine)
            yield engine
        finally:
            engine.dispose()
