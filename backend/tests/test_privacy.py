"""Which numbers are hidden before anything is sent. Every number here is invented."""

import pytest
from pydantic import JsonValue

from budgie.privacy import HIDDEN, mask, mask_all


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("My BSB is 123-456", f"My BSB is {HIDDEN}"),
        ("bsb 123 456 acct 1234 5678.", f"bsb {HIDDEN} acct {HIDDEN}."),
        ("123-456 12345678", HIDDEN),
        ("123 - 456 - 12345678", HIDDEN),
        ("card 4000 1234 5678 9010 please", f"card {HIDDEN} please"),
        ("4000-1234-5678-9010", HIDDEN),
        ("4000.1234.5678.9010", HIDDEN),
        ("4000123456789010", HIDDEN),
        ("Sample Shop Card xx1234", f"Sample Shop Card {HIDDEN}"),
        ("Card **** 1234", f"Card {HIDDEN}"),
        ("account no. 4321 was charged", f"account no. {HIDDEN} was charged"),
        ("Account number is 98765", f"Account number is {HIDDEN}"),
        ("Direct Debit 552019 Example Gym", f"Direct Debit {HIDDEN} Example Gym"),
        ("12345678 on 2026-11-25", f"{HIDDEN} on 2026-11-25"),
        ("4000/1234/5678/9010", HIDDEN),
        ("4000\u20091234\u20095678\u20099010", HIDDEN),
        ("4000\u202f1234\u202f5678\u202f9010", HIDDEN),
        ("my account (4321)", f"my account ({HIDDEN})"),
        ("accounts 98765 and more", f"accounts {HIDDEN} and more"),
        ("account number\n98765", f"account number\n{HIDDEN}"),
        ("$ 06200012345678", f"$ {HIDDEN}"),
        ("$4000123456789010", f"${HIDDEN}"),
    ],
)
def test_account_bsb_and_card_numbers_are_hidden(text: str, hidden: str) -> None:
    assert mask(text) == hidden
    assert mask(hidden) == hidden


@pytest.mark.parametrize(
    "text",
    [
        "Can I afford a $180 jacket?",
        "Is $250000 or $1,250,000.00 enough?",
        "It was 100000.00 in total",
        "What did I spend from 2026-11-01 to 2026-11-30?",
        "2026-11-20 2026-12-03",
        "Between 25-11-2026 and 3-12-2026",
        "Compare 2025 - 2026 for me",
        "7-Eleven 2345 on 25/11/2026",
        "What did I spend on my card in 2025?",
        "On my card 2026-11-25",
        "On 25-11-26, 25.11.26, 25/11/26, 25.11.2026 or 25 11 2026",
        "25/11/2026 - 30/11/2026",
        "My account has 3 bills this month",
        "Dinner for Pat Example, 12 Sample Parade",
    ],
)
def test_amounts_dates_names_and_addresses_stay(text: str) -> None:
    assert mask(text) == text


def test_every_text_inside_a_result_is_covered() -> None:
    result: JsonValue = {"rows": [{"memo": "to 123-456", "amount": "$12.00"}], "count": 123456}
    assert mask_all(result) == {
        "rows": [{"memo": f"to {HIDDEN}", "amount": "$12.00"}],
        "count": 123456,
    }
