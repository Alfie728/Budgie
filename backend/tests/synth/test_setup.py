"""The public file-to-plan path. No setup answer comes from the answer key."""

from datetime import date

import pytest
from sqlalchemy.orm import Session

from budgie import categorise, ledger, llm, money, synth
from budgie.cycles.calendar import Rhythm

FIRST = date(2026, 11, 16)
LAST = date(2026, 11, 25)


@pytest.fixture(autouse=True)
def invented_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDGIE_OWNER_NAME", "Robin Example")
    monkeypatch.setenv("BUDGIE_OWNER_ADDRESS", "12 Sample Parade")


def round_trip(session: Session, account: int, persona: Rhythm) -> money.Overview:
    first = synth.generate(7, FIRST, profile="synthetic", persona=persona)
    later = synth.generate(7, LAST, profile="synthetic", persona=persona)
    assert not ledger.import_file(session, account, first.export).gaps
    synth.setup(session, account, persona, FIRST)
    session.commit()
    original = money.plan(session, account, FIRST)
    assert original and original.cycle.settings.rhythm == persona
    session.commit()
    corrected = {"weekly": "Sample Bean", "monthly": "Sample Lift", "fortnightly": "Example Grocer"}
    previous = None
    for repeat in range(2):
        result = ledger.import_file(session, account, later.export)
        assert result.already_imported == bool(repeat)
        if not repeat:
            assert result.rows_new > 0 and result.rows_matched > 0
        assert not categorise.run(session, account, llm.Scripted([])).pending
        before = money.overview(session, account, LAST)
        session.commit()
        statement = ledger.import_file(session, account, later.statements[-1].pdf)
        assert statement.rows_enriched == (0 if repeat else statement.rows_total)
        assert not categorise.run(session, account, llm.Scripted([])).pending
        after = money.overview(session, account, LAST)
        assert after == before and not after.missing
        assert money.plan(session, account, FIRST) == original
        rows = ledger.movements(session, account)
        purchases = [r for r in rows if r.merchant == corrected[persona]]
        assert any(r.posted_date > FIRST for r in purchases)
        assert all(r.source == "user" for r in purchases)
        saved = [r for r in rows if r.category == "savings"]
        assert saved and all(r.source == "user" for r in saved)
        if previous:
            assert previous == after
        previous = after
        session.commit()
    assert previous
    return previous


def figures(result: money.Overview) -> dict[str, tuple[int | None, int, int | None]]:
    return {
        slug: (line.planned, line.actual, line.difference) for slug, line in result.lines.items()
    }


def test_weekly_files_to_confirmed_plan(session: Session, account_id: int) -> None:
    result = round_trip(session, account_id, "weekly")
    assert figures(result) == {
        "rent_or_mortgage": (40000, 40000, 0),
        "groceries": (14000, 0, 14000),
        "eating_out": (9000, 522, 8478),
        "utilities": (4000, 0, 4000),
        "other": (0, 0, 0),
    }
    assert (result.income, result.saved, result.target) == (100000, 35000, 35000)
    assert result.safe_to_spend and result.safe_to_spend.remaining == 22478
    assert result.next_payday == date(2026, 12, 1)
    # $13,356.01 less the $260 quarterly water bill due 29 Nov, and $257.64 to
    # spend: the remaining $224.78 plus one day of the next $230 week.
    cash = result.projection
    assert cash and (cash.closing, cash.charges, cash.flexible) == (1335601, 26000, 25764)
    assert cash.balance == 1283837


def test_monthly_files_to_confirmed_plan_and_low_cash(session: Session, account_id: int) -> None:
    result = round_trip(session, account_id, "monthly")
    assert figures(result) == {
        "rent_or_mortgage": (150000, 150000, 0),
        "rideshare_and_taxi": (18000, 10290, 7710),
        "car_insurance_and_registration": (4500, 54000, -49500),
        "shopping": (10000, -9000, 19000),
        "other": (0, 0, 0),
    }
    # The cycle starts on the 31 Oct payday, so that pay funds November.
    assert (result.start, result.end) == (date(2026, 10, 31), date(2026, 11, 30))
    assert (result.income, result.saved, result.target) == (320000, 151773, 130000)
    # $3,200 less $1,300 saving, $1,500 rent, $45 reserve and $12.90 spent.
    assert result.safe_to_spend and result.safe_to_spend.remaining == 34210
    assert result.next_payday == date(2026, 11, 30)
    # The cycle ends at payday, so all $267.10 left to spend falls before it.
    # $167.10 less $267.10 is -$100, $200 short of the $100 buffer. The 22 Nov
    # registration has posted, so it is not deducted again.
    cash = result.projection
    assert cash and (cash.charges, cash.flexible) == (0, 26710)
    assert (cash.balance, cash.gap) == (-10000, 20000)
    # On 16 Nov the dated registration is still to come: $759.57 less the
    # $540 bill and $319.57 to spend gives the same -$100.
    early = money.overview(session, account_id, FIRST).projection
    assert early and (early.closing, early.charges, early.flexible) == (75957, 54000, 31957)
    assert early.balance == -10000


def test_friday_files_to_confirmed_plan(session: Session, account_id: int) -> None:
    result = round_trip(session, account_id, "fortnightly")
    assert figures(result) == {
        "rent_or_mortgage": (78000, 78000, 0),
        "fitness": (2990, 1495, 1495),
        "groceries": (25000, 6322, 18678),
        "eating_out": (30000, 12648, 17352),
        "subscriptions": (4000, 0, 4000),
        "other": (0, 0, 0),
    }
    assert (result.income, result.saved, result.target) == (241560, 115000, 100000)
    assert result.safe_to_spend and result.safe_to_spend.remaining == 41600
    assert result.next_payday == date(2026, 12, 4)
    # Closing $771.44 less one gym debit and $400.30 still planned.
    assert result.projection and result.projection.balance == 35619
