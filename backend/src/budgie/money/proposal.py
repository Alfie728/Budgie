"""Posted evidence for the proposed cycle, including zero-spend weeks."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from statistics import median

from sqlalchemy.orm import Session

from budgie import categorise, cycles, ledger, recurring
from budgie.cycles.calendar import DAY, PER_YEAR, month
from budgie.model import Model

from .levels import period_index, spread, suggest
from .models import Choices, Draft, Kind, Line, Payer, Speed
from .tables import previous_amounts


def _pay(item: recurring.Item, wage: int, cycle: cycles.Cycle) -> int:
    rhythm = cycle.settings.rhythm
    if rhythm == "monthly" and item.rhythm != "monthly":
        return cycle.share(wage * (4 if item.rhythm == "weekly" else 2))
    if PER_YEAR[rhythm] <= PER_YEAR[item.rhythm]:
        return cycle.share(wage * (PER_YEAR[item.rhythm] // PER_YEAR[rhythm]))
    # Difference of cumulative shares carries cents across adjacent cycles.
    due = item.containing(cycle.start)
    total = 0
    while due < cycle.end:
        end = item.shift(due, 1)
        daily = Fraction(wage, (end - due).days)
        start_day = (max(due, cycle.start) - due).days
        end_day = (min(end, cycle.end) - due).days
        total += round(daily * end_day) - round(daily * start_day)
        due = end
    return total


class _Evidence(Model):
    start: date
    rows: list[ledger.Movement]
    items: list[recurring.Item]
    complete: bool
    annual_totals: dict[str, int]
    year_complete: bool
    totals: list[ledger.DailyTotal]


def _lines(
    spending: set[str],
    evidence: _Evidence,
    cycle: cycles.Cycle,
    choices: Choices,
    prior: dict[str, tuple[int | None, date]],
) -> list[Line]:
    registration = "car_insurance_and_registration"
    if not choices.combine.keys() <= spending or not all(choices.combine.values()):
        raise ValueError("Unknown spending category or empty line")
    active = (
        {r.category for r in evidence.rows}
        | choices.annual.keys()
        | choices.combine.keys()
        | choices.amounts.keys()
        | choices.kinds.keys()
    )
    if registration in evidence.annual_totals:
        active.add(registration)
    active.update(item.category for item in evidence.items)
    groups: dict[str, list[str]] = defaultdict(list)
    for category in sorted(spending):
        slug = choices.combine.get(category, category if category in active else "other")
        groups[slug].append(category)
    overrides = (
        choices.kinds.keys()
        | choices.speeds.keys()
        | choices.amounts.keys()
        | choices.annual.keys()
    )
    if not overrides <= groups.keys():
        raise ValueError("Unknown budget line")
    lines = []
    for slug, categories in sorted(groups.items()):
        weeks = [0] * 13
        for total in evidence.totals:
            if total.category in categories:
                weeks[(total.day - evidence.start).days // 7] -= total.cents
        bills = [i for i in evidence.items if i.category in categories and i.kind != "income"]
        fixed = sum(i.amount * PER_YEAR[i.rhythm] for i in bills)
        matched = {key for bill in bills for key in bill.matches.values()}
        mixed = bool(bills) and any(
            r.category in categories and r.amount_cents < 0 and r.id not in matched
            for r in evidence.rows
        )
        default: Kind = "flexible"
        if slug in choices.annual or (registration in categories and slug != "other" and not fixed):
            default = "reserve"
        elif fixed and "uncategorised" not in categories and not mixed:
            default = "fixed"
        kind = choices.kinds.get(slug, default)
        if "uncategorised" in categories and kind != "flexible":
            raise ValueError("Uncategorised must remain flexible")
        if kind == "fixed":
            annual = fixed
        elif kind == "reserve":
            annual = choices.annual.get(
                slug, max(0, sum(evidence.annual_totals.get(c, 0) for c in categories))
            )
        else:
            annual = max(0, sum(weeks) * 4)
        speeds: dict[Kind, Speed] = {"fixed": "next bill", "reserve": "months", "flexible": "now"}
        old_annual, since = prior.get(slug, (None, cycle.start))
        if annual != old_annual:
            since = cycle.start
        amount: int | None = spread(annual, cycle, period_index(since, cycle))
        if kind == "flexible" and not evidence.complete and slug != "other":
            amount = None
        if kind == "reserve" and not evidence.year_complete and slug not in choices.annual:
            amount = None
        if mixed and slug not in choices.kinds:
            amount = None
        if slug in choices.amounts:
            amount = cycle.share(choices.amounts[slug])
        lines.append(
            Line(
                since=since,
                history=tuple(weeks),
                spending_weeks=tuple(
                    sorted(
                        {
                            (r.posted_date - evidence.start).days // 7
                            for r in evidence.rows
                            if r.category in categories and r.amount_cents < 0
                        }
                    )
                ),
                mixed=mixed,
                fixed_annual=fixed,
                slug=slug,
                categories=tuple(categories),
                kind=kind,
                speed=choices.speeds.get(slug, speeds[kind]),
                annual=annual,
                amount=amount,
            )
        )
    return lines


def _settings(regular: list[recurring.Item], choices: Choices) -> cycles.Settings:
    by_id = {i.merchant_id: i for i in regular}
    if not choices.wages.keys() <= by_id.keys():
        raise ValueError("Unknown payer")
    if not regular and choices.primary is None:
        if not choices.rhythm or not choices.payday or choices.income is None:
            raise ValueError("Confirm income and schedule")
        settings = cycles.Settings(rhythm=choices.rhythm, payday=choices.payday, buffer=0)
    else:
        primary = (
            regular[0]
            if len(regular) == 1 and choices.primary is None
            else by_id.get(choices.primary or -1)
        )
        if not primary:
            raise ValueError("Choose a confirmed primary payer")
        settings = cycles.Settings(
            rhythm=choices.rhythm or primary.rhythm,
            payday=choices.payday or primary.last,
            primary=primary.merchant_id,
            buffer=0,
        )
    return settings


def propose(
    session: Session, account_id: int, as_of: date, choices: Choices | None = None
) -> Draft:
    """Draft full-cycle terms. Review applies any short first cycle before approval."""
    choices = choices or Choices()
    end = as_of - DAY * as_of.weekday()
    start = end - DAY * 91
    history = ledger.movements(session, account_id, start=start, through=as_of)
    if any(r.amount_cents < 0 and r.category is None for r in history):
        raise ValueError("Categorise the imported history first")
    rows = [r for r in history if start <= r.posted_date < end]
    items = [item for item in recurring.detect(session, account_id, as_of).items if item.confirmed]
    regular = [i for i in items if i.kind == "income"]
    coverage = ledger.coverage(session, account_id, as_of)
    complete = coverage.covers(start, end)
    year_end = as_of.replace(day=1)
    year_start = month(year_end, -12)
    annual_totals: dict[str, int] = defaultdict(int)
    totals = []
    for total in ledger.daily_totals(session, account_id, year_start, as_of + DAY):
        if total.day < year_end:
            annual_totals[total.category] -= total.cents
        if start <= total.day < end:
            totals.append(total)
    settings = _settings(regular, choices)
    payer_ids = {i.merchant_id for i in regular}
    cycle = cycles.preview(session, account_id, as_of, settings)
    # Derive the normal plan once. Only the first, short period takes a share.
    full = cycle.model_copy(update={"start": settings.schedule().containing(cycle.start)})
    payers = []
    extra = 0
    for item in regular:
        payments = [
            r
            for r in history
            if r.merchant_id == item.merchant_id and r.amount_cents > 0 and r.category == "income"
        ]
        sample = [r.amount_cents for r in payments if start <= r.posted_date < end]
        usual = round(median(Fraction(cents) for cents in sample)) if complete and sample else None
        wage = choices.wages.get(item.merchant_id, usual)
        payers.append(
            Payer(
                merchant_id=item.merchant_id,
                usual=usual,
                expected=_pay(item, wage, full) if wage is not None else None,
            )
        )
        if cycle.settings.rhythm == "monthly":
            received = [
                r.amount_cents for r in payments if cycle.start <= r.posted_date < cycle.end
            ]
            extra += sum(received[{"weekly": 4, "fortnightly": 2, "monthly": 1}[item.rhythm] :])
    expected = choices.income
    if expected is None and all(p.expected is not None for p in payers):
        expected = sum(p.expected or 0 for p in payers)
    income = sum(
        r.amount_cents
        for r in rows
        if r.category == "income" and (r.merchant_id in payer_ids or r.source == "user")
    )
    saved = -sum(t.cents for t in totals if t.category == "savings")
    spending = {c.slug for c in categorise.categories(session, account_id) if c.spending}
    previous = previous_amounts(session, account_id, as_of)
    prior = {}
    if previous and cycles.at(session, account_id, as_of).settings.rhythm == settings.rhythm:
        prior = {slug: (row.annual, row.since) for slug, row in previous.items()}
    evidence = _Evidence(
        rows=rows,
        start=start,
        items=items,
        complete=complete,
        annual_totals=dict(annual_totals),
        year_complete=coverage.covers(year_start, year_end),
        totals=totals,
    )
    lines = _lines(spending, evidence, full, choices, prior)
    buffer = (
        round(Fraction(sum(line.annual for line in lines if line.kind == "flexible"), 52))
        if complete
        else None
    )
    cycle = cycle.model_copy(update={"settings": settings.model_copy(update={"buffer": buffer})})
    if (
        expected is not None
        and complete
        and income > 0
        and all(line.amount is not None for line in lines)
    ):
        levels, reasons = suggest(lines, expected, income, saved, full)
    else:
        levels, reasons = (), {"Hold": "incomplete history or no confirmed income"}
    return Draft(
        account_id=account_id,
        as_of=as_of,
        first_posted=coverage.first,
        last_posted=coverage.last,
        gaps=coverage.gaps,
        choices=choices,
        cycle=cycle,
        income=income,
        other_income=sum(
            r.amount_cents
            for r in rows
            if r.category == "income" and r.source == "user" and r.merchant_id not in payer_ids
        ),
        saved=saved,
        regular_income=expected,
        extra_pay=extra,
        lines=tuple(lines),
        payers=tuple(payers),
        levels=levels,
        reasons=reasons,
    )
