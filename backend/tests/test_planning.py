"""Worked histories, in cents. Only the posted movements are input to setup."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from budgie import accounts, categorise, cycles, ledger, money, recurring, synth

Entry = tuple[date, str, int]


def history(session: Session, account: int, entries: list[Entry]) -> list[ledger.Movement]:
    balance = 1000000
    lines = []
    for day, name, cents in sorted(entries):
        balance += cents
        lines.append(
            f'"{day:%d/%m/%Y}","{name}","{Decimal(cents) / 100:.2f}","{Decimal(balance) / 100:.2f}"'
        )
    header = '"Transaction Date","Description","Amount","Balance"\n'
    ledger.import_file(session, account, (header + "\n".join(reversed(lines))).encode())
    categorise.run(session, account)
    return ledger.movements(session, account)


def test_month_end_survives_leap_february_and_shifted_card_postings(
    session: Session, account_id: int
) -> None:
    dates = [date(2024, 1, 31), date(2024, 2, 29), date(2024, 4, 4), date(2024, 4, 30)]
    history(session, account_id, [(d, "Sample Cinema", -1200) for d in dates])
    (bill,) = recurring.detect(session, account_id, date(2024, 5, 1)).items
    assert bill.rhythm == "monthly"
    assert bill.last == dates[-1] and bill.next_due == date(2024, 5, 31)
    assert bill.amount == 1200 and not bill.confirmed
    assert bill.missed == ()


def test_quarterly_bill_is_fitted_over_a_year(session: Session, account_id: int) -> None:
    dates = [date(2025, 11, 29), date(2026, 2, 28), date(2026, 5, 30), date(2026, 8, 29)]
    history(session, account_id, [(d, "Direct Debit 000777 Mock Water", -26000) for d in dates])
    (bill,) = recurring.detect(session, account_id, date(2026, 11, 16)).items
    assert (bill.rhythm, bill.amount, bill.next_due) == ("quarterly", 26000, date(2026, 11, 29))
    assert bill.missed == ()
    # By mid-March only two bills have posted, too few for any rhythm.
    assert not recurring.detect(session, account_id, date(2026, 3, 15)).items


def test_fit_uses_whole_occurrences_and_amounts_by_pair_and_direction(
    session: Session, account_id: int
) -> None:
    start = date(2026, 1, 5)
    rent = "Transfer To Pat Example NetBank rent"
    rows = [(start + timedelta(weeks=i), rent, -50000) for i in (0, 1, 3, 4)]
    rows += [
        (start + timedelta(weeks=2), rent.replace("rent", "meal"), -50000),
        (start + timedelta(weeks=2), rent.replace("To", "From"), 50000),
    ]
    for i in range(5):
        day = start + timedelta(weeks=i)
        rows.extend(
            [
                (day, "Direct Debit 000001 Sample Club", -1000 if i < 4 else -1200),
                (day, "Sample Shop", -500 * (i + 1)),
                (day, "Salary Sample Works", 100000 if i < 3 else 160000),
            ]
        )
    history(session, account_id, rows)
    report = recurring.detect(session, account_id, start + timedelta(weeks=5, days=2))
    items = {i.name: i for i in report.items}
    assert set(items) == {"Pat Example", "Sample Club", "Sample Works"}
    bill = items["Pat Example"]
    assert bill.rhythm == "weekly" and bill.memo == "rent"
    assert bill.missed == (date(2026, 1, 19),)
    assert bill.next_due == date(2026, 2, 9)  # still inside the posting window
    assert items["Sample Works"].kind == "income" and items["Sample Works"].amount == 100000
    assert items["Sample Club"].amount == 1000
    assert not recurring.detect(session, account_id, date(2026, 8, 1)).items


def test_confirmation_survives_a_price_rise_and_a_missing_bill(
    session: Session, account_id: int
) -> None:
    start = date(2026, 1, 2)
    rows = history(
        session,
        account_id,
        [
            (
                start + timedelta(weeks=2 * i),
                "Direct Debit 000123 Example Stream",
                -1500 if i < 4 else -1900,
            )
            for i in range(6)
        ]
        + [(date(2026, 4, 15), "Sample Coffee", -100)],
    )
    categorise.correct(session, account_id, rows[0].id, "subscriptions")
    (item,) = recurring.detect(session, account_id, date(2026, 2, 14)).items
    assert item.kind == "subscription" and item.rhythm == "fortnightly"
    recurring.confirm(session, account_id, item)
    options = money.Choices(payday=start, rhythm="fortnightly", income=100000)
    draft = money.propose(session, account_id, item.as_of, options)
    money.confirm(
        session, account_id, money.review(draft, money.Selection(target=15000, buffer=5000))
    )
    session.commit()
    (updated,) = recurring.detect(session, account_id, date(2026, 4, 15)).items
    approved = money.plan(session, account_id, updated.as_of)
    assert approved and approved.amounts["subscriptions"] == 1500 and approved.target == 15000
    assert updated.confirmed and updated.amount == 1500 and updated.new_price == 1900
    assert updated.missed == (date(2026, 3, 27), date(2026, 4, 10))
    assert updated.next_due == date(2026, 4, 24)
    assert list(updated.dates(date(2026, 4, 1), date(2026, 5, 1))) == [
        date(2026, 4, 10),
        date(2026, 4, 24),
    ]


def test_setup_prompts_leave_one_offs_and_round_transfers_for_the_user(
    session: Session, account_id: int
) -> None:
    d = date(2026, 2, 1)
    rows = history(
        session,
        account_id,
        [
            (d, "Transfer To Future NetBank invest", -4500),
            (d, "Example Sofa", -100000),
            *[(d + timedelta(weeks=i), "Salary Example", 100000) for i in range(4)],
            *[(d + timedelta(weeks=i), "Transfer To Pocket NetBank", -5000) for i in range(4)],
        ],
    )
    end = d + timedelta(weeks=3)
    report = recurring.detect(session, account_id, end)
    assert report.one_offs == (rows[0].id,)
    assert set(report.destinations) == {rows[3].id, rows[2].id}
    assert ledger.movements(session, account_id)[0].category == "uncategorised"
    categorise.correct(session, account_id, rows[0].id, "excluded", scope="transaction")
    categorise.correct(session, account_id, rows[2].id, "savings", scope="destination")
    categorise.correct(session, account_id, rows[3].id, "own_account_transfer", scope="destination")
    after = recurring.detect(session, account_id, end)
    assert not after.destinations and not after.one_offs
    assert len(after.items) == 1


def test_schedule_changes_only_after_the_current_cycle(session: Session, account_id: int) -> None:
    day = date(2024, 2, 16)
    weekly = cycles.Settings(rhythm="weekly", payday=day, buffer=10000)
    cycles.configure(session, account_id, day, weekly)
    assert cycles.at(session, account_id, day).start == date(2024, 2, 12)
    # A monthly cycle starts on its payday. The 31st falls on 29 February in 2024.
    monthly = cycles.Settings(rhythm="monthly", payday=date(2024, 1, 31), buffer=20000)
    transition = cycles.configure(session, account_id, day, monthly)
    assert (transition.start, transition.end) == (date(2024, 2, 19), date(2024, 2, 29))
    assert transition.share(29000) == 10000
    assert cycles.at(session, account_id, date(2024, 2, 28)) == transition
    march = cycles.at(session, account_id, transition.end)
    assert (march.start, march.end) == (date(2024, 2, 29), date(2024, 3, 31))
    fortnightly = cycles.Settings(rhythm="fortnightly", payday=day, buffer=30000)
    short = cycles.configure(session, account_id, march.start, fortnightly)
    assert short.end == date(2024, 4, 12) and short.share(14000) == 12000
    assert cycles.at(session, account_id, short.end).end == date(2024, 4, 26)
    assert cycles.at(session, account_id, transition.start - timedelta(days=1)).settings == weekly
    assert cycles.at(session, account_id, day) == cycles.previous(session, account_id, transition)


MONDAY = date(2026, 1, 5)
TODAY = MONDAY + timedelta(weeks=13)


def setup(
    session: Session,
    account: int,
    entries: list[Entry],
    categories: dict[str, str],
    *,
    as_of: date = TODAY,
) -> None:
    rows = history(session, account, entries)
    for name, slug in categories.items():
        row = next(r for r in rows if r.merchant == name)
        if slug == "savings":
            categorise.correct(session, account, row.id, slug, scope="destination")
        else:
            categorise.correct(session, account, row.id, slug)
    for item in recurring.detect(session, account, as_of).items:
        if item.kind == "income" or item.category in ("subscriptions", "rent_or_mortgage"):
            recurring.confirm(session, account, item)


def weekly_pay() -> list[Entry]:
    return [(MONDAY + timedelta(weeks=i), "Salary Sample Works", 100000) for i in range(14)]


def test_hold_applies_net_rate_to_changed_pay_and_includes_empty_weeks(
    session: Session, account_id: int
) -> None:
    setup(
        session,
        account_id,
        weekly_pay()
        + [
            (MONDAY, "Transfer To Sample Pot NetBank", -180000),
            (MONDAY + timedelta(weeks=3), "Transfer From Sample Pot NetBank", 50000),
            (MONDAY, "Example Barber", -6500),
            (MONDAY + timedelta(weeks=8), "Example Barber", -6500),
        ],
        {"Example Barber": "personal_care", "Sample Pot": "savings"},
    )
    draft = money.propose(session, account_id, TODAY)
    assert draft.cycle.settings.rhythm == "weekly"
    assert draft.income == 1300000 and draft.saved == 130000
    assert draft.expected == 100000 and draft.payers[0].usual == 100000
    assert draft.amounts == {"personal_care": 1000, "other": 0}
    assert draft.cycle.settings.buffer == 1000
    assert len({cat for line in draft.lines for cat in line.categories}) == 32
    changed = money.propose(
        session, account_id, TODAY, money.Choices(wages={draft.payers[0].merchant_id: 120000})
    )
    assert changed.levels[0].name == "Hold" and changed.levels[0].target == 12000
    assert changed.levels[0].balance == 107000


def example(session: Session, account: int) -> None:
    # The cheapest four weeks total $400, split $240 / $160.
    entries = weekly_pay()
    for i, (food, out) in enumerate([(60, 30), (50, 40), (70, 40), (60, 50)] + [(100, 80)] * 9):
        day = MONDAY + timedelta(weeks=i)
        entries.extend([(day, "Example Market", -100 * food), (day, "Example Kitchen", -100 * out)])
        if i in (5, 9):
            entries.append((day, "Example Barber", -6500))
    setup(
        session,
        account,
        entries,
        {
            "Example Market": "groceries",
            "Example Kitchen": "eating_out",
            "Example Barber": "personal_care",
        },
    )


def test_steady_protects_haircuts_and_stretch_ties(session: Session, account_id: int) -> None:
    example(session, account_id)
    draft = money.propose(session, account_id, TODAY)
    hold, steady = draft.levels
    assert hold.target == 0
    assert (steady.name, steady.limit, steady.weeks, steady.target) == ("Steady", 11000, 4, 89000)
    assert steady.amounts == {
        "groceries": 6000,
        "eating_out": 4000,
        "personal_care": 1000,
        "other": 0,
    }
    assert steady.balance == 0 and draft.reasons["Stretch"] == "same target"


def test_monthly_budget_separates_extra_pay_and_counts_subscription_once(
    session: Session, account_id: int
) -> None:
    as_of = date(2026, 4, 30)
    # Five Thursday payments this April. A much larger March cheque doesn't raise usual pay.
    entries = [
        (
            date(2026, 1, 1) + timedelta(weeks=i),
            "Salary Sample Works",
            160000 if i == 10 else 100000,
        )
        for i in range(18)
    ]
    entries += [
        (date(2026, m, 15), "Direct Debit 000123 Example Stream", -12000) for m in range(1, 5)
    ]
    entries += [
        (date(2026, 2, 2), "Example Shop", -13000),
        (date(2026, 2, 2), "Example Kitchen", -6500),
    ]
    setup(
        session,
        account_id,
        entries,
        {
            "Example Stream": "subscriptions",
            "Example Shop": "groceries",
            "Example Kitchen": "eating_out",
        },
        as_of=as_of,
    )
    options = money.Choices(
        rhythm="monthly",
        annual={"car_insurance_and_registration": 60000},
        combine={"groceries": "food", "eating_out": "food"},
        speeds={"food": "months"},
    )
    draft = money.propose(session, account_id, as_of, options)
    assert draft.expected == 400000 and draft.extra_pay == 100000
    assert draft.amounts == {
        "subscriptions": 12000,
        "food": 6500,
        "car_insurance_and_registration": 5000,
        "other": 0,
    }
    assert {line.slug: (line.kind, line.speed) for line in draft.lines} == {
        "food": ("flexible", "months"),
        "subscriptions": ("fixed", "next_bill"),
        "car_insurance_and_registration": ("reserve", "months"),
        "other": ("flexible", "now"),
    }
    assert draft.cycle.settings.buffer == 1500
    assert draft.levels[0].balance == 376500


def test_short_history_requires_explicit_amounts_and_no_rate_on_zero_income(
    session: Session, account_id: int
) -> None:
    first = TODAY - timedelta(days=6)
    setup(
        session,
        account_id,
        [(first, "Example Shop", -4000), (TODAY, "Example Shop", -4000)],
        {"Example Shop": "shopping"},
    )
    with pytest.raises(ValueError, match="income and schedule"):
        money.propose(session, account_id, TODAY)
    choices = money.Choices(income=80000, rhythm="weekly", payday=TODAY)
    incomplete = money.propose(session, account_id, TODAY, choices)
    assert (incomplete.first_posted, incomplete.last_posted) == (first, TODAY)
    assert not incomplete.levels and incomplete.amounts["shopping"] is None
    explicit = money.Choices(
        income=80000, rhythm="weekly", payday=TODAY, amounts={"shopping": 5000}
    )
    draft = money.propose(session, account_id, TODAY, explicit)
    assert draft.amounts["shopping"] == 5000 and not draft.levels
    assert draft.expected == 80000 and draft.income == 0


def test_withdrawal_shows_shortfall_and_custom_edits_before_saving(
    session: Session, account_id: int
) -> None:
    setup(
        session,
        account_id,
        weekly_pay()
        + [
            (MONDAY, "Transfer From Future NetBank", 50000),
            (MONDAY, "Example Shop", -1430000),
        ],
        {"Future": "savings", "Example Shop": "shopping"},
    )
    draft = money.propose(session, account_id, TODAY)
    assert draft.saved == -50000
    zero = draft.levels[0]
    assert (zero.name, zero.target, zero.balance) == ("Break even", 0, -10000)
    # The $0 cutoff cannot absorb the protected $1,100 shopping line.
    assert draft.levels[1].balance == -110000
    custom = money.review(
        draft, money.Selection(target=25000, amounts={"shopping": 70000}, buffer=6000)
    )
    assert custom.balance == 5000 and custom.changes == {"shopping": (110000, 70000)}
    assert custom.buffer == 6000 and custom.target == 25000


def test_only_confirm_saves_the_budget_goal_and_buffer_as_one_version(
    session: Session, account_id: int
) -> None:
    example(session, account_id)
    draft = money.propose(session, account_id, TODAY)
    choice = money.review(draft, money.Selection(level="Steady", buffer=50000))
    assert choice.changes == {"groceries": (8770, 6000), "eating_out": (6770, 4000)}
    assert money.plan(session, account_id, TODAY) is None
    other = accounts.create(session)
    with pytest.raises(ValueError):
        money.confirm(session, other, choice)
    assert money.plan(session, other, TODAY) is None
    session.commit()
    money.confirm(session, account_id, choice)
    session.rollback()
    assert money.plan(session, account_id, TODAY) is None
    money.confirm(session, account_id, choice)
    session.commit()
    saved = money.plan(session, account_id, TODAY)
    assert saved and saved.target == 89000 and saved.cycle.settings.buffer == 50000
    assert saved.amounts == choice.amounts
    assert len(saved.categories) == 32
    purchase = next(
        r for r in ledger.movements(session, account_id) if r.merchant == "Example Market"
    )
    categorise.correct(session, account_id, purchase.id, "shopping")
    assert money.plan(session, account_id, TODAY) == saved
    fresh = money.propose(session, account_id, TODAY)
    assert "shopping" in fresh.amounts and "groceries" not in fresh.amounts
    with pytest.raises(ValueError):
        money.confirm(session, account_id, choice)
    assert money.plan(session, account_id, TODAY) == saved


def test_set_asides_carry_cents_and_temporary_edit_restores_prior_level(
    session: Session, account_id: int
) -> None:
    setup(
        session,
        account_id,
        weekly_pay()
        + [(date(2026, m, 3), "Direct Debit 000123 Example Stream", -12000) for m in range(1, 5)],
        {"Example Stream": "subscriptions"},
    )
    options = money.Choices(rhythm="fortnightly", payday=TODAY)
    draft = money.propose(session, account_id, TODAY, options)
    review = money.review(draft, money.Selection(target=10000, amounts={"other": 3000}))
    money.confirm(session, account_id, review)
    charges = []
    for i in range(26):
        saved = money.plan(session, account_id, TODAY + timedelta(weeks=i * 2))
        assert saved
        charges.append(saved.amounts["subscriptions"])
    assert charges == [5539] * 12 + [5538] * 14
    changed = money.propose(session, account_id, TODAY, options)
    temporary = money.review(
        changed,
        money.Selection(target=15000, amounts={"other": 1000}, until=TODAY + timedelta(weeks=6)),
    )
    money.confirm(session, account_id, temporary)
    for i, expected in enumerate([3000, 1000, 1000, 3000]):
        saved = money.plan(session, account_id, TODAY + timedelta(weeks=i * 2))
        assert saved and saved.amounts["other"] == expected
        assert saved.target == (10000 if i == 0 else 15000)
    later = money.plan(session, account_id, TODAY + timedelta(weeks=24))
    assert later and later.amounts["subscriptions"] == 5538


def test_existing_friday_persona_confirms_pay_rent_and_savings(
    session: Session, account_id: int
) -> None:
    files = synth.generate(42, as_of=date(2026, 11, 28), profile="synthetic")
    ledger.import_file(session, account_id, files.export)
    categorise.run(session, account_id)
    rows = ledger.movements(session, account_id)
    rent = next(r for r in rows if r.memo == "rent")
    savings = next(r for r in rows if r.merchant == "Savings")
    categorise.correct(session, account_id, rent.id, "rent_or_mortgage")
    categorise.correct(session, account_id, savings.id, "savings", scope="destination")
    for item in recurring.detect(session, account_id, files.as_of).items:
        if item.name in ("Example Works Pty Ltd", "Example Realty"):
            recurring.confirm(session, account_id, item)
    draft = money.propose(session, account_id, files.as_of)
    assert draft.expected == 241560 and draft.amounts["rent_or_mortgage"] == 78000
    assert draft.cycle.settings.rhythm == "fortnightly" and draft.cycle.start.weekday() == 4
    assert draft.saved > 0 and draft.levels
    approval = money.review(draft, money.Selection(target=10000))
    money.confirm(session, account_id, approval)
    ledger.import_file(session, account_id, files.export)
    categorise.run(session, account_id)
    confirmed = money.plan(session, account_id, files.as_of)
    assert confirmed and confirmed.amounts == approval.amounts and confirmed.target == 10000


def test_confirmed_item_outlives_window_and_rejects_cross_account_confirmation(
    session: Session, account_id: int
) -> None:
    rows = [(MONDAY + timedelta(weeks=i), "Direct Debit 000020 Mock Gym", -1500) for i in range(3)]
    history(session, account_id, rows)
    as_of = MONDAY + timedelta(weeks=2)
    (candidate,) = recurring.detect(session, account_id, as_of).items
    with pytest.raises(ValueError):
        recurring.confirm(session, accounts.create(session), candidate)
    recurring.confirm(session, account_id, candidate)
    (old,) = recurring.detect(session, account_id, date(2027, 2, 1)).items
    assert old.confirmed and old.unverified and not old.missed and old.amount == 1500


def test_gap_withholds_levels_wage_and_buffer_but_can_be_completed_manually(
    session: Session, account_id: int
) -> None:
    setup(session, account_id, weekly_pay(), {})
    # A second export starts at its own opening balance, breaking the chain.
    later = TODAY + timedelta(weeks=1)
    history(session, account_id, [(later, "Salary Sample Works", 100000)])
    draft = money.propose(session, account_id, later)
    assert draft.gaps == (ledger.Gap(after=TODAY, before=later),)
    assert not draft.levels and draft.expected is None and draft.buffer is None
    manual = money.propose(session, account_id, later, money.Choices(income=100000))
    with pytest.raises(ValueError, match="buffer"):
        money.review(manual, money.Selection(target=5000))
    assert money.review(manual, money.Selection(target=5000, buffer=10000)).balance == 95000


def test_reserve_uses_twelve_months_and_mixed_lines_require_a_choice(
    session: Session, account_id: int
) -> None:
    category = "car_insurance_and_registration"
    setup(
        session,
        account_id,
        weekly_pay()
        + [
            (date(2025, 3, 30), "Mock Registration", -40000),
            (date(2025, 7, 1), "Mock Registration", -52000),
            (MONDAY, "Sample Special", -1300),
            *[(date(2026, m, 2), "Example Cinema", -1300) for m in range(1, 5)],
        ],
        {
            "Mock Registration": category,
            "Sample Special": "subscriptions",
            "Example Cinema": "subscriptions",
        },
    )
    draft = money.propose(session, account_id, TODAY)
    assert draft.amounts[category] == 1000
    mixed = next(line for line in draft.lines if line.slug == "subscriptions")
    assert mixed.mixed and mixed.fixed_annual == 15600 and mixed.amount is None
    assert not draft.levels
    flexible = money.propose(
        session, account_id, TODAY, money.Choices(kinds={"subscriptions": "flexible"})
    )
    assert flexible.amounts["subscriptions"] == 400  # 3 charges and one special over 13 weeks


def test_compare_due_charges_and_reserves_since_first_budget(
    session: Session, account_id: int
) -> None:
    category = "car_insurance_and_registration"
    entries = weekly_pay() + [
        (date(2026, m, 7), "Direct Debit 000123 Example Stream", -12000 if m < 4 else -13000)
        for m in range(1, 5)
    ]
    entries.append((TODAY + timedelta(days=2), "Mock Registration", -48000))
    entries.append((date(2026, 5, 10), "Sample Coffee", -100))
    setup(
        session,
        account_id,
        entries,
        {"Example Stream": "subscriptions", "Mock Registration": category},
    )
    draft = money.propose(session, account_id, TODAY, money.Choices(annual={category: 52000}))
    money.confirm(session, account_id, money.review(draft, money.Selection(target=1000)))
    comparison = money.compare(session, account_id, TODAY + timedelta(days=3))
    bill = comparison["subscriptions"]
    assert (bill.planned, bill.actual, bill.changed) == (12000, 13000, 1)
    reserve = money.compare(session, account_id, TODAY + timedelta(days=10))[category]
    assert (reserve.planned, reserve.actual) == (2000, 48000)
    assert money.compare(session, account_id, date(2026, 5, 10))["subscriptions"].missing == 1


def test_short_transition_prorates_only_the_partial_period(
    session: Session, account_id: int
) -> None:
    setup(session, account_id, weekly_pay(), {})
    first = money.propose(session, account_id, TODAY)
    money.confirm(session, account_id, money.review(first, money.Selection(target=7000)))
    # Next Monday is 13 April. 18 of April's 30 days remain.
    draft = money.propose(session, account_id, TODAY, money.Choices(rhythm="monthly"))
    approval = money.review(draft, money.Selection(target=30000, amounts={"other": 60000}))
    assert (draft.expected, approval.target, approval.amounts["other"]) == (240000, 18000, 36000)
    money.confirm(session, account_id, approval)
    short = money.plan(session, account_id, date(2026, 4, 14))
    full = money.plan(session, account_id, date(2026, 5, 1))
    assert short and (short.expected, short.target, short.amounts["other"]) == (
        240000,
        18000,
        36000,
    )
    assert full and (full.expected, full.target, full.amounts["other"]) == (400000, 30000, 60000)


def test_fortnightly_pay_with_second_payer_requires_primary_and_separates_third_pay(
    session: Session, account_id: int
) -> None:
    end = date(2026, 4, 30)
    entries = [
        (date(2026, 1, 8) + timedelta(weeks=i * 2), "Salary Sample Fortnight", 200000)
        for i in range(9)
    ]
    entries.extend(
        (date(2026, 1, 1) + timedelta(weeks=i), "Salary Sample Week", 50000) for i in range(18)
    )
    setup(session, account_id, entries, {}, as_of=end)
    with pytest.raises(ValueError, match="primary"):
        money.propose(session, account_id, end)
    primary = next(
        i for i in recurring.detect(session, account_id, end).items if i.rhythm == "fortnightly"
    )
    choices = money.Choices(primary=primary.merchant_id, rhythm="monthly")
    draft = money.propose(session, account_id, end, choices)
    assert draft.expected == 600000 and draft.extra_pay == 250000
    shorter = money.propose(
        session, account_id, end, money.Choices(primary=primary.merchant_id, rhythm="weekly")
    )
    assert shorter.expected == 150000


def test_cent_tie_uses_slug_and_includes_every_week_at_cutoff(
    session: Session, account_id: int
) -> None:
    entries = weekly_pay()
    # At 101 cents, five weeks tie or qualify. Each line contributes 250 cents.
    # At 100 cents, the first three give 180 / 118, so the larger remainder goes to eating out.
    for i, (food, out) in enumerate(
        [(60, 39), (60, 39), (60, 40), (60, 41), (10, 91)] + [(200, 200)] * 8
    ):
        d = MONDAY + timedelta(weeks=i)
        entries.extend([(d, "Sample Food", -food), (d, "Sample Kitchen", -out)])
    setup(
        session, account_id, entries, {"Sample Food": "groceries", "Sample Kitchen": "eating_out"}
    )
    _, steady, stretch = money.propose(session, account_id, TODAY).levels
    assert (steady.weeks, steady.limit, steady.amounts["eating_out"]) == (5, 101, 51)
    assert (stretch.weeks, stretch.target, stretch.amounts["eating_out"]) == (3, 99900, 40)


def test_detection_prefers_more_matches_then_least_drift_and_rejects_outside_tolerance(
    session: Session, account_id: int
) -> None:
    entries = []
    d = MONDAY
    # Five weekly matches beat three fortnightly ones. Two Tuesday shifts leave
    # Monday with the smallest total error when the fifth payment posts Monday.
    for i, lag in enumerate([0, 1, 0, 1, 0]):
        entries.append(
            (d + timedelta(weeks=i, days=lag), "Direct Debit 000002 Example Club", -1000)
        )
    for i, lag in enumerate([-3, 0, 3]):
        entries.append(
            (d + timedelta(weeks=2 * i, days=lag), "Transfer To Sample Club NetBank", -1000)
        )
    entries.extend([(d, "Sample Cafe", -2000), (d + timedelta(weeks=2), "Sample Cafe", -2000)])
    history(session, account_id, entries)
    (bill,) = recurring.detect(session, account_id, d + timedelta(weeks=4, days=3)).items
    assert bill.rhythm == "weekly" and bill.next_due == date(2026, 2, 9)
    assert len(bill.matches) == 5


def test_refund_is_visible_and_does_not_protect_a_line_with_qualifying_spend(
    session: Session, account_id: int
) -> None:
    entries = weekly_pay()
    for i in range(13):
        d = MONDAY + timedelta(weeks=i)
        entries.extend([(d, "Sample Food", -5000), (d, "Sample Kitchen", -2000)])
        if i < 4:
            entries.append((d, "Refund Sample Kitchen", 3000))
    setup(
        session, account_id, entries, {"Sample Food": "groceries", "Sample Kitchen": "eating_out"}
    )
    draft = money.propose(session, account_id, TODAY)
    _, steady = draft.levels
    assert steady.limit == 4000 and steady.amounts["eating_out"] == 0
    assert steady.amounts["groceries"] == 4000
    assert next(line for line in draft.lines if line.slug == "eating_out").history[0] == -1000


def test_failed_confirmation_rolls_back_new_schedule_and_goal_inside_callers_transaction(
    session: Session, account_id: int
) -> None:
    setup(
        session,
        account_id,
        [(TODAY, "Example Shop", -4000), (TODAY - timedelta(days=1), "Example Shop", -4000)],
        {"Example Shop": "shopping"},
    )
    choices = money.Choices(rhythm="weekly", payday=TODAY, income=100000)
    draft = money.propose(session, account_id, TODAY, choices)
    temporary = money.review(
        draft,
        money.Selection(
            target=50000, amounts={"shopping": 2000}, buffer=1000, until=TODAY + timedelta(days=7)
        ),
    )
    with pytest.raises(ValueError, match="resume"):
        money.confirm(session, account_id, temporary)
    session.commit()
    assert money.plan(session, account_id, TODAY) is None
    with pytest.raises(ValueError, match="No cycle"):
        cycles.at(session, account_id, TODAY)
    permanent = money.review(
        draft, money.Selection(target=50000, amounts={"shopping": 2000}, buffer=1000)
    )
    money.confirm(session, account_id, permanent)
    saved = money.plan(session, account_id, TODAY)
    assert saved and saved.amounts["shopping"] == 2000 and saved.target == 50000


def test_other_income_counts_toward_hold_but_never_becomes_a_wage(
    session: Session, account_id: int
) -> None:
    setup(
        session,
        account_id,
        weekly_pay()
        + [
            (MONDAY, "Transfer From Mock Awards NetBank", 100000),
            (MONDAY, "Transfer To Mock Pot NetBank", -140000),
            (MONDAY, "Example Shop", -1196000),
        ],
        {"Mock Awards": "income", "Mock Pot": "savings", "Example Shop": "shopping"},
    )
    draft = money.propose(session, account_id, TODAY)
    assert draft.other_income == 100000 and draft.income == 1400000
    assert draft.expected == 100000 and draft.levels[0].target == 10000
    preview = money.review(draft, money.Selection(level="Hold"))
    assert preview.balance == -2000
    with pytest.raises(ValueError, match="shortfall"):
        money.confirm(session, account_id, preview)
    assert money.plan(session, account_id, TODAY) is None


def test_lower_steady_and_equal_stretch_are_explained_not_offered(
    session: Session, account_id: int
) -> None:
    # 25% Hold on $1,000. The fourth week leaves $230, the third leaves $250.
    entries = weekly_pay() + [(MONDAY, "Transfer To Example Pot NetBank", -325000)]
    entries.extend(
        (MONDAY + timedelta(weeks=i), "Example Shop", -cost)
        for i, cost in enumerate([71000, 72000, 75000, 77000] + [80000] * 9)
    )
    setup(session, account_id, entries, {"Example Pot": "savings", "Example Shop": "shopping"})
    draft = money.propose(session, account_id, TODAY)
    assert [level.target for level in draft.levels] == [25000]
    assert draft.reasons == {"Steady": "lower target", "Stretch": "same target"}


def test_income_confirmation_only_applies_to_credits_from_the_payer(
    session: Session, account_id: int
) -> None:
    history(
        session,
        account_id,
        [(MONDAY + timedelta(weeks=i), "Mock Market", 100000) for i in range(14)]
        + [(MONDAY, "Mock Market", -8000), (MONDAY, "Refund Mock Market", 500)],
    )
    (pay,) = recurring.detect(session, account_id, TODAY).items
    recurring.confirm(session, account_id, pay)
    rows = ledger.movements(session, account_id)
    assert {r.category for r in rows if r.amount_cents < 0} == {"uncategorised"}
    assert all(r.category == "income" for r in rows if r.amount_cents == 100000)
    debit = next(r for r in rows if r.amount_cents < 0)
    categorise.correct(session, account_id, debit.id, "groceries")
    rows = history(session, account_id, [(TODAY + timedelta(weeks=1), "Mock Market", 100000)])
    assert all(r.category == "income" for r in rows if r.amount_cents == 100000)
    assert all(r.category == "groceries" for r in rows if r.amount_cents in (-8000, 500))


def test_excluded_rent_leaves_the_live_draft_but_keeps_the_saved_plan(
    session: Session, account_id: int
) -> None:
    setup(
        session,
        account_id,
        weekly_pay()
        + [
            (MONDAY + timedelta(weeks=i), "Transfer To Pat NetBank rent", -25000) for i in range(14)
        ],
        {"Pat": "rent_or_mortgage"},
    )
    draft = money.propose(session, account_id, TODAY)
    money.confirm(session, account_id, money.review(draft, money.Selection(target=10000)))
    rent = next(r for r in ledger.movements(session, account_id) if r.memo == "rent")
    categorise.correct(session, account_id, rent.id, "excluded")
    fresh = money.propose(session, account_id, TODAY)
    assert fresh.amounts.get("rent_or_mortgage", 0) == 0
    approved = money.plan(session, account_id, TODAY)
    assert approved and approved.amounts["rent_or_mortgage"] == 25000
    assert money.compare(session, account_id, TODAY)["rent_or_mortgage"].planned == 0


def test_saved_weekly_plan_uses_each_months_pay_interval(session: Session, account_id: int) -> None:
    start = date(2026, 2, 2)
    entries = [(date(2025, m, 1), "Salary Mock Works", 310000) for m in (10, 11, 12)]
    entries += [(date(2026, m, 1), "Salary Mock Works", 310000) for m in (1, 2, 3)]
    entries += [(start, "Example Shop", -100)]
    setup(session, account_id, entries, {}, as_of=start)
    draft = money.propose(session, account_id, start, money.Choices(rhythm="weekly"))
    assert draft.expected == 77500
    money.confirm(session, account_id, money.review(draft, money.Selection(target=5000)))
    session.commit()
    march = money.plan(session, account_id, date(2026, 3, 2))
    assert march and march.expected == 70000 and march.target == 5000


def test_temporary_cut_cannot_fund_a_permanent_goal(session: Session, account_id: int) -> None:
    setup(session, account_id, weekly_pay(), {})
    draft = money.propose(session, account_id, TODAY, money.Choices(amounts={"other": 80000}))
    cut = money.Selection(amounts={"other": 40000}, until=TODAY + timedelta(weeks=1), target=60000)
    preview = money.review(draft, cut)
    assert preview.balance == 0 and preview.resumed_balance == -40000
    with pytest.raises(ValueError, match="shortfall"):
        money.confirm(session, account_id, preview)
    assert money.plan(session, account_id, TODAY) is None
    money.confirm(session, account_id, money.review(draft, money.Selection(target=20000)))
    # A subsequent draft would normally propose zero for the unused line.
    fresh = money.propose(session, account_id, TODAY)
    second = money.review(
        fresh,
        money.Selection(amounts={"other": 40000}, until=TODAY + timedelta(weeks=2), target=60000),
    )
    assert second.resumed_balance == -40000
    with pytest.raises(ValueError, match="shortfall"):
        money.confirm(session, account_id, second)


def test_extra_pay_remains_visible_when_previewing_next_month(
    session: Session, account_id: int
) -> None:
    end = date(2026, 4, 30)
    setup(
        session,
        account_id,
        [(date(2026, 1, 1) + timedelta(weeks=i), "Salary Mock Works", 100000) for i in range(18)],
        {},
        as_of=end,
    )
    choices = money.Choices(rhythm="monthly")
    first = money.propose(session, account_id, end, choices)
    assert first.extra_pay == 100000
    money.confirm(session, account_id, money.review(first, money.Selection(target=0)))
    next_month = money.propose(session, account_id, end, choices)
    assert next_month.extra_pay == 100000 and next_month.expected == 400000


def test_invalid_weekly_price_fit_cannot_suppress_a_fortnightly_candidate(
    session: Session, account_id: int
) -> None:
    history(
        session,
        account_id,
        [
            (
                MONDAY + timedelta(weeks=i),
                "Direct Debit 000123 Sample Gym",
                -1000 if i % 2 else -4000,
            )
            for i in range(10)
        ],
    )
    (bill,) = recurring.detect(session, account_id, MONDAY + timedelta(weeks=9)).items
    assert bill.rhythm == "fortnightly" and len(bill.matches) == 5


def test_setup_prompts_include_rule_based_own_transfers_and_unresolved_one_offs(
    session: Session, account_id: int
) -> None:
    rows = history(
        session,
        account_id,
        weekly_pay()
        + [
            (TODAY, "Transfer To Own Account Future NetBank savings", -4567),
            (TODAY, "PayPal", -150000),
        ],
    )
    transfer = next(r for r in rows if r.memo == "savings")
    unknown = next(r for r in rows if not r.merchant)
    report = recurring.detect(session, account_id, TODAY)
    assert report.destinations == (transfer.id,) and report.one_offs == (unknown.id,)
    categorise.correct(
        session, account_id, transfer.id, "own_account_transfer", scope="destination"
    )
    assert not recurring.detect(session, account_id, TODAY).destinations


def test_reserve_rename_keeps_both_spending_and_set_asides(
    session: Session, account_id: int
) -> None:
    category = "car_insurance_and_registration"
    setup(
        session,
        account_id,
        weekly_pay() + [(TODAY, "Sample Car", -50000)],
        {"Sample Car": category},
    )
    first = money.propose(session, account_id, TODAY, money.Choices(annual={category: 52000}))
    money.confirm(session, account_id, money.review(first, money.Selection(target=0)))
    second = money.propose(
        session,
        account_id,
        TODAY,
        money.Choices(annual={"vehicle": 52000}, combine={category: "vehicle"}),
    )
    money.confirm(session, account_id, money.review(second, money.Selection(target=0)))
    after = money.compare(session, account_id, TODAY + timedelta(weeks=1))["vehicle"]
    assert (after.planned, after.actual) == (2000, 50000)


def test_a_gap_is_not_proof_of_a_missed_charge(session: Session, account_id: int) -> None:
    entries = weekly_pay() + [
        (date(2026, m, 7), "Direct Debit 000123 Example Stream", -12000) for m in range(1, 4)
    ]
    setup(session, account_id, entries, {"Example Stream": "subscriptions"})
    draft = money.propose(session, account_id, TODAY)
    money.confirm(session, account_id, money.review(draft, money.Selection(target=0)))
    later = TODAY + timedelta(days=5)
    history(session, account_id, [(later, "Example Shop", -100)])
    report = recurring.detect(session, account_id, later)
    bill = next(i for i in report.items if i.name == "Example Stream")
    assert not bill.missed and bill.unverified == (date(2026, 4, 7),)
    assert report.last_posted == later and report.gaps == (ledger.Gap(after=TODAY, before=later),)
    result = money.compare(session, account_id, later)["subscriptions"]
    assert result.missing is None and not result.complete
    assert result.gaps == report.gaps and result.last_posted == later


def test_first_purchase_this_week_gets_its_own_line_without_changing_the_average(
    session: Session, account_id: int
) -> None:
    setup(
        session,
        account_id,
        weekly_pay() + [(TODAY, "Mock Market", -2000)],
        {"Mock Market": "groceries"},
    )
    draft = money.propose(session, account_id, TODAY)
    assert draft.amounts["groceries"] == 0
    money.confirm(session, account_id, money.review(draft, money.Selection(target=0)))
    assert money.compare(session, account_id, TODAY)["groceries"].actual == 2000


def test_prior_reserve_cannot_be_counted_twice_after_a_split(
    session: Session, account_id: int
) -> None:
    a, b = "car_insurance_and_registration", "car_maintenance"
    setup(session, account_id, weekly_pay(), {})
    combined = money.Choices(annual={"vehicle": 52000}, combine={a: "vehicle", b: "vehicle"})
    draft = money.propose(session, account_id, TODAY, combined)
    money.confirm(session, account_id, money.review(draft, money.Selection(target=0)))
    split = money.propose(session, account_id, TODAY, money.Choices(annual={a: 26000, b: 26000}))
    money.confirm(session, account_id, money.review(split, money.Selection(target=0)))
    compared = money.compare(session, account_id, TODAY + timedelta(weeks=1))
    assert compared[a].planned is None and compared[b].planned is None
    assert not compared[a].complete and not compared[b].complete


def test_payer_scope_requires_an_incoming_payment(session: Session, account_id: int) -> None:
    rows = history(
        session, account_id, [(MONDAY, "Mock Market", -8000), (MONDAY, "Refund Mock Market", 1000)]
    )
    for row in rows:
        with pytest.raises(ValueError, match="incoming payment"):
            categorise.correct(session, account_id, row.id, "income", scope="payer")
