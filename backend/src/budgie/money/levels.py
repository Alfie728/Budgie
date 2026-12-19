"""Use achieved whole weeks, never the cheapest weeks of each line separately."""

from datetime import date
from fractions import Fraction
from typing import Literal

from budgie.cycles import Cycle
from budgie.cycles.calendar import PER_YEAR

from .models import Level, Line


def spread(annual: int, cycle: Cycle, index: int = 0) -> int:
    periods = PER_YEAR[cycle.settings.rhythm]
    amount, remainder = divmod(annual, periods)
    return cycle.share(amount + int(index % periods < remainder))


def _divide(limit: int, lines: list[Line], weeks: list[int]) -> dict[str, int]:
    weights = {line.slug: max(0, sum(line.history[i] for i in weeks)) for line in lines}
    protected = {
        line.slug: line.amount or 0
        for line in lines
        if line.spending_weeks and set(weeks).isdisjoint(line.spending_weeks)
    }
    remaining = max(0, limit - sum(protected.values()))
    total = sum(weights.values()) or 1
    shares = {k: divmod(w * remaining, total) for k, w in weights.items() if w}
    amounts = {k: q for k, (q, _) in shares.items()}
    leftover = remaining - sum(amounts.values())
    for key in sorted(shares, key=lambda k: (-shares[k][1], k))[:leftover]:
        amounts[key] += 1
    return dict.fromkeys(weights, 0) | amounts | protected


def suggest(
    lines: list[Line], expected: int, income: int, saved: int, cycle: Cycle
) -> tuple[tuple[Level, ...], dict[str, str]]:
    amounts = {line.slug: line.amount or 0 for line in lines}
    target = max(0, round(Fraction(expected * saved, income)))
    levels = [
        Level(
            name="Hold" if saved >= 0 else "Break even",
            target=target,
            amounts=amounts,
            balance=expected - sum(amounts.values()) - target,
        )
    ]
    reasons: dict[str, str] = {}
    fixed = {line.slug: line.amount or 0 for line in lines if line.kind != "flexible"}
    lines = [line for line in lines if line.kind == "flexible"]
    totals = [sum(line.history[i] for line in lines) for i in range(13)]
    cutoffs: dict[Literal["Steady", "Stretch"], int] = {"Steady": 4, "Stretch": 3}
    for name, rank in cutoffs.items():
        limit = max(0, sorted(totals)[rank - 1])
        weeks = [i for i, total in enumerate(totals) if total <= limit]
        allowance = spread(limit * 52, cycle)
        target = expected - allowance - sum(fixed.values())
        if target <= levels[-1].target:
            reasons[name] = "same target" if target == levels[-1].target else "lower target"
            continue
        split = fixed | _divide(allowance, lines, weeks)
        levels.append(
            Level(
                name=name,
                target=target,
                limit=limit,
                weeks=len(weeks),
                amounts=split,
                balance=expected - target - sum(split.values()),
            )
        )
    return tuple(levels), reasons


def period_index(since: date, cycle: Cycle) -> int:
    if cycle.settings.rhythm == "monthly":
        return (cycle.start.year - since.year) * 12 + cycle.start.month - since.month
    return (cycle.start - since).days // (7 if cycle.settings.rhythm == "weekly" else 14)
