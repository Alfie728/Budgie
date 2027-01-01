"""The two panel pages, put together from the domain's own figures."""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from budgie import categorise, ledger, money

from . import shapes


def _shared(period: shapes.PanelPeriod) -> dict[str, Any]:
    return dict(period)


def _find(session: Session, account_id: int, start: date | None, today: date) -> shapes.PanelPeriod:
    """`start` is a period's first day, or None for the period containing today."""
    found = money.find(session, account_id, start or today, today)
    if start and found.start != start:
        raise money.UnknownPeriod
    return shapes.PanelPeriod(
        **found.model_dump(exclude={"current", "gaps"}),
        gaps=found.gaps,
        status=shapes.status(found.end, today),
        today=today,
        next=None if found.current else found.end,
    )


def overview(
    session: Session, account_id: int, start: date | None, today: date
) -> shapes.BudgetOverview | shapes.SpendingOverview | shapes.NoDataOverview:
    period = _find(session, account_id, start, today)
    shared = _shared(period)
    if period.through is None:
        return shapes.NoDataOverview.model_validate(shared)
    names = {c.slug: c.name for c in categorise.categories(session, account_id)}
    if period.basis:
        spent = money.spending(session, account_id, period.start, period.through)
        rows = [
            shapes.SpendingRow(slug=slug, name=names[slug], spent=cents)
            for slug, cents in sorted(spent.items(), key=lambda pair: (-pair[1], pair[0]))
        ]
        return shapes.SpendingOverview.model_validate(
            shared
            | dict(
                lines=tuple(rows),
                total=sum(spent.values()),
            )
        )
    figures = money.overview(session, account_id, period.through)
    plan = money.plan(session, account_id, period.through)
    assert plan and figures.income is not None
    assert figures.saved is not None and figures.target is not None
    lines_named = money.line_names(session, account_id, plan)
    current = period.status == "current"
    safe = figures.safe_to_spend if current else None
    kinds: list[money.Kind] = ["flexible", "fixed", "reserve"]
    lines = [
        shapes.BudgetRow(
            slug=slug,
            name=lines_named[slug],
            categories=tuple(names[c] for c in plan.lines[slug].categories),
            kind=plan.lines[slug].kind,
            since=line.start,
            budget=line.planned,
            actual=line.actual,
            difference=line.difference,
            missing=line.missing,
            changed=line.changed,
            extra=line.extra,
            gaps=line.gaps,
        )
        for slug, line in figures.lines.items()
    ]
    # "Everything else" goes last, whatever its size.
    lines.sort(key=lambda r: (r.slug == "other", kinds.index(r.kind), -(r.budget or 0), r.slug))
    return shapes.BudgetOverview.model_validate(
        shared
        | dict(
            lines=tuple(lines),
            income=figures.income,
            saved=figures.saved,
            target=figures.target,
            next_payday=figures.next_payday if current else None,
            safe_to_spend=shapes.SafeToSpend(
                **safe.model_dump(include=set(shapes.SafeToSpend.model_fields))
            )
            if safe
            else None,
            cash=figures.projection if current else None,
            withheld=tuple(m for m in figures.missing if m != "plan") if current else (),
            # Money carried from the last cycle makes a gap there matter here too.
            gaps=figures.gaps if current else period.gaps,
        )
    )


def _row(movement: ledger.Movement) -> shapes.TransactionRow:
    return shapes.TransactionRow(
        id=movement.id,
        date=movement.posted_date,
        name=movement.merchant or movement.description,
        memo=movement.memo,
        location=movement.location,
        amount=movement.amount_cents,
        category=movement.category,
        # A row whose payee is unclear can only be changed by itself.
        merchant_id=movement.merchant_id if movement.merchant else None,
        single=movement.override,
    )


def transactions(
    session: Session, account_id: int, start: date | None, today: date
) -> shapes.Transactions:
    """The period's rows, newest first. Showing the review list records the week shown."""
    period = _find(session, account_id, start, today)
    rows: list[ledger.Movement] = []
    if period.through:
        rows = ledger.movements(session, account_id, start=period.start, through=period.through)
    cases = categorise.review(session, account_id, today)
    wanted = {case.transaction_id for case in cases}
    by_id = {m.id: m for m in ledger.movements(session, account_id) if m.id in wanted}
    return shapes.Transactions.model_validate(
        _shared(period)
        | dict(
            rows=tuple(_row(m) for m in reversed(rows)),
            review=tuple(
                shapes.ReviewRow(transaction=_row(by_id[c.transaction_id]), reason=c.reason)
                for c in cases
            ),
            categories=tuple(
                shapes.CategoryChoice(slug=c.slug, name=c.name, group=c.group)
                for c in categorise.categories(session, account_id)
            ),
        )
    )
