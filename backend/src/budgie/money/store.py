"""Confirm only the reviewed version, inside the caller's transaction."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie import accounts, cycles

from .approval import review
from .levels import period_index, spread
from .models import Plan, PlanPreview
from .proposal import propose
from .tables import Amount, BudgetLine, CategoryMapping, Goal, previous_amounts


def confirm(session: Session, account_id: int, approval: PlanPreview) -> None:
    draft = approval.draft
    with session.begin_nested():
        accounts.lock(session, account_id)
        if draft.account_id != account_id:
            raise ValueError("Draft belongs to another account")
        fresh = propose(session, account_id, draft.as_of, draft.choices)
        if review(fresh, approval.selection) != approval:
            raise ValueError("Evidence changed, review the plan again")
        assert draft.regular_income is not None
        if (
            approval.balance < 0
            or sum(approval.regular_amounts.values()) + approval.regular_target
            > draft.regular_income
        ):
            raise ValueError("Resolve the shortfall before confirming")
        previous = previous_amounts(session, account_id, draft.as_of)
        settings = draft.cycle.settings.model_copy(update={"buffer": approval.buffer})
        cycle = cycles.configure(session, account_id, draft.as_of, settings)
        start = cycle.start
        session.add(
            Goal(
                account_id=account_id,
                effective=start,
                target=approval.regular_target,
                expected=draft.regular_income,
            )
        )
        session.flush()
        for line in draft.lines:
            session.add(
                BudgetLine(
                    account_id=account_id,
                    effective=start,
                    slug=line.slug,
                    kind=line.kind,
                    speed=line.speed,
                )
            )
        session.flush()
        for line in draft.lines:
            for category in line.categories:
                session.add(
                    CategoryMapping(
                        account_id=account_id, effective=start, slug=line.slug, category=category
                    )
                )
            slug = line.slug
            choice = approval.selection
            cents = approval.regular_amounts[slug]
            annual: int | None = line.annual
            since = line.since
            prior = previous.get(slug)
            if slug in draft.choices.amounts or slug in approval.changes:
                annual = None
            temporary = until = None
            if choice.until and slug in choice.amounts:
                temporary, until = cents, choice.until
                if prior:
                    cents, annual, since = prior.cents, prior.annual, prior.since
                elif line.amount is not None:
                    cents, annual = (
                        line.amount,
                        None if slug in draft.choices.amounts else line.annual,
                    )
                else:
                    raise ValueError("Missing amount to resume")
            session.add(
                Amount(
                    account_id=account_id,
                    effective=start,
                    slug=slug,
                    cents=cents,
                    annual=annual,
                    since=since,
                    temporary=temporary,
                    until=until,
                )
            )


def _amount(row: Amount, cycle: cycles.Cycle) -> int:
    if row.temporary is not None and row.until and cycle.start < row.until:
        return cycle.share(row.temporary)
    if row.annual is None:
        return cycle.share(row.cents)
    return spread(row.annual, cycle, period_index(row.since, cycle))


def plan(session: Session, account_id: int, day: date) -> Plan | None:
    goal = session.scalar(
        select(Goal)
        .where(Goal.account_id == account_id, Goal.effective <= day)
        .order_by(Goal.effective.desc())
        .limit(1)
    )
    if not goal:
        return None
    cycle = cycles.at(session, account_id, day)
    key = dict(account_id=account_id, effective=goal.effective)
    lines = session.scalars(select(BudgetLine).filter_by(**key)).all()
    mapping = session.scalars(select(CategoryMapping).filter_by(**key))
    amounts = session.scalars(select(Amount).filter_by(**key))
    return Plan(
        cycle=cycle,
        effective=goal.effective,
        target=cycle.share(goal.target),
        expected=cycle.share(goal.expected),
        amounts={r.slug: _amount(r, cycle) for r in amounts},
        categories={r.category: r.slug for r in mapping},
        kinds={r.slug: r.kind for r in lines},
        speeds={r.slug: r.speed for r in lines},
    )
