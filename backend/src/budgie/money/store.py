"""Confirm only the reviewed version, inside the caller's transaction."""

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie import accounts, categorise, cycles

from .approval import amount_for, review
from .models import ApprovedLine, Plan, PlanPreview, Terms
from .pay import Wage
from .proposal import propose
from .tables import Amount, BudgetLine, BudgetPayer, CategoryMapping, Goal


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
            or (approval.resumed_balance is not None and approval.resumed_balance < 0)
            or sum(approval.regular_amounts.values()) + approval.regular_target
            > draft.regular_income
        ):
            raise ValueError("Resolve the shortfall before confirming")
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
        if draft.choices.income is None:
            for payer in draft.payers:
                assert payer.rate
                session.add(
                    BudgetPayer(
                        account_id=account_id,
                        effective=start,
                        merchant_id=payer.merchant_id,
                        **payer.rate.model_dump(),
                    )
                )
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
            terms = approval.standing.get(slug)
            if not terms:
                raise ValueError("Missing amount to resume")
            until = choice.until if slug in choice.amounts else None
            session.add(
                Amount(
                    account_id=account_id,
                    effective=start,
                    slug=slug,
                    **terms.model_dump(),
                    temporary=choice.amounts[slug] if until else None,
                    until=until,
                )
            )


def _amount(row: Amount, cycle: cycles.Cycle) -> int:
    if row.temporary is not None and row.until and cycle.start < row.until:
        return cycle.share(row.temporary)
    return amount_for(Terms.model_validate(row, from_attributes=True), cycle)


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
    rates = [
        Wage.model_validate(row, from_attributes=True)
        for row in session.scalars(select(BudgetPayer).filter_by(**key))
    ]
    joined = session.execute(
        select(BudgetLine, Amount)
        .join(Amount)
        .filter(BudgetLine.account_id == account_id, BudgetLine.effective == goal.effective)
    )
    mapping: dict[str, list[str]] = {}
    for row in session.scalars(select(CategoryMapping).filter_by(**key)):
        mapping.setdefault(row.slug, []).append(row.category)
    lines = {
        line.slug: ApprovedLine(
            kind=line.kind,
            speed=line.speed,
            amount=_amount(amount, cycle),
            categories=tuple(sorted(mapping[line.slug])),
        )
        for line, amount in joined
    }
    return Plan(
        cycle=cycle,
        effective=goal.effective,
        target=cycle.share(goal.target),
        expected=sum(rate.share(cycle) for rate in rates) if rates else cycle.share(goal.expected),
        lines=lines,
    )


def line_names(session: Session, account_id: int, current: Plan) -> dict[str, str]:
    """What to call each budget line. A line made by merging categories has its own slug."""
    names = {c.slug: c.name for c in categorise.categories(session, account_id)}
    names["other"] = "Everything else"
    return {slug: names.get(slug, slug.replace("_", " ").capitalize()) for slug in current.lines}
