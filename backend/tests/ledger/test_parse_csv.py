from datetime import date
from itertools import pairwise
from pathlib import Path

import pytest
from pydantic import ValidationError

from budgie.ledger import ExportRow, parse_csv

FIXTURES = Path(__file__).parents[1] / "fixtures"


def test_the_export_fixture_gives_12_rows_in_integer_cents_with_a_valid_balance_chain() -> None:
    rows = parse_csv((FIXTURES / "netbank_12_rows.csv").read_bytes())

    assert len(rows) == 12
    for row in rows:
        assert type(row.amount_cents) is int
        assert type(row.balance_cents) is int

    newest, oldest = rows[0], rows[-1]
    assert newest.posted_date == date(2026, 12, 12)
    assert newest.description == "Transfer To Savings NetBank"
    assert (newest.amount_cents, newest.balance_cents) == (-30000, 191275)
    assert oldest.posted_date == date(2026, 12, 1)
    assert oldest.description == "Example Grocer (Sampleville)"
    assert (oldest.amount_cents, oldest.balance_cents) == (-6420, 77795)

    for before, row in pairwise(reversed(rows)):
        assert before.balance_cents + row.amount_cents == row.balance_cents


AWKWARD_EXPORT = (
    b'"Transaction Date","Description","Amount","Balance"\n'
    b'"18/12/2026","Example Cafe (Sydney)","-7.5","-1.15"\n'
    b'"17/12/2026","Transfer To A Friend CommBank App dinner, drinks","-20","6.35"\n'
    b'"16/12/2026","Refund Example Grocer (Sampleville)","31.45","26.35"\n'
    b'"15/12/2026","Example Kiosk","-4.35","-5.1"\n'
)


def test_a_description_containing_a_comma_is_kept_whole() -> None:
    rows = parse_csv(AWKWARD_EXPORT)

    assert rows[1].description == "Transfer To A Friend CommBank App dinner, drinks"
    assert (rows[1].amount_cents, rows[1].balance_cents) == (-2000, 635)


def test_a_negative_balance_is_read() -> None:
    rows = parse_csv(AWKWARD_EXPORT)

    assert [row.balance_cents for row in rows] == [-115, 635, 2635, -510]


def test_amounts_with_mixed_decimals_become_exact_cents() -> None:
    rows = parse_csv(AWKWARD_EXPORT)

    # -4.35 and -1.15 are the figures a float gets wrong: 4.35 * 100 is 434.99999999999994.
    assert [row.amount_cents for row in rows] == [-750, -2000, 3145, -435]


def test_a_parsed_row_can_be_given_as_json() -> None:
    rows = parse_csv((FIXTURES / "netbank_12_rows.csv").read_bytes())

    assert rows[-1].model_dump(mode="json") == {
        "posted_date": "2026-12-01",
        "description": "Example Grocer (Sampleville)",
        "amount_cents": -6420,
        "balance_cents": 77795,
    }


@pytest.mark.parametrize("amount", [7.5, "750", None], ids=["a fraction", "text", "nothing"])
def test_a_row_is_refused_when_its_amount_is_not_whole_cents(amount: object) -> None:
    with pytest.raises(ValidationError):
        ExportRow.model_validate(
            {
                "posted_date": date(2026, 12, 1),
                "description": "Example Kiosk",
                "amount_cents": amount,
                "balance_cents": 100,
            }
        )
