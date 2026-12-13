import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from budgie import db


def test_a_session_still_works_after_the_server_drops_every_connection(
    empty_database_url: str,
) -> None:
    """A hosted database drops idle connections, so the engine checks one before using it."""
    engine = db.engine(empty_database_url)
    with Session(engine) as session:
        session.execute(text("SELECT 1"))

    with psycopg.connect(empty_database_url, autocommit=True) as admin:
        dropped = admin.execute(
            "SELECT count(*) FROM pg_stat_activity, pg_terminate_backend(pid)"
            " WHERE datname = current_database() AND pid <> pg_backend_pid()"
        ).fetchone()

    with Session(engine) as session:
        assert session.execute(text("SELECT 1")).scalar_one() == 1
    engine.dispose()
    assert dropped == (1,)


def test_a_failed_query_shows_none_of_the_values_it_was_given(empty_database_url: str) -> None:
    """Values can be a row's description or amount, and output never shows a row."""
    engine = db.engine(empty_database_url)
    with Session(engine) as session, pytest.raises(DBAPIError) as raised:
        session.execute(
            text("SELECT length(:description) / 0"), {"description": "Corner Bakery Tuesday"}
        )
    engine.dispose()

    assert "Corner Bakery" not in str(raised.value)
