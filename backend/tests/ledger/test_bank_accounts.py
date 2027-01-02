"""Bank accounts under the one account: whose rows the CommBank rules look at."""

import threading
import time
from datetime import date
from pathlib import Path

import psycopg
import pytest
from alembic import command
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import cli, db, ledger
from budgie.ledger import ImportResult, import_file

HEADER = b'"Transaction Date","Description","Amount","Balance"\n'
FRIDAY = HEADER + b'"27/11/2026","Example Diner","-64","436"\n'
TO_MONDAY = (
    HEADER
    + b'"30/11/2026","Example Grocer","-36","400"\n"27/11/2026","Example Diner","-64","436"\n'
)


def banks(reader: psycopg.Connection, account_id: int) -> list[tuple[int, str]]:
    return reader.execute(
        "SELECT id, bank FROM bank_accounts WHERE account_id = %s ORDER BY id", (account_id,)
    ).fetchall()


def add_up_row(
    reader: psycopg.Connection, account_id: int, day: date, amount: int, balance: int
) -> None:
    """A row at the other bank, with figures a CommBank row could have."""
    reader.execute(
        "WITH bank AS (INSERT INTO bank_accounts (account_id, bank) VALUES (%s, 'up') RETURNING id)"
        " INSERT INTO transactions (account_id, bank_account_id, posted_date, amount_cents,"
        " balance_cents, description, created_by_import)"
        " SELECT %s, bank.id, %s, %s, %s, 'Example Diner',"
        " (SELECT min(id) FROM imports WHERE account_id = %s) FROM bank",
        (account_id, account_id, day, amount, balance, account_id),
    )


def test_the_first_upload_makes_one_commbank_account_and_later_ones_use_it(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    assert banks(reader, account_id) == []

    import_file(session, account_id, FRIDAY)
    ((commbank, bank),) = banks(reader, account_id)
    import_file(session, account_id, TO_MONDAY)

    assert bank == "commbank"
    assert banks(reader, account_id) == [(commbank, "commbank")]
    for table in ("imports", "transactions"):
        used = reader.execute(
            f"SELECT DISTINCT bank_account_id FROM {table} WHERE account_id = %s", (account_id,)
        ).fetchall()
        assert used == [(commbank,)]


def test_a_refused_first_file_leaves_no_bank_account(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    with pytest.raises(ledger.InvalidFile):
        import_file(session, account_id, HEADER + b'"27/11/2026","Example Diner","-64","?"\n')

    assert banks(reader, account_id) == []


def test_a_commbank_row_never_matches_a_row_at_the_other_bank(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, FRIDAY)
    # The same amount, balance and day as the next export's second row.
    add_up_row(reader, account_id, date(2026, 11, 30), -3600, 40000)

    result = import_file(session, account_id, TO_MONDAY)

    assert (result.rows_new, result.rows_matched, result.gaps) == (1, 1, [])


def test_rows_at_the_other_bank_are_no_part_of_the_balance_chain(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, TO_MONDAY)
    before = ledger.coverage(session, account_id, date(2026, 12, 5))
    session.commit()
    add_up_row(reader, account_id, date(2026, 11, 28), -2500, 99900)

    after = ledger.coverage(session, account_id, date(2026, 12, 5))

    assert after == before
    assert (after.gaps, after.closing) == ((), 40000)


def test_two_files_at_once_cannot_both_save_the_same_purchase(
    engine: Engine, session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    results: list[ImportResult] = []

    def second() -> None:
        with Session(engine) as other:
            results.append(import_file(other, account_id, TO_MONDAY))

    with session.begin():
        import_file(session, account_id, FRIDAY)
        thread = threading.Thread(target=second)
        thread.start()
        deadline = time.monotonic() + 10
        # Commit only once the second file is waiting, or has gone ahead without waiting.
        while thread.is_alive() and not waiting(reader) and time.monotonic() < deadline:
            time.sleep(0.01)
    thread.join(timeout=10)

    (result,) = results
    assert (result.rows_new, result.rows_matched) == (1, 1)
    assert banks(reader, account_id)[1:] == []


def waiting(reader: psycopg.Connection) -> bool:
    row = reader.execute(
        "SELECT count(*) FROM pg_stat_activity"
        " WHERE datname = current_database() AND wait_event_type = 'Lock'"
    ).fetchone()
    assert row
    return bool(row[0])


@pytest.mark.parametrize(("revision", "said"), [(None, "no tables yet"), ("0007_chat", "behind")])
def test_importing_before_migrating_says_what_is_wrong_with_the_database(
    empty_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    revision: str | None,
    said: str,
) -> None:
    if revision:
        engine = db.engine(empty_database_url)
        with engine.begin() as connection:
            command.upgrade(db._alembic_config(connection), revision)
        engine.dispose()
    monkeypatch.setenv("BUDGIE_DATABASE_URL_SYNTHETIC", empty_database_url)
    (tmp_path / "export.csv").write_bytes(FRIDAY)

    assert cli.main(["import", str(tmp_path / "export.csv")]) == 1

    assert said in capsys.readouterr().err
