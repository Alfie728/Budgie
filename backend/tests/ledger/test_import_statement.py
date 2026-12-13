"""Importing a statement PDF, through `import_file` only.

A statement fixture is text. Each test builds a real PDF from it with the
generator's PDF writer, so the import reads it through `pdftotext` as it
would a statement from the bank.
"""

import hashlib
import os
import shutil
import tempfile
from datetime import date
from pathlib import Path

import psycopg
import pytest
from sqlalchemy.orm import Session

from budgie.ledger import PdftotextMissing, StatementRejected, UnrecognisedFile, import_file
from budgie.synth.pdf import write_pdf

FIXTURES = Path(__file__).parents[1] / "fixtures"
EXPORT = (FIXTURES / "netbank_12_rows.csv").read_bytes()
STATEMENT = (FIXTURES / "statement_12_rows.txt").read_text()

CARD = "Card xx1234"


def pdf_of(text: str) -> bytes:
    """A PDF holding this text, with a new page at each form feed."""
    return write_pdf([page.split("\n") for page in text.split("\f")])


def exported_columns(reader: psycopg.Connection, account_id: int) -> list[tuple[object, ...]]:
    """What the export gave each transaction. A statement must leave these alone."""
    return reader.execute(
        "SELECT id, posted_date, description, amount_cents, balance_cents, created_by_import"
        " FROM transactions WHERE account_id = %s ORDER BY id",
        (account_id,),
    ).fetchall()


Enriched = tuple[date, int, date | None, str | None]


def enriched_columns(reader: psycopg.Connection, account_id: int) -> list[Enriched]:
    """Posted date, balance, purchase date and raw description, by posted date then balance."""
    return reader.execute(
        "SELECT posted_date, balance_cents, purchase_date, raw_description FROM transactions"
        " WHERE account_id = %s ORDER BY posted_date, balance_cents",
        (account_id,),
    ).fetchall()


FIXTURE_ENRICHED: list[Enriched] = [
    (date(2026, 12, 1), 77795, date(2026, 11, 28), f"EXAMPLE GROCER SAMPLEVILLE NS AUS {CARD}"),
    (date(2026, 12, 2), 15795, None, "Transfer To Landlord NetBank rent"),
    (date(2026, 12, 3), 13795, None, "Direct Debit 000001 EXAMPLE STREAMING EXS-0099"),
    (date(2026, 12, 4), 225905, date(2026, 12, 2), f"EXAMPLE EATS SYDNEY NS AUS {CARD}"),
    (date(2026, 12, 4), 228795, None, "Direct Credit 000002 EXAMPLE PTY LTD Salary"),
    (date(2026, 12, 5), 224405, date(2026, 12, 3), f"EXAMPLE CAFE SYDNEY NS AUS {CARD}"),
    (date(2026, 12, 5), 225155, date(2026, 12, 3), f"EXAMPLE CAFE SYDNEY NS AUS {CARD}"),
    (date(2026, 12, 8), 223725, date(2026, 12, 6), f"SQ *EXAMPLE TEA HOUSE MOCKFORD NS AUS {CARD}"),
    (date(2026, 12, 9), 226870, None, f"Refund EXAMPLE GROCER SAMPLEVILLE NS AUS {CARD}"),
    (date(2026, 12, 10), 222870, None, "Transfer To A Friend CommBank App dinner, drinks"),
    (date(2026, 12, 11), 221275, date(2026, 12, 9), f"EXAMPLE BURGER MOCKFORD NS AUS {CARD}"),
    (date(2026, 12, 12), 191275, None, "Transfer To Savings NetBank"),
]


def test_importing_the_statement_fills_the_purchase_date_and_raw_description_and_adds_no_rows(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, EXPORT)
    before = exported_columns(reader, account_id)

    result = import_file(session, account_id, pdf_of(STATEMENT))

    assert result.source == "statement"
    assert result.already_imported is False
    assert (result.first_date, result.last_date) == (date(2026, 12, 1), date(2026, 12, 12))
    assert (result.rows_total, result.rows_new, result.rows_matched) == (12, 0, 12)
    assert (result.rows_enriched, result.rows_unmatched, result.rows_ignored) == (12, 0, 0)
    assert result.value_dates_ignored == 0
    assert result.gaps == []
    assert exported_columns(reader, account_id) == before
    assert enriched_columns(reader, account_id) == FIXTURE_ENRICHED


def test_a_statement_row_dated_one_day_away_from_its_stored_row_still_matches(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, EXPORT)
    # The export posts the tea on 8 December. This statement prints it on the 7th.
    a_day_earlier = STATEMENT.replace("     08 Dec SQ *EXAMPLE TEA", "     07 Dec SQ *EXAMPLE TEA")
    assert a_day_earlier != STATEMENT

    result = import_file(session, account_id, pdf_of(a_day_earlier))

    assert (result.rows_total, result.rows_enriched, result.rows_unmatched) == (12, 12, 0)
    # The stored row keeps its own posted date and gains the statement's detail.
    assert enriched_columns(reader, account_id) == FIXTURE_ENRICHED


HEADER = b'"Transaction Date","Description","Amount","Balance"\n'
HEADING = "     Date Transaction                                   Debit     Credit       Balance\n"


def balance_line(day_and_year: str, label: str, balance: str) -> str:
    """The opening or closing balance line of a statement."""
    return f"     {day_and_year} {label} BALANCE".ljust(60) + f"{balance:>27}\n"


def statement_row(day: str, lines: list[str], amount: str, balance: str) -> str:
    """A statement row: its text lines, with the amount and the balance ending the last one."""
    laid_out = [f"     {day} {lines[0]}", *(f"            {line}" for line in lines[1:])]
    laid_out[-1] = f"{laid_out[-1]:<50}{amount:>10}{balance:>27}"
    return "\n".join(laid_out) + "\n"


def test_a_statement_row_claims_the_stored_row_nearest_in_date(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    # The balance returns to $110 two days apart: +$10 on the 19th, -$10 on the 20th,
    # +$10 on the 21st. The 19th is stored first, so it is the first row a search finds.
    import_file(session, account_id, HEADER + b'"19/01/2027","Transfer From A Friend","10","110"\n')
    import_file(
        session,
        account_id,
        HEADER
        + b'"21/01/2027","Transfer From A Friend","10","110"\n'
        + b'"20/01/2027","Transfer To A Friend","-10","100"\n'
        + b'"19/01/2027","Transfer From A Friend","10","110"\n',
    )
    # The statement starts on the 20th, so its +$10 row is the one from the 21st.
    statement = (
        HEADING
        + balance_line("20 Jan 2027", "OPENING", "110.00 CR")
        + statement_row("20 Jan", ["Transfer To A Friend NetBank", "thanks"], "10.00", "100.00 CR")
        + statement_row("21 Jan", ["Transfer From A Friend NetBank", "again"], "10.00", "110.00 CR")
        + balance_line("21 Jan 2027", "CLOSING", "110.00 CR")
    )

    result = import_file(session, account_id, pdf_of(statement))

    assert (result.rows_total, result.rows_enriched) == (2, 2)
    assert enriched_columns(reader, account_id) == [
        (date(2027, 1, 19), 11000, None, None),
        (date(2027, 1, 20), 10000, None, "Transfer To A Friend NetBank thanks"),
        (date(2027, 1, 21), 11000, None, "Transfer From A Friend NetBank again"),
    ]


def import_count(reader: psycopg.Connection, account_id: int) -> int:
    row = reader.execute("SELECT count(*) FROM imports WHERE account_id = %s", (account_id,))
    (count,) = row.fetchone() or (0,)
    return int(count)


# The same fortnight on someone else's account: none of its balances are stored.
ANOTHER_ACCOUNT = (
    HEADING
    + balance_line("01 Dec 2026", "OPENING", "5,000.00 CR")
    + statement_row("02 Dec", ["EXAMPLE PHARMACY SAMPLEVILLE NS AUS", CARD], "12.00", "4,988.00 CR")
    + statement_row("05 Dec", ["EXAMPLE CAFE SYDNEY NS AUS", CARD], "7.50", "4,980.50 CR")
    + statement_row("09 Dec", ["Transfer To A Friend NetBank", "lunch"], "30.50", "4,950.00 CR")
    + balance_line("12 Dec 2026", "CLOSING", "4,950.00 CR")
)


def test_a_statement_from_a_different_account_is_rejected_and_nothing_changes(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, EXPORT)
    before = enriched_columns(reader, account_id)

    with pytest.raises(StatementRejected) as rejected:
        import_file(session, account_id, pdf_of(ANOTHER_ACCOUNT))

    assert "95%" in rejected.value.reason
    assert enriched_columns(reader, account_id) == before
    assert import_count(reader, account_id) == 1


def export_rows_dated(*days: int) -> bytes:
    """The export fixture cut down to the rows posted on these days of December 2026."""
    wanted = tuple(f'"{day:02d}/12/2026"'.encode() for day in days)
    lines = EXPORT.splitlines(keepends=True)
    return lines[0] + b"".join(line for line in lines[1:] if line.startswith(wanted))


def test_statement_rows_outside_the_stored_date_range_are_counted_as_ignored(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    # The export starts on 4 December. The statement's first three rows are older.
    import_file(session, account_id, export_rows_dated(4, 5, 8, 9, 10, 11, 12))

    result = import_file(session, account_id, pdf_of(STATEMENT))

    assert (result.first_date, result.last_date) == (date(2026, 12, 1), date(2026, 12, 12))
    assert (result.rows_total, result.rows_new, result.rows_matched) == (12, 0, 9)
    assert (result.rows_enriched, result.rows_unmatched, result.rows_ignored) == (9, 0, 3)
    assert enriched_columns(reader, account_id) == FIXTURE_ENRICHED[3:]


@pytest.mark.parametrize(
    "export",
    [None, HEADER + b'"19/01/2027","Example Kiosk","-3","97"\n'],
    ids=["nothing stored yet", "an export from another month"],
)
def test_a_statement_with_no_row_inside_the_stored_date_range_is_rejected(
    session: Session, reader: psycopg.Connection, account_id: int, export: bytes | None
) -> None:
    if export is not None:
        import_file(session, account_id, export)
    imports_before = import_count(reader, account_id)

    with pytest.raises(StatementRejected) as rejected:
        import_file(session, account_id, pdf_of(STATEMENT))

    assert "Import the export" in rejected.value.reason
    assert import_count(reader, account_id) == imports_before
    assert [row[2:] for row in enriched_columns(reader, account_id)] == [(None, None)] * (
        1 if export else 0
    )


def twenty_days(without: tuple[int, ...] = ()) -> tuple[bytes, str]:
    """An export and a statement of the same 20 purchases, one a day from 1 January 2027.

    Day 1 costs $1, day 2 costs $2 and so on, from $1,000. The export leaves out
    the days named, and the statement has all 20.
    """
    export_lines: list[bytes] = []
    statement_rows: list[str] = []
    balance = 1000
    for day in range(1, 21):
        balance -= day
        if day not in without:
            export_lines.append(
                f'"{day:02d}/01/2027","Example Shop","-{day}","{balance}"\n'.encode()
            )
        statement_rows.append(
            statement_row(
                f"{day:02d} Jan", [f"EXAMPLE SHOP {day:02d}", CARD], f"{day}.00", f"{balance}.00 CR"
            )
        )
    statement = (
        HEADING
        + balance_line("01 Jan 2027", "OPENING", "1,000.00 CR")
        + "".join(statement_rows)
        + balance_line("20 Jan 2027", "CLOSING", f"{balance}.00 CR")
    )
    return HEADER + b"".join(reversed(export_lines)), statement


def test_a_statement_is_accepted_when_95_percent_of_its_rows_match_and_the_rest_are_left_out(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    export, statement = twenty_days(without=(10,))
    import_file(session, account_id, export)

    result = import_file(session, account_id, pdf_of(statement))

    # 19 of 20 is 95%.
    assert (result.rows_total, result.rows_new, result.rows_matched) == (20, 0, 19)
    assert (result.rows_enriched, result.rows_unmatched, result.rows_ignored) == (19, 1, 0)
    # The unmatched row is not added: a statement never creates a transaction.
    stored = enriched_columns(reader, account_id)
    assert [row[0].day for row in stored] == [day for day in range(1, 21) if day != 10]
    assert all(row[3] == f"EXAMPLE SHOP {row[0].day:02d} {CARD}" for row in stored)


def test_a_statement_is_rejected_when_fewer_than_95_percent_of_its_rows_match(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    export, statement = twenty_days(without=(10, 11))
    import_file(session, account_id, export)

    # 18 of 20 is 90%.
    with pytest.raises(StatementRejected) as rejected:
        import_file(session, account_id, pdf_of(statement))

    assert "95%" in rejected.value.reason
    assert import_count(reader, account_id) == 1
    assert [row[2:] for row in enriched_columns(reader, account_id)] == [(None, None)] * 18


PAGE_HEADER = """\
     MX SAMPLE PERSONA                  Statement 9          (Page {page} of 2)
     1 EXAMPLE STREET                   Account Number    06 2000 12345678
     SAMPLEVILLE NSW 2000               Period    1 Dec 2026 - 3 Dec 2026

"""
MARGIN_CODE = "0000.00000.0.0 ZZ000X0 0000 EX.AMPLE.MARGIN.CODE V00.00.00\n"


def across_a_page_break() -> str:
    """A two-page statement whose first row starts on page 1 and ends on page 2.

    Page 2's header lines, with the name, address and account number, sit in
    the middle of that row, and a margin code is printed beside each page.
    Page 2 is printed seven characters further right, so its header lines
    start where page 1's descriptions did.
    """
    grocer = statement_row(
        "01 Dec",
        ["EXAMPLE GROCER SAMPLEVILLE NS AUS", CARD, "Value Date 28/11/2026"],
        "64.20",
        "777.95 CR",
    )
    first_line, other_lines = grocer.split("\n", 1)
    page_1 = (
        PAGE_HEADER.format(page=1)
        + HEADING
        + balance_line("01 Dec 2026", "OPENING", "842.15 CR")
        + first_line
        + "\n"
        + MARGIN_CODE
    )
    page_2 = (
        PAGE_HEADER.format(page=2)
        + HEADING
        + other_lines
        + statement_row("02 Dec", ["Transfer To Landlord NetBank", "rent"], "620.00", "157.95 CR")
        + balance_line("03 Dec 2026", "CLOSING", "157.95 CR")
    )
    further_right = "".join(f"       {line}\n" if line else "\n" for line in page_2.splitlines())
    return page_1 + "\f" + MARGIN_CODE + further_right


def everything_stored(reader: psycopg.Connection) -> str:
    """Every row of every table in this test file's database, as text."""
    tables = ("accounts", "imports", "transactions")
    return "\n".join(
        str(stored)
        for table in tables
        for (stored,) in reader.execute(f"SELECT t::text FROM {table} t").fetchall()
    )


def test_page_header_lines_inside_a_row_stay_out_of_the_database(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, export_rows_dated(1, 2, 3))

    result = import_file(session, account_id, pdf_of(across_a_page_break()))

    assert (result.rows_total, result.rows_enriched) == (2, 2)
    assert enriched_columns(reader, account_id) == [
        (date(2026, 12, 1), 77795, date(2026, 11, 28), f"EXAMPLE GROCER SAMPLEVILLE NS AUS {CARD}"),
        (date(2026, 12, 2), 15795, None, "Transfer To Landlord NetBank rent"),
        (date(2026, 12, 3), 13795, None, None),
    ]
    stored = everything_stored(reader)
    assert "EXAMPLE GROCER" in stored
    for from_the_header in ("12345678", "06 2000", "PERSONA", "EXAMPLE STREET", "MARGIN"):
        assert from_the_header not in stored


def test_an_account_number_inside_a_raw_description_is_masked_before_saving(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(
        session,
        account_id,
        HEADER
        + b'"20/01/2027","Direct Credit 000003 Example Pty Ltd","5","95"\n'
        + b'"19/01/2027","Transfer To Savings NetBank","-10","90"\n',
    )
    # The header gives the account number as 06 2000 12345678. One row prints it in
    # full, and one prints its last part with no spaces.
    statement = (
        PAGE_HEADER.format(page=1)
        + HEADING
        + balance_line("18 Jan 2027", "OPENING", "100.00 CR")
        + statement_row(
            "19 Jan", ["Transfer To 06 2000 12345678", "NetBank savings"], "10.00", "90.00 CR"
        )
        + statement_row(
            "20 Jan", ["Direct Credit 000003 EXAMPLE PTY LTD", "Ref 0012345678"], "5.00", "95.00 CR"
        )
        + balance_line("20 Jan 2027", "CLOSING", "95.00 CR")
    )

    import_file(session, account_id, pdf_of(statement))

    assert [row[3] for row in enriched_columns(reader, account_id)] == [
        "Transfer To xx xxxx xxxxxxxx NetBank savings",
        "Direct Credit 000003 EXAMPLE PTY LTD Ref 00xxxxxxxx",
    ]
    assert "12345678" not in everything_stored(reader)


def test_the_pdf_goes_through_pdftotext_in_memory_and_nothing_is_written_to_disk(
    session: Session,
    account_id: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A stand-in that notes how it was called and then runs the real pdftotext.
    stand_ins, called = tmp_path / "bin", tmp_path / "called"
    stand_ins.mkdir()
    stand_in = stand_ins / "pdftotext"
    real = shutil.which("pdftotext")
    stand_in.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" > '{called}'\nexec '{real}' \"$@\"\n")
    stand_in.chmod(0o755)
    monkeypatch.setenv("PATH", f"{stand_ins}{os.pathsep}{os.environ['PATH']}")
    # An empty working folder and an empty temporary folder, to see if anything lands in them.
    working, temporary = tmp_path / "working", tmp_path / "temporary"
    working.mkdir()
    temporary.mkdir()
    monkeypatch.chdir(working)
    monkeypatch.setenv("TMPDIR", str(temporary))
    monkeypatch.setattr(tempfile, "tempdir", None)
    import_file(session, account_id, EXPORT)

    result = import_file(session, account_id, pdf_of(STATEMENT))

    assert result.rows_enriched == 12
    # A dash for the input and a dash for the output: the PDF arrives on standard
    # input and the text leaves on standard output, so no file is named.
    assert called.read_text().splitlines() == ["-layout", "-", "-"]
    assert list(working.iterdir()) == []
    assert list(temporary.iterdir()) == []


def test_a_second_statement_covering_the_same_rows_writes_the_same_values_again(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, EXPORT)
    import_file(session, account_id, pdf_of(STATEMENT))
    # The same rows printed in another statement, so the file is not the same file.
    reissued = STATEMENT.replace("Statement 9 ", "Statement 10")
    assert reissued != STATEMENT

    result = import_file(session, account_id, pdf_of(reissued))

    assert result.already_imported is False
    assert (result.rows_total, result.rows_matched, result.rows_enriched) == (12, 12, 12)
    assert enriched_columns(reader, account_id) == FIXTURE_ENRICHED
    assert import_count(reader, account_id) == 3


def test_importing_the_same_statement_file_again_changes_nothing_and_says_so(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, EXPORT)
    import_file(session, account_id, pdf_of(STATEMENT))

    again = import_file(session, account_id, pdf_of(STATEMENT))

    assert again.source == "statement"
    assert again.already_imported is True
    assert (again.first_date, again.last_date) == (date(2026, 12, 1), date(2026, 12, 12))
    assert (again.rows_total, again.rows_new, again.rows_matched) == (12, 0, 12)
    assert (again.rows_enriched, again.rows_unmatched, again.rows_ignored) == (0, 0, 0)
    assert enriched_columns(reader, account_id) == FIXTURE_ENRICHED
    assert import_count(reader, account_id) == 2


def test_a_value_date_outside_the_window_is_counted_and_its_row_is_still_enriched(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, EXPORT)
    # The grocer row posts on 1 December. A purchase a year earlier is not believed.
    odd = STATEMENT.replace("Value Date 28/11/2026", "Value Date 28/11/2025")
    assert odd != STATEMENT

    result = import_file(session, account_id, pdf_of(odd))

    assert (result.rows_enriched, result.value_dates_ignored) == (12, 1)
    (posted, balance, _, raw_description) = FIXTURE_ENRICHED[0]
    assert enriched_columns(reader, account_id) == [
        (posted, balance, None, raw_description),
        *FIXTURE_ENRICHED[1:],
    ]


def statement_records(reader: psycopg.Connection, account_id: int) -> list[tuple[object, ...]]:
    """Each statement import's id and counts: total, matched, enriched, unmatched, ignored."""
    return reader.execute(
        "SELECT id, rows_total, rows_matched, rows_enriched, rows_unmatched, rows_ignored"
        " FROM imports WHERE account_id = %s AND source = 'statement' ORDER BY id",
        (account_id,),
    ).fetchall()


def enriched_by(reader: psycopg.Connection, account_id: int) -> list[object]:
    """The import that enriched each transaction, by posted date then balance."""
    rows = reader.execute(
        "SELECT enriched_by_import FROM transactions WHERE account_id = %s"
        " ORDER BY posted_date, balance_cents",
        (account_id,),
    ).fetchall()
    return [enriched_by_import for (enriched_by_import,) in rows]


def test_the_same_statement_again_enriches_the_rows_stored_since_it_was_first_imported(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    # The first export starts on 4 December, so the statement's first three rows are ignored.
    import_file(session, account_id, export_rows_dated(4, 5, 8, 9, 10, 11, 12))
    statement = pdf_of(STATEMENT)
    import_file(session, account_id, statement)
    assert enriched_columns(reader, account_id) == FIXTURE_ENRICHED[3:]
    # A later export brings in the three older rows.
    import_file(session, account_id, EXPORT)

    again = import_file(session, account_id, statement)

    assert again.already_imported is True
    assert (again.rows_total, again.rows_new, again.rows_matched) == (12, 0, 12)
    # Only the three rows it had not reached before count as enriched this time.
    assert (again.rows_enriched, again.rows_unmatched, again.rows_ignored) == (3, 0, 0)
    assert enriched_columns(reader, account_id) == FIXTURE_ENRICHED
    # The file keeps its one record, which now holds what it has done in all.
    ((statement_import, *counts),) = statement_records(reader, account_id)
    assert counts == [12, 12, 12, 0, 0]
    assert enriched_by(reader, account_id) == [statement_import] * 12
    assert import_count(reader, account_id) == 3


def test_the_same_statement_again_leaves_rows_another_statement_enriched_as_they_are(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, export_rows_dated(4, 5, 8, 9, 10, 11, 12))
    statement = pdf_of(STATEMENT)
    import_file(session, account_id, statement)
    import_file(session, account_id, EXPORT)
    # The same rows printed in another statement reach the three older rows first.
    import_file(session, account_id, pdf_of(STATEMENT.replace("Statement 9 ", "Statement 10")))
    (_, (reissued_import, *_)) = statement_records(reader, account_id)

    again = import_file(session, account_id, statement)

    assert (again.already_imported, again.rows_matched, again.rows_enriched) == (True, 12, 0)
    assert enriched_by(reader, account_id) == [reissued_import] * 12
    ((_, *counts), _) = statement_records(reader, account_id)
    assert counts == [12, 12, 9, 0, 0]


def test_the_same_statement_again_must_still_match_95_percent_of_its_rows(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, export_rows_dated(4, 5, 8, 9, 10, 11, 12))
    statement = pdf_of(STATEMENT)
    import_file(session, account_id, statement)
    # An export of some other history now reaches back to 1 December, so the statement's
    # first three rows are inside the stored dates and match nothing.
    import_file(session, account_id, HEADER + b'"01/12/2026","Example Kiosk","-3","97"\n')
    before = enriched_columns(reader, account_id)
    records_before = statement_records(reader, account_id)

    with pytest.raises(StatementRejected) as rejected:
        import_file(session, account_id, statement)

    assert "95%" in rejected.value.reason
    assert enriched_columns(reader, account_id) == before
    assert statement_records(reader, account_id) == records_before


def test_a_statement_import_is_recorded_by_its_hash_dates_and_counts(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(session, account_id, export_rows_dated(4, 5, 8, 9, 10, 11, 12))
    statement = pdf_of(STATEMENT)

    import_file(session, account_id, statement)

    record = reader.execute(
        "SELECT id, source, sha256, first_date, last_date, rows_total, rows_new, rows_matched,"
        " rows_enriched, rows_unmatched, rows_ignored, gaps FROM imports"
        " WHERE account_id = %s ORDER BY id DESC LIMIT 1",
        (account_id,),
    ).fetchone()
    assert record is not None
    assert record[1:] == (
        "statement",
        hashlib.sha256(statement).hexdigest(),
        date(2026, 12, 1),
        date(2026, 12, 12),
        12,
        0,
        9,
        9,
        0,
        3,
        [],
    )
    # Each enriched transaction names the statement import that enriched it.
    enriched_by = reader.execute(
        "SELECT DISTINCT enriched_by_import FROM transactions WHERE account_id = %s",
        (account_id,),
    ).fetchall()
    assert enriched_by == [(record[0],)]


LETTER = """\
     Dear customer,

     12 Dec Your example rate changes on this day.
"""


@pytest.mark.parametrize(
    "data",
    [pdf_of(LETTER), pdf_of(""), b"%PDF-1.4\nnot really a PDF\n"],
    ids=["a letter", "a blank page", "a broken PDF"],
)
def test_a_pdf_that_is_not_a_statement_is_rejected_and_nothing_is_saved(
    session: Session, reader: psycopg.Connection, account_id: int, data: bytes
) -> None:
    import_file(session, account_id, EXPORT)

    with pytest.raises(UnrecognisedFile):
        import_file(session, account_id, data)

    assert import_count(reader, account_id) == 1
    assert [row[2:] for row in enriched_columns(reader, account_id)] == [(None, None)] * 12


def test_without_pdftotext_installed_a_statement_import_says_what_is_missing(
    session: Session,
    reader: psycopg.Connection,
    account_id: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import_file(session, account_id, EXPORT)
    statement = pdf_of(STATEMENT)
    monkeypatch.setenv("PATH", str(tmp_path))  # an empty folder, so no pdftotext is found

    with pytest.raises(PdftotextMissing) as missing:
        import_file(session, account_id, statement)

    assert "pdftotext" in str(missing.value)
    assert import_count(reader, account_id) == 1


def test_a_figure_printed_after_the_account_number_is_not_taken_as_part_of_it(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    import_file(
        session, account_id, HEADER + b'"19/01/2027","Direct Debit 000001 Example Gym","-10","90"\n'
    )
    # The period is printed on the same line as the account number, after a gap.
    statement = (
        "     Account Number 06 2000 12345678      1 Jan 2027 - 20 Jan 2027\n"
        + HEADING
        + balance_line("18 Jan 2027", "OPENING", "100.00 CR")
        + statement_row(
            "19 Jan", ["Direct Debit 000001 EXAMPLE GYM", "Ref 110011"], "10.00", "90.00 CR"
        )
        + balance_line("20 Jan 2027", "CLOSING", "90.00 CR")
    )

    import_file(session, account_id, pdf_of(statement))

    assert [row[3] for row in enriched_columns(reader, account_id)] == [
        "Direct Debit 000001 EXAMPLE GYM Ref 110011"
    ]


@pytest.mark.parametrize(
    "header_line",
    [
        "     Account Number    06 2000      12345678\n",
        "     Account number 06 2000 12345678\n",
        "     Account Number 06 2000 12345678 1 Jan 2027 - 20 Jan 2027\n",
    ],
    ids=["a wider gap inside the number", "lower case", "the period one space after it"],
)
def test_the_account_number_is_masked_however_the_header_spaces_it(
    session: Session, reader: psycopg.Connection, account_id: int, header_line: str
) -> None:
    import_file(
        session, account_id, HEADER + b'"19/01/2027","Transfer To Savings NetBank","-10","90"\n'
    )
    statement = (
        header_line
        + HEADING
        + balance_line("18 Jan 2027", "OPENING", "100.00 CR")
        + statement_row(
            "19 Jan", ["Transfer To 06 2000 12345678", "SYDNEY 2000"], "10.00", "90.00 CR"
        )
        + balance_line("20 Jan 2027", "CLOSING", "90.00 CR")
    )

    import_file(session, account_id, pdf_of(statement))

    # The postcode shares four digits with the number and is left alone.
    assert [row[3] for row in enriched_columns(reader, account_id)] == [
        "Transfer To xx xxxx xxxxxxxx SYDNEY 2000"
    ]


# One day where the balance returns to $90: Cafe X -$10, a refund +$10, Cafe Y -$10.
# The two cafe rows share a date, an amount and a balance.
KIOSK_LINE = b'"19/01/2027","Example Kiosk","-5","100"\n'
CAFE_X_LINE = b'"20/01/2027","Example Cafe X","-10","90"\n'
REFUND_LINE = b'"20/01/2027","Refund Example Shop","10","100"\n'
CAFE_Y_LINE = b'"20/01/2027","Example Cafe Y","-10","90"\n'
# An export lists the newest row first.
TWIN_DAY = HEADER + CAFE_Y_LINE + REFUND_LINE + CAFE_X_LINE + KIOSK_LINE


@pytest.mark.parametrize(
    "exports",
    [
        [TWIN_DAY],
        # The first download was taken part-way through the day, after Cafe X.
        [HEADER + CAFE_X_LINE + KIOSK_LINE, TWIN_DAY],
    ],
    ids=["both in one export", "one in each of two exports"],
)
def test_two_stored_rows_alike_in_date_amount_and_balance_each_get_their_own_detail(
    session: Session, reader: psycopg.Connection, account_id: int, exports: list[bytes]
) -> None:
    for export in exports:
        import_file(session, account_id, export)
    # A statement lists the oldest row first.
    statement = (
        HEADING
        + balance_line("19 Jan 2027", "OPENING", "105.00 CR")
        + statement_row("19 Jan", ["EXAMPLE KIOSK SYDNEY NS AUS"], "5.00", "100.00 CR")
        + statement_row(
            "20 Jan", ["EXAMPLE CAFE X SYDNEY NS AUS", "Value Date 18/01/2027"], "10.00", "90.00 CR"
        )
        + statement_row("20 Jan", ["Refund EXAMPLE SHOP SYDNEY NS AUS"], "10.00", "100.00 CR")
        + statement_row(
            "20 Jan", ["EXAMPLE CAFE Y SYDNEY NS AUS", "Value Date 19/01/2027"], "10.00", "90.00 CR"
        )
        + balance_line("20 Jan 2027", "CLOSING", "90.00 CR")
    )

    result = import_file(session, account_id, pdf_of(statement))

    assert (result.rows_total, result.rows_enriched) == (4, 4)
    cafes = reader.execute(
        "SELECT description, purchase_date, raw_description FROM transactions"
        " WHERE account_id = %s AND description LIKE 'Example Cafe%%' ORDER BY description",
        (account_id,),
    ).fetchall()
    assert cafes == [
        ("Example Cafe X", date(2027, 1, 18), "EXAMPLE CAFE X SYDNEY NS AUS"),
        ("Example Cafe Y", date(2027, 1, 19), "EXAMPLE CAFE Y SYDNEY NS AUS"),
    ]
