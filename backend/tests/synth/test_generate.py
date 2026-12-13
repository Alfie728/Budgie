"""The synthetic generator, through `synth.generate` only (decision 71).

Every row it writes is invented. The round trip goes through `ledger.import_file`,
so the generator and the importer prove each other.
"""

import json
import re
import subprocess
from calendar import FRIDAY, MONDAY, SUNDAY, THURSDAY, TUESDAY
from collections import Counter
from datetime import date
from itertools import pairwise

import psycopg
import pytest
from sqlalchemy.orm import Session

from budgie.ledger import import_file, parse_csv
from budgie.synth import RealProfileRefused, TrueEvent, generate

SEED = 7


def test_the_same_seed_gives_the_same_bytes() -> None:
    first = generate(seed=SEED, profile="synthetic")

    assert generate(seed=SEED, profile="synthetic").files() == first.files()
    assert generate(seed=SEED + 1, profile="synthetic").files() != first.files()


# Dollars as the bank writes them: no trailing zero after the point, and no point
# for whole dollars. `-20`, `-7.5` and `31.45`, never `-20.00` or `-7.50`.
DOLLARS = r'"-?\d+(\.\d?[1-9])?"'
EXPORT_LINE = re.compile(rf'"\d\d/\d\d/\d{{4}}","[^"]+",{DOLLARS},{DOLLARS}\n')


def test_the_export_is_in_netbanks_exact_dialect() -> None:
    export = generate(seed=SEED, profile="synthetic").export

    header, *lines = export.decode().splitlines(keepends=True)
    assert header == '"Transaction Date","Description","Amount","Balance"\n'
    assert lines
    for line in lines:
        assert EXPORT_LINE.fullmatch(line), line

    # Newest first, and each row's balance is the next row's balance plus its amount.
    rows = parse_csv(export)
    dates = [row.posted_date for row in rows]
    assert dates == sorted(dates, reverse=True)
    for newer, older in pairwise(rows):
        assert newer.balance_cents == older.balance_cents + newer.amount_cents


def test_card_purchases_post_with_the_real_lag_and_nothing_posts_on_a_sunday_or_monday() -> None:
    events = generate(seed=SEED, profile="synthetic").answer_key

    assert all(event.posted_date.weekday() not in (SUNDAY, MONDAY) for event in events)
    assert all(event.posted_date == event.purchase_date for event in events if event.kind != "card")
    assert {event.kind for event in events} >= {"card", "transfer", "pay", "direct-debit"}

    # A purchase on a Tuesday posts one to four days later with no weekend in the way,
    # so its lag is the bank's own: two days about half the time, three a quarter.
    lags = [
        (event.posted_date - event.purchase_date).days
        for event in events
        if event.kind == "card" and event.purchase_date.weekday() == TUESDAY
    ]
    assert len(lags) > 100
    assert 0.40 < lags.count(2) / len(lags) < 0.60
    assert 0.17 < lags.count(3) / len(lags) < 0.33
    assert set(lags) <= {1, 2, 3, 4, 7}  # five days from a Tuesday is a Sunday


Stored = tuple[date, str, int, date | None]


def stored_rows(reader: psycopg.Connection, account_id: int) -> list[Stored]:
    """Each stored transaction as posted date, description, amount and purchase date."""
    rows = reader.execute(
        "SELECT posted_date, description, amount_cents, purchase_date, raw_description"
        " FROM transactions WHERE account_id = %s",
        (account_id,),
    ).fetchall()
    assert all(raw_description for *_, raw_description in rows), "a row was not enriched"
    return sorted(row[:4] for row in rows)


def as_stored(events: list[TrueEvent]) -> list[Stored]:
    """What the answer key says should be stored. Only card purchases print a Value Date."""
    return sorted(
        (
            event.posted_date,
            event.description,
            event.amount_cents,
            event.purchase_date if event.kind == "card" else None,
        )
        for event in events
    )


def test_a_generated_export_and_its_statements_import_with_every_card_purchase_enriched(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    generated = generate(seed=SEED, profile="synthetic")

    exported = import_file(session, account_id, generated.export)
    assert exported.rows_new == exported.rows_total == len(generated.answer_key)
    assert exported.gaps == []

    assert len(generated.statements) == 24  # one a month for two years
    for statement in generated.statements:
        result = import_file(session, account_id, statement.pdf)
        assert result.source == "statement"
        assert result.rows_enriched == result.rows_total > 0
        assert (result.rows_unmatched, result.rows_ignored, result.value_dates_ignored) == (0, 0, 0)
        assert result.gaps == []

    assert stored_rows(reader, account_id) == as_stored(generated.answer_key)


def pdftotext(pdf: bytes) -> list[list[str]]:
    """The statement's pages, each a list of lines, as `pdftotext -layout` reads them."""
    done = subprocess.run(["pdftotext", "-layout", "-", "-"], input=pdf, capture_output=True)
    assert done.returncode == 0
    return [page.split("\n") for page in done.stdout.decode().split("\f") if page.strip()]


ROW_START = re.compile(r" *\d\d [A-Z][a-z]{2} ")


def test_each_statement_is_a_real_pdf_with_a_made_up_holder_margin_codes_and_a_split_row() -> None:
    generated = generate(seed=SEED, profile="synthetic")
    pages = [page for statement in generated.statements for page in pdftotext(statement.pdf)]

    assert all(statement.pdf.startswith(b"%PDF-") for statement in generated.statements)
    for page in pages:
        text = "\n".join(page)
        assert "MX ROBIN EXAMPLE" in text
        assert "12 SAMPLE PARADE" in text
        assert re.search(r"Account Number +06 2999 40112233", text)
        assert re.search(r"^0000\.00000\.0\.0 ZZ000X0", text, re.MULTILINE)  # the margin code

    # A row crosses a page break when a page's first line under the heading is not the
    # start of a row.
    def first_under_heading(page: list[str]) -> str:
        heading = next(i for i, line in enumerate(page) if "Date Transaction" in line)
        return next(line for line in page[heading + 1 :] if line.strip())

    assert any(not ROW_START.match(first_under_heading(page)) for page in pages)


def test_a_statement_prints_a_value_date_only_when_it_differs_from_the_posted_date() -> None:
    generated = generate(seed=SEED, profile="synthetic")
    text = "\n".join(
        line
        for statement in generated.statements
        for page in pdftotext(statement.pdf)
        for line in page
    )

    differing = [e for e in generated.answer_key if e.purchase_date != e.posted_date]
    assert 0 < len(differing) < len(generated.answer_key)
    assert text.count("Value Date") == len(differing)


def test_an_as_of_date_gives_the_files_a_user_would_have_that_day() -> None:
    monday = date(2026, 3, 2)
    generated = generate(seed=SEED, as_of=monday, profile="synthetic")
    full = generate(seed=SEED, profile="synthetic")

    rows = parse_csv(generated.export)
    assert max(row.posted_date for row in rows) == date(2026, 2, 28)  # the Saturday before
    assert generated.answer_key == [e for e in full.answer_key if e.posted_date <= monday]
    # A statement arrives once its month is over.
    assert [s.start for s in generated.statements][-1] == date(2026, 2, 1)
    assert generated.statements == full.statements[: len(generated.statements)]


def test_exports_for_successive_mondays_overlap_and_import_with_no_duplicates(
    session: Session, reader: psycopg.Connection, account_id: int
) -> None:
    first = generate(seed=SEED, as_of=date(2026, 3, 2), profile="synthetic").export
    second = generate(seed=SEED, as_of=date(2026, 3, 9), profile="synthetic")

    import_file(session, account_id, first)
    result = import_file(session, account_id, second.export)

    assert result.rows_matched == len(parse_csv(first))
    assert result.rows_new == result.rows_total - result.rows_matched > 0
    assert result.gaps == []
    count = reader.execute(
        "SELECT count(*) FROM transactions WHERE account_id = %s", (account_id,)
    ).fetchone()
    assert count == (len(second.answer_key),)


def test_the_answer_key_lists_every_true_event_with_its_purchase_date_and_label() -> None:
    generated = generate(seed=SEED, profile="synthetic")

    truth = json.loads(generated.files()["truth.json"])

    assert truth["as_of"] == "2026-11-30"
    assert len(truth["events"]) == len(parse_csv(generated.export))
    assert {"purchase_date", "posted_date", "kind", "label", "description", "amount_cents"} <= set(
        truth["events"][0]
    )
    assert [TrueEvent.model_validate(e, strict=False) for e in truth["events"]] == (
        generated.answer_key
    )


def labelled(events: list[TrueEvent], label: str) -> list[TrueEvent]:
    return [event for event in events if event.label == label]


def test_the_persona_is_paid_every_second_friday_and_pays_rent_by_transfer_with_a_memo() -> None:
    events = generate(seed=SEED, profile="synthetic").answer_key

    pay = labelled(events, "income")
    assert len(pay) == 52
    assert {(e.kind, e.purchase_date.weekday(), e.amount_cents) for e in pay} == {
        ("pay", FRIDAY, pay[0].amount_cents)
    }
    assert {(b.purchase_date - a.purchase_date).days for a, b in pairwise(pay)} == {14}

    rent = labelled(events, "rent")
    assert len(rent) == 52
    assert {(e.kind, e.description, e.amount_cents) for e in rent} == {
        ("transfer", "Transfer To Example Realty NetBank rent", rent[0].amount_cents)
    }


def test_the_persona_plants_three_habits() -> None:
    events = generate(seed=SEED, profile="synthetic").answer_key

    delivery = labelled(events, "habit: food delivery")
    assert {e.purchase_date.weekday() for e in delivery} == {THURSDAY, SUNDAY}
    assert len(delivery) > 150
    assert len({e.description for e in labelled(events, "habit: tea")}) > 10
    assert len(labelled(events, "habit: fast food")) > 100


def test_the_persona_has_monthly_subscriptions_and_one_rises_in_price() -> None:
    events = generate(seed=SEED, profile="synthetic").answer_key

    by_merchant: dict[str, list[TrueEvent]] = {}
    for event in labelled(events, "subscription"):
        by_merchant.setdefault(event.description, []).append(event)

    assert len(by_merchant) >= 3
    for charges in by_merchant.values():
        assert len(charges) == 24  # one a month
        assert len({(e.purchase_date.year, e.purchase_date.month) for e in charges}) == 24
    prices = [Counter(e.amount_cents for e in charges) for charges in by_merchant.values()]
    assert sorted(len(price) for price in prices) == [1] * (len(prices) - 1) + [2]


def test_the_persona_plants_a_holiday_week_and_a_weekly_charge_as_decoys() -> None:
    events = generate(seed=SEED, profile="synthetic").answer_key

    holiday = labelled(events, "decoy: holiday week")
    assert len(holiday) == 5
    days = sorted(e.purchase_date for e in holiday)
    assert (days[-1] - days[0]).days < 7
    assert len({e.description for e in holiday}) > 1

    weekly = labelled(events, "decoy: weekly charge")
    assert len(weekly) > 100
    assert len({(e.kind, e.description, e.amount_cents) for e in weekly}) == 1
    assert {(b.purchase_date - a.purchase_date).days for a, b in pairwise(weekly)} == {7}


def test_the_persona_buys_two_identical_coffees_on_one_day_and_a_twin_pair() -> None:
    generated = generate(seed=SEED, profile="synthetic")
    rows = parse_csv(generated.export)

    coffees = labelled(generated.answer_key, "awkward: identical coffees")
    assert len(coffees) == 2
    assert (
        len({(e.purchase_date, e.posted_date, e.description, e.amount_cents) for e in coffees}) == 1
    )

    # Rows alike in date, amount and balance pair up oldest with oldest (decision 74).
    # Their descriptions and purchase dates differ, so the round trip shows the pairing.
    twins = Counter((row.posted_date, row.amount_cents, row.balance_cents) for row in rows)
    assert [count for count in twins.values() if count > 1] == [2]
    planted = labelled(generated.answer_key, "awkward: twin rows")
    assert len(planted) == 3  # a purchase, its refund, then another purchase
    spent = [e for e in planted if e.amount_cents < 0]
    assert len({e.description for e in spent}) == len({e.purchase_date for e in spent}) == 2


def test_the_persona_has_a_description_with_a_comma() -> None:
    generated = generate(seed=SEED, profile="synthetic")

    with_comma = labelled(generated.answer_key, "awkward: comma")
    assert with_comma and all("," in e.description for e in with_comma)
    assert any("," in row.description for row in parse_csv(generated.export))


def test_the_persona_moves_money_to_and_from_its_own_savings_account() -> None:
    generated = generate(seed=SEED, profile="synthetic")

    own = labelled(generated.answer_key, "awkward: own account")
    assert {e.kind for e in own} == {"transfer"}
    assert any(e.amount_cents < 0 for e in own) and any(e.amount_cents > 0 for e in own)
    # Pay beyond what the fortnight needs goes to savings, so the everyday balance
    # stays the size of a real one.
    balances = [row.balance_cents for row in parse_csv(generated.export)]
    assert max(balances) < 600000


def test_one_large_one_off_overdraws_the_account_and_one_fee_follows() -> None:
    generated = generate(seed=SEED, profile="synthetic")
    events = generated.answer_key

    (one_off,) = labelled(events, "awkward: large one-off")
    assert one_off.kind == "card"
    others = [e.amount_cents for e in events if e.kind == "card" and e != one_off]
    assert one_off.amount_cents < 10 * min(others)

    (fee,) = labelled(events, "awkward: overdraw fee")
    assert fee.kind == "fee"
    overdrawn = sorted(
        row.posted_date for row in parse_csv(generated.export) if row.balance_cents < 0
    )
    assert overdrawn[0] == one_off.posted_date == fee.posted_date
    assert (overdrawn[-1] - overdrawn[0]).days < 7  # savings cover it within the week


def test_the_generator_refuses_to_run_on_the_real_profile() -> None:
    with pytest.raises(RealProfileRefused, match="real profile"):
        generate(seed=SEED, profile="real")


@pytest.mark.parametrize("as_of", [date(2024, 11, 30), date(2026, 12, 1)])
def test_an_as_of_date_outside_the_two_years_is_refused(as_of: date) -> None:
    with pytest.raises(ValueError, match="1 Dec 2024 to 30 Nov 2026"):
        generate(seed=SEED, as_of=as_of, profile="synthetic")
