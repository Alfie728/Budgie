"""Importing a NetBank export, through `import_file` only."""

import hashlib
from datetime import date
from pathlib import Path

import psycopg
import pytest

from budgie.ledger import Gap, InvalidFile, UnrecognisedFile, import_file

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPORT = (FIXTURES / "netbank_12_rows.csv").read_bytes()

StoredRow = tuple[date, str, int, int]


def stored_rows(reader: psycopg.Connection, account_id: int) -> list[StoredRow]:
    """The account's transactions as committed, by date. Rows within a day have no set order."""
    return reader.execute(
        "SELECT posted_date, description, amount_cents, balance_cents FROM transactions"
        " WHERE account_id = %s ORDER BY posted_date, id",
        (account_id,),
    ).fetchall()


def test_importing_the_export_fixture_gives_12_new_rows_and_no_gaps(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    result = import_file(conn, account_id, EXPORT)

    assert result.source == "csv"
    assert result.already_imported is False
    assert (result.first_date, result.last_date) == (date(2026, 12, 1), date(2026, 12, 12))
    assert (result.rows_total, result.rows_new, result.rows_matched) == (12, 12, 0)
    assert (result.rows_enriched, result.rows_unmatched, result.rows_ignored) == (0, 0, 0)
    assert result.gaps == []

    rows = stored_rows(reader, account_id)
    assert len(rows) == 12
    assert rows[0] == (date(2026, 12, 1), "Example Grocer (Sampleville)", -6420, 77795)
    assert rows[-1] == (date(2026, 12, 12), "Transfer To Savings NetBank", -30000, 191275)
    assert (
        date(2026, 12, 10),
        "Transfer To A Friend CommBank App dinner, drinks",
        -4000,
        222870,
    ) in rows


def import_count(reader: psycopg.Connection, account_id: int) -> int:
    row = reader.execute("SELECT count(*) FROM imports WHERE account_id = %s", (account_id,))
    (count,) = row.fetchone() or (0,)
    return int(count)


def test_importing_the_same_file_again_changes_nothing_and_says_so(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, EXPORT)
    before = stored_rows(reader, account_id)

    again = import_file(conn, account_id, EXPORT)

    assert again.already_imported is True
    assert (again.rows_total, again.rows_new, again.rows_matched) == (12, 0, 12)
    assert (again.first_date, again.last_date) == (date(2026, 12, 1), date(2026, 12, 12))
    assert again.gaps == []
    assert stored_rows(reader, account_id) == before
    assert import_count(reader, account_id) == 1


HEADER = b'"Transaction Date","Description","Amount","Balance"\n'

# The next week's download: the last five rows of the fixture, then three new ones.
NEXT_WEEK = HEADER + (
    b'"17/12/2026","Example Bookshop (Sydney)","-35","1847.85"\n'
    b'"16/12/2026","Example Cafe (Sydney)","-7.5","1882.85"\n'
    b'"15/12/2026","Example Eats (Sydney)","-22.4","1890.35"\n'
    b'"12/12/2026","Transfer To Savings NetBank","-300","1912.75"\n'
    b'"11/12/2026","Example Burger (Mockford)","-15.95","2212.75"\n'
    b'"10/12/2026","Transfer To A Friend CommBank App dinner, drinks","-40","2228.7"\n'
    b'"09/12/2026","Refund Example Grocer (Sampleville)","31.45","2268.7"\n'
    b'"08/12/2026","Example Tea House (via Sq)","-6.8","2237.25"\n'
)


def test_an_overlapping_export_matches_the_rows_it_shares_and_adds_only_the_new_ones(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, EXPORT)

    result = import_file(conn, account_id, NEXT_WEEK)

    assert result.already_imported is False
    assert (result.rows_total, result.rows_new, result.rows_matched) == (8, 3, 5)
    assert (result.first_date, result.last_date) == (date(2026, 12, 8), date(2026, 12, 17))
    assert result.gaps == []

    rows = stored_rows(reader, account_id)
    assert len(rows) == 15
    assert rows[-3:] == [
        (date(2026, 12, 15), "Example Eats (Sydney)", -2240, 189035),
        (date(2026, 12, 16), "Example Cafe (Sydney)", -750, 188285),
        (date(2026, 12, 17), "Example Bookshop (Sydney)", -3500, 184785),
    ]


def test_two_same_day_rows_identical_on_date_description_and_amount_are_both_kept(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, EXPORT)

    coffees = [row for row in stored_rows(reader, account_id) if row[1] == "Example Cafe (Sydney)"]

    assert sorted(coffees) == [
        (date(2026, 12, 5), "Example Cafe (Sydney)", -750, 224405),
        (date(2026, 12, 5), "Example Cafe (Sydney)", -750, 225155),
    ]


# One day where the balance returns to the same figure: +$10, -$10, +$10.
# The two +$10 rows share an amount and a balance.
THERE_AND_BACK = HEADER + (
    b'"20/01/2027","Example Kiosk","-3","107"\n'
    b'"19/01/2027","Transfer From A Friend","10","110"\n'
    b'"19/01/2027","Transfer To A Friend","-10","100"\n'
    b'"19/01/2027","Transfer From A Friend","10","110"\n'
)
THERE_AND_BACK_A_DAY_LATER = HEADER + (
    b'"21/01/2027","Example Kiosk","-2","105"\n'
    b'"20/01/2027","Example Kiosk","-3","107"\n'
    b'"19/01/2027","Transfer From A Friend","10","110"\n'
    b'"19/01/2027","Transfer To A Friend","-10","100"\n'
    b'"19/01/2027","Transfer From A Friend","10","110"\n'
)


def test_two_rows_with_the_same_amount_and_balance_are_both_kept_and_a_repeat_export_matches_both(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    first = import_file(conn, account_id, THERE_AND_BACK)

    assert (first.rows_total, first.rows_new, first.rows_matched) == (4, 4, 0)
    assert first.gaps == []
    transfers_in = [row for row in stored_rows(reader, account_id) if row[2:] == (1000, 11000)]
    assert len(transfers_in) == 2

    repeat = import_file(conn, account_id, THERE_AND_BACK_A_DAY_LATER)

    assert (repeat.rows_total, repeat.rows_new, repeat.rows_matched) == (5, 1, 4)
    assert len(stored_rows(reader, account_id)) == 5


def test_a_stored_row_is_claimed_by_only_one_row_of_a_file(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    # The first download was taken part-way through the day: it has only the first +$10.
    part_of_the_day = HEADER + b'"19/01/2027","Transfer From A Friend","10","110"\n'
    import_file(conn, account_id, part_of_the_day)

    result = import_file(conn, account_id, THERE_AND_BACK)

    # One +$10 claims the stored row. The other finds it taken, so it is a new transaction.
    assert (result.rows_total, result.rows_new, result.rows_matched) == (4, 3, 1)
    assert len(stored_rows(reader, account_id)) == 4


def test_the_same_amount_and_balance_more_than_3_days_apart_is_a_different_transaction(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, HEADER + b'"19/01/2027","Transfer From A Friend","10","110"\n')

    within = import_file(
        conn,
        account_id,
        HEADER
        + b'"22/01/2027","Transfer From A Friend","10","110"\n'
        + b'"22/01/2027","Transfer To A Friend","-10","100"\n',
    )
    beyond = import_file(
        conn,
        account_id,
        HEADER
        + b'"27/01/2027","Transfer From A Friend","10","110"\n'
        + b'"26/01/2027","Transfer To A Friend","-10","100"\n',
    )

    assert (within.rows_new, within.rows_matched) == (1, 1)
    assert (beyond.rows_new, beyond.rows_matched) == (2, 0)


def fixture_rows_dated(*days: int) -> bytes:
    """The export fixture cut down to the rows posted on these days of December 2026."""
    wanted = tuple(f'"{day:02d}/12/2026"'.encode() for day in days)
    lines = EXPORT.splitlines(keepends=True)
    return lines[0] + b"".join(line for line in lines[1:] if line.startswith(wanted))


def test_an_export_with_a_week_missing_in_the_middle_is_imported_with_one_gap_naming_the_two_dates(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    # Rows from 4 to 10 December are left out.
    result = import_file(conn, account_id, fixture_rows_dated(1, 2, 3, 11, 12))

    assert (result.rows_total, result.rows_new) == (5, 5)
    assert result.gaps == [Gap(after=date(2026, 12, 3), before=date(2026, 12, 11))]
    assert len(stored_rows(reader, account_id)) == 5


def test_a_hole_between_two_exports_is_found(conn: psycopg.Connection, account_id: int) -> None:
    import_file(conn, account_id, fixture_rows_dated(1, 2, 3))

    result = import_file(conn, account_id, fixture_rows_dated(11, 12))

    assert result.gaps == [Gap(after=date(2026, 12, 3), before=date(2026, 12, 11))]


def test_each_hole_is_reported_and_the_check_carries_on_after_it(
    conn: psycopg.Connection, account_id: int
) -> None:
    result = import_file(conn, account_id, fixture_rows_dated(1, 2, 5, 11, 12))

    assert result.gaps == [
        Gap(after=date(2026, 12, 2), before=date(2026, 12, 5)),
        Gap(after=date(2026, 12, 5), before=date(2026, 12, 11)),
    ]


def test_a_gap_is_no_longer_reported_once_the_missing_export_is_imported(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    holed = fixture_rows_dated(1, 2, 3, 11, 12)
    assert len(import_file(conn, account_id, holed).gaps) == 1

    filled = import_file(conn, account_id, EXPORT)

    assert (filled.rows_total, filled.rows_new, filled.rows_matched) == (12, 7, 5)
    assert filled.gaps == []
    assert len(stored_rows(reader, account_id)) == 12
    # Importing the first file again reports the history as it now stands.
    assert import_file(conn, account_id, holed).gaps == []


def test_a_day_where_two_rows_start_from_the_same_balance_reports_no_gap(
    conn: psycopg.Connection, account_id: int
) -> None:
    # On 19 January both the +$10 and the -$5 start from $100. Only one order uses every
    # row: +$10, -$10, -$5. A walk that takes the -$5 first is stuck at $95.
    result = import_file(
        conn,
        account_id,
        HEADER
        + b'"20/01/2027","Example Kiosk","-3","92"\n'
        + b'"19/01/2027","Example Kiosk","-5","95"\n'
        + b'"19/01/2027","Transfer To A Friend","-10","100"\n'
        + b'"19/01/2027","Transfer From A Friend","10","110"\n'
        + b'"18/01/2027","Example Kiosk","-4","100"\n',
    )

    assert result.gaps == []


def test_a_row_missing_inside_a_day_is_a_gap(conn: psycopg.Connection, account_id: int) -> None:
    # 19 January should read +$10, -$10, +$10. The -$10 is left out.
    result = import_file(
        conn,
        account_id,
        HEADER
        + b'"20/01/2027","Example Kiosk","-3","107"\n'
        + b'"19/01/2027","Transfer From A Friend","10","110"\n'
        + b'"19/01/2027","Transfer From A Friend","10","110"\n'
        + b'"18/01/2027","Example Kiosk","-4","100"\n',
    )

    assert result.gaps == [Gap(after=date(2027, 1, 18), before=date(2027, 1, 19))]


def test_a_row_missing_inside_the_first_day_is_a_gap_on_that_day(
    conn: psycopg.Connection, account_id: int
) -> None:
    result = import_file(
        conn,
        account_id,
        HEADER
        + b'"19/01/2027","Transfer From A Friend","10","110"\n'
        + b'"19/01/2027","Transfer From A Friend","10","110"\n',
    )

    assert result.gaps == [Gap(after=date(2027, 1, 19), before=date(2027, 1, 19))]


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"Dear customer, your statement is ready.\n",
        b'"Date","Description","Amount","Balance"\n"01/12/2026","Example Kiosk","-3","97"\n',
        b'"01/12/2026","Example Kiosk","-3","97"\n',
        b"\xff\xd8\xff\xe0 not text at all \x00\x01",
    ],
    ids=["empty", "a letter", "another header", "no header", "not text"],
)
def test_a_file_that_is_not_a_netbank_export_is_rejected_and_nothing_is_saved(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int, data: bytes
) -> None:
    with pytest.raises(UnrecognisedFile):
        import_file(conn, account_id, data)

    assert stored_rows(reader, account_id) == []
    assert import_count(reader, account_id) == 0


@pytest.mark.parametrize(
    "bad_row",
    [
        b'"31/02/2027","Example Kiosk","-3","97"',
        b'"2027-01-19","Example Kiosk","-3","97"',
        b'"19/01/2027","Example Kiosk","three dollars","97"',
        b'"19/01/2027","Example Kiosk","-3.005","97"',
        b'"19/01/2027","Example Kiosk","-3e0","97"',
        b'"19/01/2027","Example Kiosk","-3",""',
        b'"19/01/2027","Example Kiosk","-3"',
        b'"19/01/2027","Example Kiosk","-3","97","extra"',
        b'"19/01/2027","Example Caf\xe9","-3","97"',
        b'"19/01/2027","Example \x00 Kiosk","-3","97"',
        b'"19/01/2027","' + b"k" * 200_000 + b'","-3","97"',
        b'"19/01/2027","Example Kiosk","-3","99999999999999999999"',
    ],
    ids=[
        "no such day",
        "another date format",
        "amount in words",
        "three decimals",
        "exponent",
        "blank balance",
        "a field missing",
        "a field too many",
        "not UTF-8",
        "a NUL character",
        "an enormous field",
        "a figure too large to store",
    ],
)
def test_an_export_with_one_unreadable_row_is_rejected_whole_naming_the_line(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int, bad_row: bytes
) -> None:
    data = (
        HEADER
        + b'"20/01/2027","Example Bakery","-6","91"\n'
        + bad_row
        + b"\n"
        + b'"18/01/2027","Example Kiosk","-4","100"\n'
    )

    with pytest.raises(InvalidFile) as refused:
        import_file(conn, account_id, data)

    assert refused.value.line == 3
    assert "3" in str(refused.value)
    # The message names the line and shows nothing from it.
    assert "Kiosk" not in str(refused.value)
    assert stored_rows(reader, account_id) == []
    assert import_count(reader, account_id) == 0


IMPORT_RECORD = (
    "SELECT source, sha256, first_date, last_date, rows_total, rows_new, rows_matched,"
    " rows_enriched, rows_unmatched, rows_ignored, gaps FROM imports"
    " WHERE account_id = %s ORDER BY id DESC LIMIT 1"
)


def test_an_import_is_recorded_by_its_hash_dates_and_counts(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, EXPORT)
    import_file(conn, account_id, NEXT_WEEK)

    record = reader.execute(IMPORT_RECORD, (account_id,)).fetchone()

    assert record == (
        "csv",
        hashlib.sha256(NEXT_WEEK).hexdigest(),
        date(2026, 12, 8),
        date(2026, 12, 17),
        8,
        3,
        5,
        0,
        0,
        0,
        [],
    )


def test_an_import_records_the_gaps_it_found(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, fixture_rows_dated(1, 2, 3, 11, 12))

    record = reader.execute(IMPORT_RECORD, (account_id,)).fetchone()

    assert record is not None
    assert record[-1] == [{"after": "2026-12-03", "before": "2026-12-11"}]


def test_each_transaction_points_at_the_import_that_created_it(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, EXPORT)
    import_file(conn, account_id, NEXT_WEEK)

    created = reader.execute(
        "SELECT i.rows_total, count(t.id) FROM imports i"
        " LEFT JOIN transactions t ON t.created_by_import = i.id"
        " WHERE i.account_id = %s GROUP BY i.id ORDER BY i.id",
        (account_id,),
    ).fetchall()

    assert created == [(12, 12), (8, 3)]


def test_one_account_never_matches_another_accounts_rows(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, EXPORT)
    other = conn.execute("INSERT INTO accounts (name) VALUES ('Other account') RETURNING id")
    (other_account,) = other.fetchone() or (0,)
    conn.commit()

    result = import_file(conn, other_account, EXPORT)

    assert (result.already_imported, result.rows_new, result.rows_matched) == (False, 12, 0)
    assert len(stored_rows(reader, account_id)) == 12


def test_a_row_claims_the_stored_row_on_its_own_date_ahead_of_a_later_look_alike(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(conn, account_id, HEADER + b'"19/01/2027","Transfer From A Friend","10","110"\n')

    # The 21 January row is read first and looks like the stored row. The 19 January row is it.
    result = import_file(
        conn,
        account_id,
        HEADER
        + b'"21/01/2027","Transfer From A Friend","10","110"\n'
        + b'"20/01/2027","Transfer To A Friend","-10","100"\n'
        + b'"19/01/2027","Transfer From A Friend","10","110"\n',
    )

    assert (result.rows_new, result.rows_matched) == (2, 1)
    assert result.gaps == []
    assert stored_rows(reader, account_id) == [
        (date(2027, 1, 19), "Transfer From A Friend", 1000, 11000),
        (date(2027, 1, 20), "Transfer To A Friend", -1000, 10000),
        (date(2027, 1, 21), "Transfer From A Friend", 1000, 11000),
    ]


THERE_AND_BACK_ON_THE_FIRST_DAY = (
    b'"19/01/2027","Transfer To A Friend","-10","100"\n'
    b'"19/01/2027","Transfer From A Friend","10","110"\n'
)


@pytest.mark.parametrize(
    "next_row",
    [
        b'"25/01/2027","Example Kiosk","-3","107"\n',
        b'"25/01/2027","Example Kiosk","-3","97"\n',
    ],
    ids=["carries on from $110", "carries on from $100"],
)
def test_a_first_day_that_ends_where_it_began_can_be_followed_from_either_of_its_balances(
    conn: psycopg.Connection, account_id: int, next_row: bytes
) -> None:
    result = import_file(conn, account_id, HEADER + next_row + THERE_AND_BACK_ON_THE_FIRST_DAY)

    assert result.gaps == []


def test_a_hole_after_a_first_day_that_ends_where_it_began_is_found(
    conn: psycopg.Connection, account_id: int
) -> None:
    # The first day moves between $100 and $110. The next row starts from $500.
    result = import_file(
        conn,
        account_id,
        HEADER + b'"25/01/2027","Example Kiosk","-3","497"\n' + THERE_AND_BACK_ON_THE_FIRST_DAY,
    )

    assert result.gaps == [Gap(after=date(2027, 1, 19), before=date(2027, 1, 25))]


def test_a_part_day_download_then_the_whole_day_keeps_each_twin_row_its_own_description(
    conn: psycopg.Connection, reader: psycopg.Connection, account_id: int
) -> None:
    # One day where the balance returns to $90: Cafe X -$10, a refund +$10, Cafe Y -$10.
    # The two cafe rows share a date, an amount and a balance. The first download was
    # taken after Cafe X only, so the stored row is the older of the two.
    kiosk = b'"19/01/2027","Example Kiosk","-5","100"\n'
    cafe_x = b'"20/01/2027","Example Cafe X","-10","90"\n'
    refund = b'"20/01/2027","Refund Example Shop","10","100"\n'
    cafe_y = b'"20/01/2027","Example Cafe Y","-10","90"\n'
    import_file(conn, account_id, HEADER + cafe_x + kiosk)

    result = import_file(conn, account_id, HEADER + cafe_y + refund + cafe_x + kiosk)

    assert (result.rows_total, result.rows_new, result.rows_matched) == (4, 2, 2)
    assert sorted(row[1] for row in stored_rows(reader, account_id)) == [
        "Example Cafe X",
        "Example Cafe Y",
        "Example Kiosk",
        "Refund Example Shop",
    ]


def test_an_import_result_can_be_given_as_json(conn: psycopg.Connection, account_id: int) -> None:
    result = import_file(conn, account_id, fixture_rows_dated(1, 2, 3, 11, 12))

    assert result.model_dump(mode="json") == {
        "source": "csv",
        "already_imported": False,
        "first_date": "2026-12-01",
        "last_date": "2026-12-12",
        "rows_total": 5,
        "rows_new": 5,
        "rows_matched": 0,
        "rows_enriched": 0,
        "rows_unmatched": 0,
        "rows_ignored": 0,
        "value_dates_ignored": 0,
        "gaps": [{"after": "2026-12-03", "before": "2026-12-11"}],
    }
