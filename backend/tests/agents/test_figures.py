"""Which amounts reach the screen, however the text arrives."""

import itertools

import pytest
from pydantic import JsonValue

from budgie.agents.figures import Gate, looked_up, typed, wrong

ALLOWED = {21240, 3240, 18000, 123450, 50, 3000000, 150000}


def shown(pieces: list[str]) -> str:
    gate = Gate(ALLOWED)
    return "".join([gate.feed(p) for p in pieces]) + gate.finish()


@pytest.mark.parametrize(
    "text",
    [
        "Yes, with $32.40 left.",
        "You have **$212.40** until 4 December 2026, so $180 fits.",
        "It is $1,234.50, or $1234.50, over 14 days.",
        "It fits: $180.00",
        "A $ sign alone, 3 coffees and 12.50% are fine. AUD is the currency.",
        "You are $-32.40 (-$32.40) short.",
        "180 dollars, or AUD 180, plus 50 cents.",
        "On 2026-11-25 you made 2 purchases at 7-Eleven, item 4.",
        "Eating out: $32.40 - 3 purchases, and $180 and 2 coffees.",
        "That is 12.50 per cent of $180, or 12.50 percent.",
        "$180 to $212.40, or 180$.",
        "It was $32.40 - 25/11/2026, and $180 on 4 December.",
        "A $30k car, or 30k, or $30 thousand, or 1.5k dollars.",
    ],
)
def test_allowed_text_arrives_whole_at_every_split(text: str) -> None:
    assert not wrong(text, ALLOWED)
    for i, j in itertools.combinations(range(len(text) + 1), 2):
        assert shown([text[:i], text[i:j], text[j:]]) == text
    assert shown(list(text)) == text


@pytest.mark.parametrize(
    ("text", "figure"),
    [
        ("You have $212.41 left.", "212.41"),
        ("You have $2124.00 left.", "2124"),
        ("You have $212 left.", "212"),
        ("You have $212.4 left.", "212.4"),
        ("You have $ 99 left.", "99"),
        ("You have $**99** left.", "99"),
        ("You have **$**99 left.", "99"),
        ("You have $180k left.", "180k"),
        ("You have $180 thousand left.", "180 thousand"),
        ("You have 99 dollars left.", "99"),
        ("You have 99 bucks left.", "99"),
        ("You have 99 cents left.", "99"),
        ("You have AUD 99 left.", "99"),
        ("You have 99.95 left.", "99.95"),
        ("You have $1,23.40 left.", "1,23.40"),
        ("You have $32.40, not $32.45", "32.45"),
        ("You have $18", "18"),
        ("You have 99 thousand dollars left.", "99"),
        ("You have 99 k dollars left.", "99"),
        ("You have 99 thousand-dollar notes.", "99"),
        ("You have 2k left.", "2k"),
        ("You have 99$ left.", "99"),
        ("You have $1.55k left.", "1.55k"),
        ("You have $30,000k left.", "30,000k"),
        ("You have 30 thousand cents left.", "30 thousand"),
        ("You have 30k Cents left.", "30k"),
        ("Between $32.40 and 43.", "43"),
        ("It is $32.40-99.", "99"),
        ("It is $32.40 to 99", "99"),
    ],
)
def test_a_wrong_amount_never_appears_at_any_split(text: str, figure: str) -> None:
    assert wrong(text, ALLOWED)
    for i, j in itertools.combinations(range(len(text) + 1), 2):
        assert figure not in shown([text[:i], text[i:j], text[j:]])
    output = shown(list(text))
    assert figure not in output
    # Not even its first digits.
    assert output == text[: len(output)] and len(output) <= text.index(figure)


def test_only_a_whole_amount_in_a_result_counts() -> None:
    rows: JsonValue = [{"amount": "$42.00", "name": "Refund $45.00 Sample"}]
    result: JsonValue = {"rows": rows, "over": "-$3.10"}
    assert looked_up([result, 7, None]) == {4200, 310}


def test_amounts_typed_in_the_message_count_with_or_without_a_dollar_sign() -> None:
    assert 18000 in typed("Can I afford a $180 jacket?")
    assert 18050 in typed("what about 180.50?")
    assert 150000 in typed("or 1.5k") and 150000 in typed("$1,500")
    assert 20260000 not in typed("from 2026-11-25")
    assert not typed("anything left?")
    assert typed("just 50 cents") == {50}


def test_dates_and_lengths_of_time_are_not_amounts() -> None:
    assert not typed("the last 30 days of 2026")
    assert not typed("since 4 December 2025, or November 25, or the 3rd, 2 weeks, 15%")
    assert typed("can I afford $2026 in 2026?") == {202600}
    assert typed("can I afford 2000?") == {200000}
