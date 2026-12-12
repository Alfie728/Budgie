"""Reading a statement's text, as `pdftotext -layout` gives it. No database."""

from datetime import date
from pathlib import Path

import pytest

from budgie.ledger import StatementRejected, UnrecognisedFile, parse_statement

FIXTURES = Path(__file__).parents[1] / "fixtures"
STATEMENT = (FIXTURES / "statement_12_rows.txt").read_text()


def test_the_statement_fixture_gives_12_rows_with_signs_purchase_dates_and_raw_descriptions() -> (
    None
):
    rows = parse_statement(STATEMENT)

    assert [
        (row.posted_date.day, row.amount_cents, row.balance_cents, row.raw_description)
        for row in rows
    ] == [
        (1, -6420, 77795, "EXAMPLE GROCER SAMPLEVILLE NS AUS Card xx1234"),
        (2, -62000, 15795, "Transfer To Landlord NetBank rent"),
        (3, -2000, 13795, "Direct Debit 000001 EXAMPLE STREAMING EXS-0099"),
        (4, 215000, 228795, "Direct Credit 000002 EXAMPLE PTY LTD Salary"),
        (4, -2890, 225905, "EXAMPLE EATS SYDNEY NS AUS Card xx1234"),
        (5, -750, 225155, "EXAMPLE CAFE SYDNEY NS AUS Card xx1234"),
        (5, -750, 224405, "EXAMPLE CAFE SYDNEY NS AUS Card xx1234"),
        (8, -680, 223725, "SQ *EXAMPLE TEA HOUSE MOCKFORD NS AUS Card xx1234"),
        (9, 3145, 226870, "Refund EXAMPLE GROCER SAMPLEVILLE NS AUS Card xx1234"),
        (10, -4000, 222870, "Transfer To A Friend CommBank App dinner, drinks"),
        (11, -1595, 221275, "EXAMPLE BURGER MOCKFORD NS AUS Card xx1234"),
        (12, -30000, 191275, "Transfer To Savings NetBank"),
    ]
    assert {(row.posted_date.year, row.posted_date.month) for row in rows} == {(2026, 12)}
    # A purchase date only where the statement prints a Value Date.
    assert [row.purchase_date for row in rows] == [
        date(2026, 11, 28),
        None,
        None,
        None,
        date(2026, 12, 2),
        date(2026, 12, 3),
        date(2026, 12, 3),
        date(2026, 12, 6),
        None,
        None,
        date(2026, 12, 9),
        None,
    ]
    # No Value Date is left out: each is used, or the row prints none.
    assert not any(row.value_date_ignored for row in rows)
    # It reconciles: $842.15 opening, plus every row, is the $1,912.75 closing balance.
    assert 84215 + sum(row.amount_cents for row in rows) == 191275


ONE_PURCHASE = """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     20 Jan EXAMPLE KIOSK SYDNEY NS AUS
            Card xx1234
            Value Date {value_date}                        4.00                  96.00 CR
     20 Jan 2027 CLOSING BALANCE                                               96.00 CR
"""


@pytest.mark.parametrize(
    ("value_date", "purchase_date"),
    [
        ("20/01/2027", date(2027, 1, 20)),
        ("06/01/2027", date(2027, 1, 6)),
        ("05/01/2027", None),
        ("21/01/2027", None),
        ("20/01/2026", None),
        ("31/02/2027", None),
    ],
    ids=[
        "the posted date itself",
        "14 days before",
        "15 days before",
        "the day after",
        "a year before",
        "no such day",
    ],
)
def test_a_value_date_is_the_purchase_date_only_when_0_to_14_days_before_the_posted_date(
    value_date: str, purchase_date: date | None
) -> None:
    (row,) = parse_statement(ONE_PURCHASE.format(value_date=value_date))

    assert row.posted_date == date(2027, 1, 20)
    assert row.purchase_date == purchase_date
    # A Value Date left out is flagged, so an import can count it.
    assert row.value_date_ignored is (purchase_date is None)
    # Used or not, the Value Date is not part of the raw description.
    assert row.raw_description == "EXAMPLE KIOSK SYDNEY NS AUS Card xx1234"


def test_a_dated_line_that_never_reaches_a_balance_is_dropped_as_a_notice() -> None:
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     19 Jan EXAMPLE KIOSK SYDNEY NS AUS                  4.00                  96.00 CR
     20 Jan Please note that the example fee changes
            on 1 February. See the enclosed guide.
     21 Jan EXAMPLE BAKERY SYDNEY NS AUS                 6.00                  90.00 CR
     22 Jan This notice is the last thing on the page.
     22 Jan 2027 CLOSING BALANCE                                               90.00 CR
"""
    )

    assert [(row.posted_date, row.amount_cents, row.raw_description) for row in rows] == [
        (date(2027, 1, 19), -400, "EXAMPLE KIOSK SYDNEY NS AUS"),
        (date(2027, 1, 21), -600, "EXAMPLE BAKERY SYDNEY NS AUS"),
    ]


def test_the_year_comes_from_the_opening_balance_line_and_rolls_over_from_december_to_january() -> (
    None
):
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     28 Dec 2026 OPENING BALANCE                                              100.00 CR
     30 Dec EXAMPLE KIOSK SYDNEY NS AUS
            Card xx1234
            Value Date 28/12/2026                        4.00                  96.00 CR
     02 Jan EXAMPLE BAKERY SYDNEY NS AUS
            Card xx1234
            Value Date 30/12/2026                        6.00                  90.00 CR
     04 Jan Transfer From A Friend                                  10.00     100.00 CR
     05 Jan 2027 CLOSING BALANCE                                              100.00 CR
"""
    )

    assert [(row.posted_date, row.purchase_date) for row in rows] == [
        (date(2026, 12, 30), date(2026, 12, 28)),
        (date(2027, 1, 2), date(2026, 12, 30)),
        (date(2027, 1, 4), None),
    ]


def test_a_statement_is_rejected_when_the_balance_movement_and_the_printed_amount_disagree() -> (
    None
):
    # The balance falls by $4.00 and the row prints $4.50.
    with pytest.raises(StatementRejected) as rejected:
        parse_statement(
            """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     19 Jan EXAMPLE KIOSK SYDNEY NS AUS                  4.50                  96.00 CR
     19 Jan 2027 CLOSING BALANCE                                               96.00 CR
"""
        )

    assert "printed amount" in rejected.value.reason
    assert rejected.value.reason in str(rejected.value)
    # The message shows nothing from the row.
    for part_of_the_row in ("KIOSK", "4.50", "96.00", "100.00"):
        assert part_of_the_row not in str(rejected.value)


@pytest.mark.parametrize(
    "last_line",
    [
        "     19 Jan 2027 CLOSING BALANCE                                               95.00 CR\n",
        "",
    ],
    ids=["another closing balance", "no closing balance"],
)
def test_a_statement_is_rejected_when_its_rows_do_not_add_up_to_the_closing_balance(
    last_line: str,
) -> None:
    # $100.00 opening less $4.00 is $96.00.
    with pytest.raises(StatementRejected) as rejected:
        parse_statement(
            """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     19 Jan EXAMPLE KIOSK SYDNEY NS AUS                  4.00                  96.00 CR
"""
            + last_line
        )

    assert "closing balance" in rejected.value.reason
    for part_of_the_row in ("KIOSK", "4.00", "96.00", "95.00"):
        assert part_of_the_row not in str(rejected.value)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Dear customer,\n\n     12 Dec Your example rate changes on this day.\n",
        "     Date Transaction                                   Debit     Credit       Balance\n"
        "     19 Jan EXAMPLE KIOSK SYDNEY NS AUS                  4.00                  96.00 CR\n",
    ],
    ids=["empty", "a letter", "no opening balance"],
)
def test_text_with_no_opening_balance_is_not_a_statement(text: str) -> None:
    with pytest.raises(UnrecognisedFile):
        parse_statement(text)


# The first row starts on page 1 and ends on page 2, with page 2's header lines in the
# middle of it and a margin code beside it. Page 2 is printed seven characters further
# right, so its header lines start where page 1's descriptions did.
ACROSS_A_PAGE_BREAK = """\
     MX SAMPLE PERSONA                  Statement 9          (Page 1 of 2)
     1 EXAMPLE STREET                   Account Number    06 2000 12345678
     SAMPLEVILLE NSW 2000               Period    1 Dec 2026 - 3 Dec 2026

     Date Transaction                                   Debit     Credit       Balance
     01 Dec 2026 OPENING BALANCE                                              842.15 CR
     01 Dec EXAMPLE GROCER SAMPLEVILLE NS AUS
0000.00000.0.0 ZZ000X0 0000 EX.AMPLE.MARGIN.CODE V00.00.00
            Card xx1234
\f            MX SAMPLE PERSONA                  Statement 9          (Page 2 of 2)
            1 EXAMPLE STREET                   Account Number    06 2000 12345678
            SAMPLEVILLE NSW 2000               Period    1 Dec 2026 - 3 Dec 2026

            Date Transaction                                   Debit     Credit       Balance
                   Value Date 28/11/2026                       64.20                 777.95 CR
            02 Dec Transfer To Landlord NetBank
                   rent                                       620.00                 157.95 CR
            03 Dec 2026 CLOSING BALANCE                                              157.95 CR
\f"""


def test_header_lines_in_the_middle_of_a_row_that_crosses_a_page_break_are_dropped() -> None:
    rows = parse_statement(ACROSS_A_PAGE_BREAK)

    assert [
        (row.posted_date, row.purchase_date, row.amount_cents, row.raw_description) for row in rows
    ] == [
        (
            date(2026, 12, 1),
            date(2026, 11, 28),
            -6420,
            "EXAMPLE GROCER SAMPLEVILLE NS AUS Card xx1234",
        ),
        (date(2026, 12, 2), None, -62000, "Transfer To Landlord NetBank rent"),
    ]


def test_an_overdrawn_balance_is_read_as_negative() -> None:
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                                3.00 CR
     19 Jan EXAMPLE KIOSK SYDNEY NS AUS                  4.50                   1.50 DR
     20 Jan Overdrawn Fee                               15.00                  16.50 DR
     21 Jan Transfer From A Friend                                  20.00       3.50 CR
     21 Jan 2027 CLOSING BALANCE                                                3.50 CR
"""
    )

    assert [(row.amount_cents, row.balance_cents) for row in rows] == [
        (-450, -150),
        (-1500, -1650),
        (2000, 350),
    ]


def test_a_statement_with_a_date_that_does_not_exist_is_rejected() -> None:
    with pytest.raises(StatementRejected) as rejected:
        parse_statement(
            """\
     Date Transaction                                   Debit     Credit       Balance
     18 Feb 2027 OPENING BALANCE                                              100.00 CR
     30 Feb EXAMPLE KIOSK SYDNEY NS AUS                  4.00                  96.00 CR
     30 Feb 2027 CLOSING BALANCE                                               96.00 CR
"""
        )

    assert "date" in rejected.value.reason


def test_a_value_date_printed_with_a_colon_is_read_the_same_way() -> None:
    (row,) = parse_statement(
        ONE_PURCHASE.replace("Value Date {value_date} ", "Value Date: 18/01/2027")
    )

    assert row.purchase_date == date(2027, 1, 18)
    assert row.raw_description == "EXAMPLE KIOSK SYDNEY NS AUS Card xx1234"


def test_a_notice_dated_in_an_earlier_month_does_not_roll_the_year_over() -> None:
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Dec 2026 OPENING BALANCE                                              100.00 CR
     19 Dec EXAMPLE KIOSK SYDNEY NS AUS                  4.00                  96.00 CR
     01 Nov Please note that the example fee changed
            on this day.
     21 Dec EXAMPLE BAKERY SYDNEY NS AUS                 6.00                  90.00 CR
     22 Dec 2026 CLOSING BALANCE                                               90.00 CR
"""
    )

    assert [row.posted_date for row in rows] == [date(2026, 12, 19), date(2026, 12, 21)]


def test_a_row_and_its_lines_may_sit_one_character_either_side_of_their_column() -> None:
    # The second row starts one character left of the date column and the third one
    # character right. The first row's other lines are one character either side of
    # the description column.
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     20 Jan EXAMPLE KIOSK SYDNEY NS AUS
           Card xx1234
             Value Date 18/01/2027                       4.00                  96.00 CR
    21 Jan EXAMPLE BAKERY SYDNEY NS AUS                  6.00                  90.00 CR
      22 Jan Transfer From A Friend                                 10.00     100.00 CR
     22 Jan 2027 CLOSING BALANCE                                              100.00 CR
"""
    )

    assert [
        (row.posted_date, row.purchase_date, row.amount_cents, row.raw_description) for row in rows
    ] == [
        (date(2027, 1, 20), date(2027, 1, 18), -400, "EXAMPLE KIOSK SYDNEY NS AUS Card xx1234"),
        (date(2027, 1, 21), None, -600, "EXAMPLE BAKERY SYDNEY NS AUS"),
        (date(2027, 1, 22), None, 1000, "Transfer From A Friend"),
    ]


def test_a_line_two_characters_from_the_description_column_is_dropped() -> None:
    (row,) = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     20 Jan EXAMPLE KIOSK SYDNEY NS AUS
          1 EXAMPLE STREET
              SAMPLEVILLE NSW 2000
            Card xx1234                                  4.00                  96.00 CR
     20 Jan 2027 CLOSING BALANCE                                               96.00 CR
"""
    )

    assert row.raw_description == "EXAMPLE KIOSK SYDNEY NS AUS Card xx1234"


def test_a_row_may_end_on_a_line_that_holds_only_its_figures() -> None:
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     20 Jan EXAMPLE KIOSK SYDNEY NS AUS
            Card xx1234
                                                         4.00                  96.00 CR
     21 Jan EXAMPLE CAFE SYDNEY NS AUS                   6.00                  90.00 CR
     21 Jan 2027 CLOSING BALANCE                                               90.00 CR
"""
    )

    assert [(row.posted_date.day, row.amount_cents, row.raw_description) for row in rows] == [
        (20, -400, "EXAMPLE KIOSK SYDNEY NS AUS Card xx1234"),
        (21, -600, "EXAMPLE CAFE SYDNEY NS AUS"),
    ]


def test_a_credit_ending_on_a_figures_only_line_is_not_lost_into_the_debit_after_it() -> None:
    # Dropping the credit's last line would leave the balance moving by $10 at the cafe
    # row, the same size as its printed amount, so the statement would pass with the
    # credit missing and the cafe read as money in.
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     20 Jan Transfer From A Friend NetBank
                                                                   20.00     120.00 CR
     21 Jan EXAMPLE CAFE SYDNEY NS AUS                  10.00                 110.00 CR
     21 Jan 2027 CLOSING BALANCE                                              110.00 CR
"""
    )

    assert [(row.posted_date.day, row.amount_cents, row.balance_cents) for row in rows] == [
        (20, 2000, 12000),
        (21, -1000, 11000),
    ]


def test_a_figures_only_line_under_no_open_row_is_dropped() -> None:
    # A carried-forward line sits between two complete rows and belongs to neither.
    rows = parse_statement(
        """\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                              100.00 CR
     20 Jan EXAMPLE KIOSK SYDNEY NS AUS                   4.00                  96.00 CR
                                                         4.00                  96.00 CR
     21 Jan EXAMPLE CAFE SYDNEY NS AUS                   6.00                  90.00 CR
     21 Jan 2027 CLOSING BALANCE                                               90.00 CR
"""
    )

    assert [(row.posted_date.day, row.amount_cents) for row in rows] == [(20, -400), (21, -600)]


@pytest.mark.parametrize(
    ("opening", "amount", "balance", "closing"),
    [
        ("$100.00 CR", "$4.00", "$96.00 CR", "$96.00 CR"),
        ("$100.00 CR", " 4.00", "$96.00 CR", "$96.00 CR"),
        (" 100.00 CR", "$4.00", " 96.00 CR", " 96.00 CR"),
    ],
    ids=["on every figure", "on the balances only", "on the amount only"],
)
def test_a_figure_may_be_printed_with_a_dollar_sign(
    opening: str, amount: str, balance: str, closing: str
) -> None:
    (row,) = parse_statement(
        f"""\
     Date Transaction                                   Debit     Credit       Balance
     18 Jan 2027 OPENING BALANCE                                             {opening}
     20 Jan EXAMPLE KIOSK SYDNEY NS AUS                  {amount}                 {balance}
     20 Jan 2027 CLOSING BALANCE                                              {closing}
"""
    )

    assert (row.amount_cents, row.balance_cents) == (-400, 9600)
    assert row.raw_description == "EXAMPLE KIOSK SYDNEY NS AUS"


def test_a_parsed_statement_row_can_be_given_as_json() -> None:
    rows = parse_statement(STATEMENT)

    assert rows[0].model_dump(mode="json") == {
        "posted_date": "2026-12-01",
        "purchase_date": "2026-11-28",
        "value_date_ignored": False,
        "raw_description": "EXAMPLE GROCER SAMPLEVILLE NS AUS Card xx1234",
        "amount_cents": -6420,
        "balance_cents": 77795,
    }
