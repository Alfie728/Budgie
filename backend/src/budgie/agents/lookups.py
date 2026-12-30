"""The lookups themselves, over the domain's own figures. All of them only read.

Each says what is missing in place of guessing, and does every sum itself, so
that Claude never adds or subtracts.
"""

from collections import defaultdict
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Literal

from langchain_core.tools import ToolException
from sqlalchemy.orm import Session

from budgie import categorise, ledger, money, recurring
from budgie.cycles.calendar import DAY
from budgie.model import Model

from .periods import Range, cycle, day, days, gaps
from .results import (
    Affordability,
    BalanceProjection,
    Before,
    CashCheck,
    CycleOverview,
    GoalStatus,
    Group,
    HoldBack,
    HowWorkedOut,
    Line,
    Pace,
    PastCycle,
    RateName,
    RecurringItem,
    RecurringItems,
    RecurringKind,
    RecurringList,
    Row,
    SafeToSpend,
    Spending,
    Transactions,
    dollars,
)

SETUP = "/t/setup"
NO_BUDGET = f"No budget is confirmed yet. It is set on the setup page: {SETUP}"


def _change(cents: int, before: int) -> tuple[str | None, str | None]:
    """How much more, or how much less, worked out here so that Claude never subtracts."""
    difference = dollars(abs(cents - before))
    return difference if cents > before else None, difference if cents < before else None


def _still_to_save(saved: int, target: int) -> str | None:
    return dollars(target - saved) if saved < target else None


def _category(session: Session, account: int, wanted: str) -> categorise.Category:
    found = categorise.categories(session, account)
    key = wanted.casefold().replace("_", " ").replace("-", " ").strip()
    for each in found:
        if key in (each.name.casefold().replace("-", " "), each.slug.replace("_", " ")):
            return each
    raise ToolException(f"There is no category {wanted!r}. Use: {', '.join(c.name for c in found)}")


def _merchant_type(
    session: Session, account: int, wanted: str
) -> tuple[categorise.MerchantType | None, tuple[str, ...]]:
    """The merchant type meant, by name or by the words in its description."""
    found = categorise.merchant_types(session, account)
    words = set(wanted.casefold().replace("_", " ").replace("-", " ").split())
    for each in found:
        if words in (set(each.name.casefold().split()), set(each.slug.split("_"))):
            return each, ()
    fits = [
        each
        for each in found
        if words and words <= set(f"{each.name} {each.definition}".casefold().split())
    ]
    if len(fits) == 1:
        return fits[0], ()
    return None, tuple(f"{t.name}: {t.definition}" for t in fits or found)


def _matches(row: ledger.Movement, text: str) -> bool:
    words = " ".join(t for t in (row.merchant, row.description, row.memo, row.raw_description) if t)
    return text.casefold().strip() in words.casefold()


GroupBy = Literal["category", "merchant", "budget_line", "week"]


def _grouper(
    session: Session, account: int, by: GroupBy, through: date
) -> Callable[[ledger.Movement], str] | None:
    """How to name a row's group, or None when grouping needs a budget and there is none."""
    names = {c.slug: c.name for c in categorise.categories(session, account)}
    if by == "category":
        return lambda row: names[row.category or "uncategorised"]
    if by == "merchant":
        return lambda row: row.merchant or row.description
    if by == "week":
        return lambda row: f"Week of {day(row.posted_date - DAY * row.posted_date.weekday())}"
    plan = money.plan(session, account, through)
    if plan is None:
        return None
    lines = money.line_names(session, account, plan)
    slugs = plan.categories
    return lambda row: lines.get(slugs.get(row.category or "", ""), "Everything else")


def _totals(
    rows: list[ledger.Movement], name: Callable[[ledger.Movement], str]
) -> dict[str, tuple[int, int]]:
    """Each group's cost with refunds taken off, and how many purchases it had."""
    spent: dict[str, int] = defaultdict(int)
    count: dict[str, int] = defaultdict(int)
    for row in rows:
        spent[name(row)] -= row.amount_cents
        count[name(row)] += row.amount_cents < 0
    return {key: (cents, count[key]) for key, cents in spent.items()}


def _cents(amount: float | None) -> int | None:
    return None if amount is None else int((Decimal(str(amount)) * 100).to_integral_value())


def spending(
    session: Session,
    account: int,
    today: date,
    dates: Range,
    period: str | None,
    group_by: GroupBy,
    category: str | None,
    merchant: str | None,
    merchant_type: str | None,
    compare: bool,
    limit: int,
) -> Spending:
    """`period` is None when the dates were given one by one."""
    counting = []
    wanted = kind = None
    if category:
        wanted = _category(session, account, category)
        if not wanted.spending:
            raise ToolException(f"{wanted.name} is not spending. Use find_transactions.")
        counting.append(wanted.name)
    if merchant:
        counting.append(f'"{merchant}"')
    if merchant_type:
        kind, choices = _merchant_type(session, account, merchant_type)
        if kind is None:
            return Spending(
                as_of=dates.as_of,
                missing=(f'No single merchant type matches "{merchant_type}".',),
                merchant_types=choices,
            )
        counting.append(kind.name)
    if dates.last is None:
        return Spending(as_of=dates.as_of, missing=dates.missing)
    name = _grouper(session, account, group_by, dates.last)
    missing = dates.missing
    if name is None:
        name = _grouper(session, account, "category", dates.last)
        missing += (f"{NO_BUDGET} These are categories, not budget lines.",)
    assert name

    def rows(first: date, last: date) -> list[ledger.Movement]:
        return [
            row
            for row in money.purchases(session, account, first, last)
            if (wanted is None or row.category == wanted.slug)
            and (kind is None or row.merchant_id in kind.merchants)
            and (not merchant or _matches(row, merchant))
        ]

    found = _totals(rows(dates.first, dates.last), name)
    total = sum(cents for cents, _ in found.values())
    before: dict[str, tuple[int, int]] = {}
    compared = None
    more = less = None
    if compare:
        earlier = _before(session, account, today, dates.first, dates.last, period)
        if earlier is None:
            missing += ("Budgie does not have all of the dates before these to compare with.",)
        else:
            known = ledger.coverage(session, account, dates.last)
            missing += tuple(g for g in gaps(known.gaps, *earlier) if g not in missing)
            before = _totals(rows(*earlier), name)
            total_before = sum(cents for cents, _ in before.values())
            compared = Before(
                first_day=earlier[0], last_day=earlier[1], total=dollars(total_before)
            )
            more, less = _change(total, total_before)
    if group_by == "week":
        # The newest week first. A week has no partner to compare with.
        weeks = reversed(found.items())
        groups = [Group(name=k, spent=dollars(c), purchases=n) for k, (c, n) in weeks]
    else:
        both = {key: found.get(key, (0, 0)) for key in [*found, *before]}
        groups = []
        for key, (cents, count) in sorted(both.items(), key=lambda pair: -pair[1][0]):
            was = before.get(key, (0, 0))[0]
            up, down = _change(cents, was) if compared else (None, None)
            groups.append(
                Group(
                    name=key,
                    spent=dollars(cents),
                    purchases=count,
                    spent_before=dollars(was) if compared else None,
                    more_than_before=up,
                    less_than_before=down,
                )
            )
    return Spending(
        as_of=dates.as_of,
        missing=missing,
        first_day=dates.first,
        last_day=dates.last,
        counting=tuple(counting),
        total=dollars(total),
        purchases=sum(count for _, count in found.values()),
        groups=tuple(groups[:limit]),
        groups_found=len(groups),
        compared_with=compared,
        more_than_before=more,
        less_than_before=less,
    )


def transactions(
    session: Session,
    account: int,
    dates: Range,
    text: str | None,
    category: str | None,
    merchant_type: str | None,
    direction: Literal["out", "in"] | None,
    amount: float | None,
    at_least: float | None,
    at_most: float | None,
    sort: Literal["newest", "oldest", "largest"],
    limit: int,
) -> Transactions:
    wanted = _category(session, account, category) if category else None
    kind = None
    if merchant_type:
        kind, choices = _merchant_type(session, account, merchant_type)
        if kind is None:
            return Transactions(
                as_of=dates.as_of,
                missing=(f'No single merchant type matches "{merchant_type}".',),
                merchant_types=choices,
            )
    if dates.last is None:
        return Transactions(as_of=dates.as_of, missing=dates.missing)
    exact, low, high = _cents(amount), _cents(at_least), _cents(at_most)
    rows = [
        row
        for row in ledger.movements(session, account, start=dates.first, through=dates.last)
        if (not text or _matches(row, text))
        and (wanted is None or (row.category or "uncategorised") == wanted.slug)
        and (kind is None or row.merchant_id in kind.merchants)
        and (direction is None or (row.amount_cents < 0) == (direction == "out"))
        and (exact is None or abs(row.amount_cents) == abs(exact))
        and (low is None or abs(row.amount_cents) >= low)
        and (high is None or abs(row.amount_cents) <= high)
    ]
    names = {c.slug: c.name for c in categorise.categories(session, account)}
    out = -sum(r.amount_cents for r in rows if r.amount_cents < 0)
    into = sum(r.amount_cents for r in rows if r.amount_cents > 0)
    if sort != "oldest":
        rows.reverse()
    if sort == "largest":
        rows.sort(key=lambda r: -abs(r.amount_cents))
    return Transactions(
        as_of=dates.as_of,
        missing=dates.missing,
        first_day=dates.first,
        last_day=dates.last,
        found=len(rows),
        total_out=dollars(out) if out else None,
        total_in=dollars(into) if into else None,
        rows=tuple(
            Row(
                date=row.posted_date,
                name=row.merchant or row.description,
                amount=dollars(abs(row.amount_cents)),
                direction="out" if row.amount_cents < 0 else "in",
                category=names.get(row.category or "uncategorised"),
                location=row.location,
                memo=row.memo or None,
                bank_text=row.raw_description or row.description,
            )
            for row in rows[:limit]
        ),
    )


def _before(
    session: Session,
    account: int,
    today: date,
    first: date,
    last: date,
    period: str | None,
) -> tuple[date, date] | None:
    """The dates to compare with: as many days into the cycle before, or the days just before."""
    length = last - first
    known = ledger.coverage(session, account, last)
    if known.first is None:
        return None
    if period and period != "all":
        found = cycle(session, account, period, today)
        if found.previous is None or found.previous < known.first:
            return None
        start = found.previous
        # A finished cycle is compared with the whole of the one before it.
        whole = found.through == found.end - DAY
        return start, found.start - DAY if whole else min(start + length, found.start - DAY)
    start = first - length - DAY
    return (start, first - DAY) if known.first <= start else None


def overview(session: Session, account: int, today: date, wanted: str) -> CycleOverview:
    found = cycle(session, account, wanted, today)
    shared = CycleOverview(
        as_of=found.as_of,
        first_day=found.start,
        last_day=found.end - DAY,
        status="current" if found.current else "finished",
        figures_through=found.through,
    )
    if found.through is None:
        return shared.model_copy(update={"missing": ("Budgie has no data for this cycle yet.",)})
    spent = money.spending(session, account, found.start, found.through)
    missing = gaps(found.gaps, found.start, found.through)
    if found.data_from:
        missing.append(f"Budgie's data starts on {day(found.data_from)}.")
    total = dollars(sum(spent.values()))
    plan = None if found.basis else money.plan(session, account, found.through)
    if plan is None:
        names = {c.slug: c.name for c in categorise.categories(session, account)}
        missing.append(
            NO_BUDGET
            if money.plan(session, account, today) is None
            else "This was before the first budget, so there is spending and no budget."
        )
        return shared.model_copy(
            update={
                "missing": tuple(missing),
                "total_spent": total,
                "lines": tuple(
                    Line(name=names[slug], spent=dollars(cents))
                    for slug, cents in sorted(spent.items(), key=lambda pair: -pair[1])
                ),
            }
        )
    figures = money.overview(session, account, found.through)
    assert figures.saved is not None and figures.target is not None and figures.income is not None
    named = money.line_names(session, account, plan)
    lines = []
    for slug, line in sorted(figures.lines.items(), key=lambda pair: -(pair[1].planned or 0)):
        kind, difference = plan.lines[slug].kind, line.difference
        lines.append(
            Line(
                name=named[slug],
                kind=kind,
                budget=None if line.planned is None else dollars(line.planned),
                spent=dollars(line.actual),
                left=dollars(difference) if difference is not None and difference >= 0 else None,
                over=dollars(-difference) if difference is not None and difference < 0 else None,
                counted_from=line.start if line.start != found.start else None,
                bills_not_seen_yet=line.missing or None,
            )
        )
    return shared.model_copy(
        update={
            "missing": tuple(missing),
            "lines": tuple(lines),
            "total_spent": total,
            "income": dollars(figures.income),
            "saved": dollars(figures.saved),
            "savings_target": dollars(figures.target),
            "still_to_save": _still_to_save(figures.saved, figures.target),
        }
    )


_WITHHELD = {
    "plan": NO_BUDGET,
    "payday": "Budgie does not know the next payday.",
    "closing_balance": "Budgie does not know the bank balance, so cash is not checked.",
}


class _Now(Model):
    """The current cycle's figures, or why there are none."""

    as_of: date | None
    missing: tuple[str, ...]
    figures: money.Overview | None = None
    # The data stops before a payday that has since passed, so what is left now is not known.
    outdated: bool = False


def _now(session: Session, account: int, today: date) -> _Now:
    """What is left always means today, whichever cycle the thread is for (decision 149)."""
    found = cycle(session, account, "current", today)
    if money.plan(session, account, today) is None:
        return _Now(as_of=found.as_of, missing=(NO_BUDGET,))
    if found.through is None:
        return _Now(as_of=found.as_of, missing=("Budgie has no data for this cycle yet.",))
    figures = money.overview(session, account, found.through)
    missing: list[str] = []
    for reason in figures.missing:
        if reason == "gap":
            missing += [
                f"Transactions are missing between {day(g.after)} and {day(g.before)}, "
                "so this cannot be worked out."
                for g in figures.gaps
            ]
        else:
            missing.append(_WITHHELD[reason])
    payday = figures.next_payday
    outdated = payday is not None and payday <= today
    if payday and outdated:
        missing.append(
            f"Budgie's data stops on {day(figures.as_of)}, before the payday on {day(payday)}, so "
            "what is left since then is not known."
        )
    return _Now(as_of=found.as_of, missing=tuple(missing), figures=figures, outdated=outdated)


def safe_to_spend(session: Session, account: int, today: date) -> SafeToSpend:
    now = _now(session, account, today)
    shared = SafeToSpend(as_of=now.as_of, today=today, missing=now.missing)
    figures = now.figures
    if figures is None or figures.safe_to_spend is None or now.outdated:
        return shared
    safe, cash = figures.safe_to_spend, figures.projection
    short = bool(cash and cash.gap)
    left = dollars(safe.remaining) if safe.remaining >= 0 else None
    return SafeToSpend(
        as_of=now.as_of,
        today=today,
        missing=now.missing,
        safe_to_spend=None if short else left,
        left_in_budget=left if short else None,
        overspent_by=dollars(-safe.remaining) if safe.remaining < 0 else None,
        until_payday=figures.next_payday,
        how_worked_out=HowWorkedOut(
            income=dollars(safe.available),
            carried_over=dollars(safe.carry) if safe.carry else None,
            savings_target=dollars(safe.target),
            fixed_bills=dollars(safe.fixed),
            set_aside_for_later_bills=dollars(safe.reserve) if safe.reserve else None,
            already_spent=dollars(safe.spent),
        ),
        cash_check=CashCheck(
            balance_before_payday=dollars(cash.balance),
            buffer=dollars(cash.buffer),
            falls_short_by=dollars(cash.gap) if cash.gap else None,
        )
        if cash
        else None,
        warning="The bank balance is expected to fall below the buffer before payday, so what is "
        "left in the budget may not all be safe to spend."
        if short
        else None,
    )


def _not_past(wanted: date | None, today: date) -> None:
    if wanted and wanted < today:
        raise ToolException("The date has passed. Leave it out to look as far as the next payday.")


def affordability(
    session: Session, account: int, today: date, amount: float, by: date | None
) -> Affordability:
    _not_past(by, today)
    now = _now(session, account, today)
    cents = _cents(amount)
    assert cents is not None
    shared = Affordability(as_of=now.as_of, today=today, amount=dollars(cents), missing=now.missing)
    verdict = money.afford(now.figures, cents) if now.figures and not now.outdated else None
    if now.figures is None or verdict is None:
        return shared
    payday = now.figures.next_payday
    shared = shared.model_copy(update={"until_payday": payday})
    if by and payday and by > payday:
        late = f"Budgie can only work this out as far as the next payday, {day(payday)}."
        return shared.model_copy(update={"missing": (*now.missing, late)})
    if not verdict.fits:
        overspent = -(verdict.left + cents)
        return shared.model_copy(
            update={
                "affordable": "no",
                "short_by": dollars(-verdict.left) if overspent <= 0 else None,
                "already_overspent_by": dollars(overspent) if overspent > 0 else None,
                "effect_on_savings": "It would use money meant for bills or savings.",
            }
        )
    return shared.model_copy(
        update={
            "affordable": "in_budget_but_cash_is_short" if verdict.gap else "yes",
            "left_after": dollars(verdict.left),
            "effect_on_savings": "The savings target for this cycle is still covered.",
            "cash_short_by": dollars(verdict.gap) if verdict.gap else None,
            "warning": "The bank balance is expected to end below the buffer before payday, so "
            "there may not be the cash for it."
            if verdict.gap
            else None,
        }
    )


_CYCLES = {"weekly": "week", "fortnightly": "fortnight", "monthly": "month"}
_DAYS_IN_A_MONTH = 365.25 / 12


def _takes(found: money.TimeToSave) -> str:
    """How long in words: 30 fortnights, about 1 year and 2 months."""
    if found.done_by is None:
        return f"over {money.LONGEST_YEARS} years"
    text = f"{found.cycles} {_CYCLES[found.rhythm]}{'' if found.cycles == 1 else 's'}"
    months = round((found.done_by - found.start).days / _DAYS_IN_A_MONTH)
    if months < 2 or (found.rhythm == "monthly" and months < 12):
        return text
    years, rest = divmod(months, 12)
    parts = [
        f"{n} {unit}{'' if n == 1 else 's'}" for n, unit in ((years, "year"), (rest, "month")) if n
    ]
    return f"{text}, about {' and '.join(parts)}"


def _paces(
    session: Session, account: int, today: date, cents: int, past: tuple[money.FinishedCycle, ...]
) -> tuple[list[Pace], list[str]]:
    """How long the amount takes at each rate, and why a rate gives no answer."""
    paces, missing = [], []
    average = money.average_rate(session, account, today, past)
    if average is None:
        missing.append("No finished cycle can be used yet, so there is only the target to go by.")
    rates: tuple[tuple[RateName, Fraction | None], ...] = (
        ("savings target", money.target_rate(session, account, today)),
        ("average of recent finished cycles", average),
    )
    for name, rate in rates:
        if rate is None:
            continue
        if rate <= 0:
            missing.append(f"At the {name}, nothing is being saved, so it is never reached.")
            continue
        found = money.time_to_save(session, account, today, cents, rate)
        paces.append(
            Pace(
                rate=name,
                saved_each_cycle=dollars(round(rate)),
                takes=_takes(found),
                done_by=found.done_by,
            )
        )
    return paces, missing


def goal_status(
    session: Session,
    account: int,
    today: date,
    amount: float | None,
    already_saved: float | None,
) -> GoalStatus:
    found = cycle(session, account, "current", today)
    plan = money.plan(session, account, today)
    if plan is None:
        return GoalStatus(as_of=found.as_of, today=today, missing=(NO_BUDGET,))
    saved = None
    if found.through:
        saved = money.saved(session, account, found.start, found.through)
        missing = gaps(found.gaps, found.start, found.through)
    else:
        missing = ["Budgie has no data for this cycle yet."]
    past = money.finished(session, account, found.as_of, today)
    kept = []
    for each in past:
        first, last = each.cycle.start, each.cycle.end - DAY
        if each.saved is None:
            missing.append(
                f"Not every transaction is in for {days(first, last)}, so that cycle is left out."
            )
            continue
        kept.append(
            PastCycle(
                first_day=first,
                last_day=last,
                saved=dollars(each.saved),
                target=dollars(each.target),
                target_met=each.saved >= each.target,
            )
        )
    status = GoalStatus(
        as_of=found.as_of,
        today=today,
        missing=tuple(missing),
        first_day=found.start,
        last_day=found.end - DAY,
        saved=None if saved is None else dollars(saved),
        savings_target=dollars(plan.target),
        still_to_save=None if saved is None else _still_to_save(saved, plan.target),
        recent_finished_cycles=tuple(kept),
    )
    wanted, have = _cents(amount), _cents(already_saved) or 0
    if wanted is None:
        return status
    paces, unknown = (
        _paces(session, account, today, wanted - have, past) if wanted > have else ([], [])
    )
    return status.model_copy(
        update={
            "missing": (*missing, *unknown),
            "amount": dollars(wanted),
            "already_saved": dollars(have) if have else None,
            "amount_to_save": dollars(max(0, wanted - have)),
            "how_long": tuple(paces),
            "assumes": "All saving from the next cycle on goes to this, with no interest, "
            + ("on top of what is already saved." if have else "starting from nothing."),
        }
    )


def balance(session: Session, account: int, today: date, until: date | None) -> BalanceProjection:
    _not_past(until, today)
    now = _now(session, account, today)
    shared = BalanceProjection(as_of=now.as_of, today=today, missing=now.missing)
    if now.figures is None or now.outdated:
        return shared
    cash, payday = now.figures.projection, now.figures.next_payday
    if cash is None or payday is None:
        return shared
    other_day = (f"Budgie can only work this out for just before the next payday, {day(payday)}.",)
    plan = money.plan(session, account, now.figures.as_of)
    assert plan
    names = money.line_names(session, account, plan)
    held: dict[str, int] = defaultdict(int)
    for cut in cash.cuts:
        held[cut.slug] += cut.cents
    return BalanceProjection(
        as_of=now.as_of,
        today=today,
        missing=(*now.missing, *(other_day if until and until != payday else ())),
        until_payday=payday,
        last_known_balance=dollars(cash.closing),
        bills_still_to_come=dollars(cash.charges),
        still_to_save=dollars(cash.saving),
        day_to_day_spending_expected=dollars(cash.flexible),
        expected_balance=dollars(cash.balance),
        buffer=dollars(cash.buffer),
        falls_short_by=dollars(cash.gap) if cash.gap else None,
        could_hold_back=tuple(
            HoldBack(line=names.get(slug, slug), amount=dollars(cents))
            for slug, cents in held.items()
        ),
        still_short_after_that=dollars(cash.uncovered) if cash.uncovered else None,
    )


# Missing rows further back than this say little about what is due next.
_LATELY = DAY * 90


def recurring_items(
    session: Session, account: int, today: date, kind: RecurringKind | None, limit: int
) -> RecurringItems:
    as_of = ledger.as_of(session, account, today)
    if as_of is None:
        return RecurringItems(as_of=None, today=today, missing=("Budgie has no transactions yet.",))
    regular: list[RecurringItem] = []
    stopped: list[RecurringItem] = []
    unsure: list[RecurringItem] = []
    a_year = 0
    report = recurring.detect(session, account, as_of)
    paid = {
        (row.merchant_id, row.amount_cents > 0): row.posted_date
        for row in sorted(
            ledger.movements(session, account, through=as_of), key=lambda r: r.posted_date
        )
    }
    for item in sorted(report.items, key=lambda i: (i.next_due, i.name)):
        # The code says "commitment" for what people call a bill.
        named: RecurringKind = "bill" if item.kind == "commitment" else item.kind
        if kind and named != kind:
            continue
        # A bill that moved to another day misses its old dates, and is still being paid.
        last = max(item.last, paid.get((item.merchant_id, named == "income"), item.last))
        missed = item.missed_since(last)
        moved = item.missed_since(item.last) > missed
        due = None if moved or missed > 1 else item.next_due
        waiting = due is not None and due <= today
        row = RecurringItem(
            name=item.name,
            kind=named,
            how_often=item.rhythm,
            usual_amount=dollars(item.amount),
            last_paid=last,
            next_due=None if waiting else due,
            due_but_not_seen_yet=due if waiting else None,
            new_price=None if item.new_price is None else dollars(item.new_price),
            missed_in_a_row=missed or None,
            confirmed=item.accepted,
        )
        # A subscription is one whether or not it was confirmed. A weekly coffee is no bill.
        if not item.accepted and (named != "subscription" or item.needs_review):
            unsure.append(row)
        elif missed > 1:
            stopped.append(row)
        else:
            regular.append(row)
            a_year += item.a_year if named != "income" else 0

    def cut(rows: list[RecurringItem]) -> RecurringList:
        return RecurringList(count=len(rows), items=tuple(rows[:limit]))

    return RecurringItems(
        as_of=as_of,
        today=today,
        missing=tuple(gaps(report.gaps, as_of - _LATELY, as_of)),
        regular=cut(regular),
        total_a_month=dollars(round(a_year / 12)) if a_year else None,
        total_a_year=dollars(a_year) if a_year else None,
        may_have_stopped=cut(stopped) if stopped else None,
        looks_regular_but_not_confirmed=cut(unsure) if unsure else None,
    )
