"""Posted examples for decisions 117–119. All amounts are cents."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from budgie import categorise, ledger, money, recurring

MONDAY = date(2026, 3, 2)
DAY = timedelta(days=1)
PAY = "Salary Sample Studio"
SHOP = "Sample Shop"
Entry = tuple[int, str, int]


def upload(session: Session, account: int, entries: list[Entry], closing: int = 200000) -> None:
    lines = ['"Transaction Date","Description","Amount","Balance"']
    for offset, name, cents in sorted(entries, reverse=True):
        day = MONDAY + offset * DAY
        lines.append(
            f'"{day:%d/%m/%Y}","{name}","{Decimal(cents) / 100:.2f}","{Decimal(closing) / 100:.2f}"'
        )
        closing -= cents
    ledger.import_file(session, account, "\n".join(lines).encode())
    categorise.run(session, account)


def approve(session: Session, account: int, choices: money.Choices, target: int) -> None:
    for item in recurring.detect(session, account, MONDAY).items:
        recurring.confirm(session, account, item)
    draft = money.propose(session, account, MONDAY, choices)
    approval = money.review(draft, money.Selection(target=target, buffer=10000))
    money.confirm(session, account, approval)


@pytest.mark.parametrize(("spent", "carry", "left"), [(38000, -8000, 22000), (22000, 8000, 38000)])
def test_one_cheque_funds_two_weeks_without_changing_either_budget(
    session: Session, account_id: int, spent: int, carry: int, left: int
) -> None:
    entries = [(d, PAY, 180000) for d in (-28, -14, 0, 14)] + [(1, SHOP, -spent)]
    upload(session, account_id, entries)
    approve(
        session,
        account_id,
        money.Choices(rhythm="weekly", income=90000, amounts={"uncategorised": 30000}),
        target=60000,
    )
    first, second, third = [
        money.overview(session, account_id, MONDAY + i * DAY) for i in (6, 7, 14)
    ]
    line = first.lines["uncategorised"]
    assert (line.planned, line.actual, line.difference) == (30000, spent, carry)
    assert second.lines["uncategorised"].planned == 30000
    assert (first.income, second.income, third.income) == (180000, 0, 180000)
    assert first.safe_to_spend and first.safe_to_spend.remaining == carry
    safe = second.safe_to_spend
    assert safe and (safe.available, safe.carry, safe.remaining) == (90000, carry, left)
    assert second.next_payday == MONDAY + 14 * DAY
    assert third.safe_to_spend and third.safe_to_spend.remaining == 30000
    upload(session, account_id, entries)
    assert money.overview(session, account_id, MONDAY + 7 * DAY) == second


def test_monthly_budget_waits_for_each_cheque_and_keeps_the_third_separate(
    session: Session, account_id: int
) -> None:
    upload(session, account_id, [(d, PAY, 180000) for d in (-28, -14, 0, 14, 28)])
    approve(session, account_id, money.Choices(rhythm="monthly", income=360000), target=210000)
    first, second, extra = [
        money.overview(session, account_id, MONDAY + i * DAY) for i in (0, 14, 28)
    ]
    assert first.safe_to_spend and first.safe_to_spend.remaining == -30000
    assert second.safe_to_spend and second.safe_to_spend.remaining == 150000
    assert (extra.income, extra.extra_pay) == (540000, 180000)
    assert extra.safe_to_spend and extra.safe_to_spend.remaining == 150000


def test_late_pay_releases_no_money_until_receipt_then_allocates_every_cent(
    session: Session, account_id: int
) -> None:
    upload(session, account_id, [(d, PAY, 120001) for d in (-28, -14, 0, 16)])
    approve(session, account_id, money.Choices(rhythm="weekly", income=60000), target=10000)
    waiting, paid, following = [
        money.overview(session, account_id, MONDAY + i * DAY) for i in (14, 16, 21)
    ]
    assert waiting.safe_to_spend and waiting.safe_to_spend.remaining == -10000
    assert paid.safe_to_spend and following.safe_to_spend
    (share,) = paid.safe_to_spend.shares
    assert (share.start, share.end, share.available) == (
        MONDAY + 16 * DAY,
        MONDAY + 21 * DAY,
        50000,
    )
    assert following.safe_to_spend.available == 70001
    assert following.safe_to_spend.remaining == 100001


def test_payday_inside_a_week_keeps_both_shares_and_spending_but_ends_carry(
    session: Session, account_id: int
) -> None:
    entries = [(d, PAY, 140000) for d in (-40, -26, -12, 2, 16)]
    upload(session, account_id, entries + [(15, SHOP, -5000)])
    approve(session, account_id, money.Choices(rhythm="weekly", income=70000), target=50000)
    before, after = [
        money.overview(session, account_id, MONDAY + i * DAY).safe_to_spend for i in (15, 16)
    ]
    assert before and after
    assert (before.available, before.carry, before.spent) == (20000, 40000, 5000)
    assert (after.available, after.carry, after.remaining) == (70000, 0, 15000)


@pytest.mark.parametrize(("closing", "gap"), [(72000, 6000), (78000, 0)])
def test_cash_before_payday_protects_only_outstanding_savings_and_unpaid_bills(
    session: Session, account_id: int, closing: int, gap: int
) -> None:
    entries = [(d, PAY, 100000) for d in (-28, -14, 0)]
    for d in (-38, -24, -10):
        entries += [(d, "Sample Rent", -20000), (d, "Sample Cover", -12000)]
    entries += [(1, "Transfer To Pot NetBank", -12000), (2, "Transfer From Pot NetBank", 2000)]
    upload(session, account_id, entries, closing)
    rows = ledger.movements(session, account_id)
    for name, category in [("Sample Rent", "rent_or_mortgage"), ("Sample Cover", "utilities")]:
        categorise.correct(
            session, account_id, next(r.id for r in rows if r.merchant == name), category
        )
    categorise.correct(session, account_id, rows[-1].id, "savings", scope="destination")
    choices = money.Choices(
        income=100000,
        annual={"utilities": 52000},
        amounts={"eating_out": 2500, "groceries": 18500},
        speeds={"groceries": "months"},
    )
    approve(session, account_id, choices, target=25000)
    result = money.overview(session, account_id, MONDAY + 2 * DAY)
    assert (result.income, result.saved, result.target) == (100000, 10000, 25000)
    safe = result.safe_to_spend
    assert safe and (safe.fixed, safe.reserve, safe.remaining) == (20000, 2000, 53000)
    cash = result.projection
    assert cash and (cash.closing, cash.charges, cash.saving, cash.flexible) == (
        closing,
        32000,
        15000,
        21000,
    )
    assert (cash.balance, cash.buffer, cash.gap) == (closing - 68000, 10000, gap)
    assert cash.uncovered == 0
    assert [(cut.slug, cut.cents) for cut in cash.cuts] == (
        [("eating_out", 2500), ("rent_or_mortgage", 3500)] if gap else []
    )


def test_a_scheduled_flexible_charge_is_counted_once_even_across_two_cycles(
    session: Session, account_id: int
) -> None:
    entries = [(d, PAY, 180000) for d in (-28, -14, 0)]
    entries += [(d, "Sample Club", -12000) for d in (-18, -11, -4, 3)]
    entries += [(2, SHOP, -10000)]
    upload(session, account_id, entries, closing=0)
    club = next(r for r in ledger.movements(session, account_id) if r.merchant == "Sample Club")
    categorise.correct(session, account_id, club.id, "fitness")
    approve(
        session,
        account_id,
        money.Choices(
            rhythm="weekly", income=90000, amounts={"fitness": 30000}, kinds={"fitness": "flexible"}
        ),
        target=60000,
    )
    before, posted, following = [
        money.overview(session, account_id, MONDAY + day * DAY).projection for day in (2, 3, 7)
    ]
    assert before and posted and following
    # Two $300 weeks, $100 already spent, two $120 charges inside the allowance.
    assert (before.charges, before.flexible, before.saving) == (24000, 26000, 120000)
    assert (posted.charges, posted.flexible, posted.balance) == (12000, 26000, before.balance)
    # The unused $80 carries forward.
    assert (following.charges, following.flexible, following.saving) == (12000, 26000, 60000)
    # The line caps cuts at $300. The $80 carry has no approved line.
    assert following.uncovered == 78000


def test_incomplete_evidence_keeps_known_figures_and_withholds_affected_recommendations(
    session: Session, account_id: int
) -> None:
    upload(session, account_id, [(d, PAY, 180000) for d in (-28, -14, 0)])
    missing = money.overview(session, account_id, MONDAY)
    assert missing.missing == ("plan",) and missing.safe_to_spend is None
    assert missing.projection is None and missing.last_posted == MONDAY

    approve(session, account_id, money.Choices(income=180000), target=50000)
    # A different opening balance in the later export breaks the chain.
    upload(session, account_id, [(4, SHOP, -500)], closing=140000)
    result = money.overview(session, account_id, MONDAY + 6 * DAY)
    assert result.gaps == (ledger.Gap(after=MONDAY, before=MONDAY + 4 * DAY),)
    assert result.missing == ("gap",) and result.last_posted == MONDAY + 4 * DAY
    assert result.safe_to_spend is None and result.projection is None
    assert result.lines["other"].actual == 500


def test_budget_without_a_confirmed_payer_does_not_invent_a_payday(
    session: Session, account_id: int
) -> None:
    upload(session, account_id, [(0, SHOP, -1000)])
    approve(
        session,
        account_id,
        money.Choices(
            income=80000, payday=MONDAY, rhythm="weekly", amounts={"uncategorised": 12000}
        ),
        target=30000,
    )
    result = money.overview(session, account_id, MONDAY)
    assert "payday" in result.missing and result.next_payday is None
    assert result.safe_to_spend is None and result.projection is None


def test_a_closed_loop_without_a_known_opening_only_withholds_the_projection(
    session: Session, account_id: int
) -> None:
    upload(
        session,
        account_id,
        [(d, name, value) for d in (-28, -14, 0) for name, value in [(PAY, 80000), (SHOP, -80000)]],
    )
    approve(
        session,
        account_id,
        money.Choices(income=80000, amounts={"uncategorised": 50000}),
        target=30000,
    )
    result = money.overview(session, account_id, MONDAY)
    assert result.safe_to_spend and result.safe_to_spend.remaining == -30000
    assert "closing_balance" in result.missing and result.projection is None


@pytest.mark.parametrize("shorter_first", [False, True])
def test_a_change_of_cycle_neither_reuses_nor_loses_an_existing_cheque(
    session: Session, account_id: int, shorter_first: bool
) -> None:
    upload(session, account_id, [(d, PAY, 140000) for d in (-28, -14, 0, 14, 28)])
    first = money.Choices(
        rhythm="weekly" if shorter_first else "monthly", income=70000 if shorter_first else 280000
    )
    approve(session, account_id, first, target=0)
    next_choices = money.Choices(
        rhythm="monthly" if shorter_first else "weekly", income=280000 if shorter_first else 70000
    )
    draft = money.propose(session, account_id, MONDAY, next_choices)
    money.confirm(session, account_id, money.review(draft, money.Selection(target=0, buffer=10000)))
    after = money.overview(session, account_id, draft.cycle.start).safe_to_spend
    assert after
    if shorter_first:
        # March 9 still has the second half of March 2's cheque to release.
        assert (after.available, after.carry) == (70000, 70000)
    else:
        # April 1 starts a short week. March 30's cheque was already counted in March.
        assert (after.available, after.carry) == (0, 0)


def test_a_gap_in_week_one_withholds_week_two_carry_until_repaired(
    session: Session, account_id: int
) -> None:
    pay = [(d, PAY, 180000) for d in (-28, -14, 0)]
    upload(session, account_id, pay)
    approve(session, account_id, money.Choices(rhythm="weekly", income=90000), target=60000)
    upload(session, account_id, [(4, SHOP, -5000)], closing=162000)
    day = MONDAY + 7 * DAY
    result = money.overview(session, account_id, day)
    assert result.gaps and result.safe_to_spend is None and result.projection is None
    upload(session, account_id, [(2, SHOP, -33000)], closing=167000)
    repaired = money.overview(session, account_id, day)
    assert (
        not repaired.gaps and repaired.safe_to_spend and repaired.safe_to_spend.remaining == 22000
    )


def test_an_early_payment_covers_the_matched_payday(session: Session, account_id: int) -> None:
    upload(session, account_id, [(d, PAY, 150000) for d in (-28, -14, 0, 13)])
    approve(session, account_id, money.Choices(rhythm="weekly", income=75000), target=0)
    early = money.overview(session, account_id, MONDAY + DAY * 13)
    assert early.next_payday == MONDAY + DAY * 28
    assert early.safe_to_spend and early.safe_to_spend.shares[-1].available == 10000
    following = money.overview(session, account_id, MONDAY + DAY * 14)
    assert following.safe_to_spend and following.safe_to_spend.available == 70000


def test_a_large_scheduled_debit_does_not_erase_another_lines_allowance(
    session: Session, account_id: int
) -> None:
    entries = [(d, PAY, 100000) for d in (-28, -14, 0)]
    entries += [(d, "Zed Club", -10000) for d in (-40, -26, -12)]
    entries += [(d, "Ace Power", -8000) for d in (-38, -24, -10)]
    upload(session, account_id, entries, closing=0)
    rows = ledger.movements(session, account_id)
    for name, slug in [("Zed Club", "fitness"), ("Ace Power", "utilities")]:
        categorise.correct(
            session, account_id, next(r.id for r in rows if r.merchant == name), slug
        )
    approve(
        session,
        account_id,
        money.Choices(
            income=100000,
            amounts={"fitness": 4000, "groceries": 10000},
            kinds={"fitness": "flexible"},
            speeds={"fitness": "next_bill"},
        ),
        target=0,
    )
    cash = money.overview(session, account_id, MONDAY).projection
    assert cash and (cash.charges, cash.flexible) == (18000, 10000)
    assert [cut.slug for cut in cash.cuts] == ["groceries", "fitness", "utilities"]


def test_last_years_registration_suggests_a_yearly_bill_with_a_typed_date(
    session: Session, account_id: int
) -> None:
    roads = "Direct Debit 000555 Mock Roads"
    upload(session, account_id, [(-361, roads, -52000)] + [(d, PAY, 180000) for d in (-28, -14, 0)])
    paid = next(r for r in ledger.movements(session, account_id) if r.merchant == "Mock Roads")
    categorise.correct(session, account_id, paid.id, "car_insurance_and_registration")
    choices = money.Choices(rhythm="weekly", income=90000)
    for item in recurring.detect(session, account_id, MONDAY).items:
        recurring.confirm(session, account_id, item)
    draft = money.propose(session, account_id, MONDAY, choices)
    (line,) = (line for line in draft.lines if line.slug == "car_insurance_and_registration")
    # Last year's charge posted on 6 March 2025. The bank now says the 7th.
    suggested = line.suggested
    assert suggested and (suggested.next_due, suggested.amount) == (date(2026, 3, 6), 52000)
    with pytest.raises(ValueError, match="after the upload"):
        recurring.confirm(session, account_id, suggested, due=MONDAY)
    recurring.confirm(session, account_id, suggested, due=MONDAY + 5 * DAY)
    approve(session, account_id, choices, target=60000)
    approved = money.plan(session, account_id, MONDAY)
    assert approved and approved.lines["car_insurance_and_registration"].kind == "reserve"
    assert approved.lines["car_insurance_and_registration"].amount == 1000
    before = money.overview(session, account_id, MONDAY)
    assert before.projection and before.projection.charges == 52000
    upload(session, account_id, [(5, roads, -52000)], closing=148000)
    after = money.overview(session, account_id, MONDAY + 5 * DAY)
    assert after.projection and after.projection.charges == 0


def test_overview_includes_unresolved_debits_even_before_the_next_tagging_run(
    session: Session, account_id: int
) -> None:
    upload(session, account_id, [(d, PAY, 180000) for d in (-28, -14, 0)])
    approve(
        session, account_id, money.Choices(income=180000, amounts={"other": 30000}), target=150000
    )
    ledger.import_file(
        session,
        account_id,
        b'"Transaction Date","Description","Amount","Balance"\n'
        b'"03/03/2026","Unknown shop","-35","1965"\n',
    )
    result = money.overview(session, account_id, MONDAY + DAY)
    assert result.safe_to_spend and result.safe_to_spend.remaining == 26500
    assert result.model_dump()["lines"]["other"]["difference"] == 26500


def test_secondary_weekly_income_does_not_reset_the_primary_cheques_carry(
    session: Session, account_id: int
) -> None:
    entries = [(d, PAY, 180000) for d in (-28, -14, 0)]
    entries += [(d, "Salary Sample Side", 10000) for d in (-14, -7, 0, 7)]
    upload(session, account_id, entries + [(1, SHOP, -48000)])
    primary = next(
        i for i in recurring.detect(session, account_id, MONDAY).items if i.rhythm == "fortnightly"
    )
    approve(
        session,
        account_id,
        money.Choices(
            primary=primary.merchant_id,
            rhythm="weekly",
            income=100000,
            amounts={"uncategorised": 40000},
        ),
        target=60000,
    )
    second = money.overview(session, account_id, MONDAY + DAY * 7)
    assert second.next_payday == MONDAY + DAY * 14 and second.income == 10000
    safe = second.safe_to_spend
    assert safe and (safe.available, safe.carry, safe.remaining) == (100000, -8000, 32000)
