"""Cash movements before payday, separately from budget set-asides (decision 119)."""

from datetime import date
from fractions import Fraction

from sqlalchemy.orm import Session

from budgie import recurring
from budgie.cycles.calendar import DAY
from budgie.model import Model

from .comparison import Comparison
from .models import Plan, Speed
from .store import plan


class Cut(Model):
    slug: str
    speed: Speed
    effective: date
    cents: int


class Projection(Model):
    closing: int
    charges: int
    saving: int
    flexible: int
    balance: int
    buffer: int
    gap: int
    cuts: tuple[Cut, ...]
    uncovered: int


def project(
    session: Session,
    account_id: int,
    current: Plan,
    report: recurring.Detection,
    payday: date,
    saved: int,
    lines: dict[str, Comparison],
    carry: int,
) -> Projection | None:
    closing = report.coverage.closing
    if closing is None:
        return None
    buffer = current.cycle.settings.buffer
    assert buffer is not None
    charges = flexible = 0
    saving = max(0, current.target - saved)
    options: list[Cut] = []
    period = current
    while True:
        cycle = period.cycle
        end = min(cycle.end, payday)
        if cycle.start > report.as_of and cycle.end <= payday:
            saving += period.target
        left = {
            slug: line.amount - (lines[slug].actual if cycle.start <= report.as_of else 0)
            for slug, line in period.lines.items()
            if line.kind == "flexible"
        }
        categories = period.categories
        for item in report.items:
            if not item.confirmed or item.needs_review or not item.category:
                continue
            slug = categories.get(item.category)
            if not slug:
                continue
            for due in item.dates(cycle.start, end):
                if due in item.matches:
                    continue
                charges += item.amount
                if slug in left:
                    left[slug] -= min(item.amount, max(0, left[slug]))
                if due > report.as_of:
                    options.append(
                        Cut(
                            slug=slug,
                            speed=period.lines[slug].speed,
                            effective=due,
                            cents=item.amount,
                        )
                    )

        # Only the adjustable portion is spread over days. A scheduled
        # charge is paid in full on its due date, even in a partial cycle.
        start = max(report.as_of + DAY, cycle.start)
        unspent = sum(left.values()) + carry
        if start < end:
            fraction = Fraction((end - start).days, (cycle.end - start).days)
            allowance = round(max(0, unspent) * fraction)
            flexible += allowance
            for slug in sorted(left):
                if period.lines[slug].speed == "now":
                    cents = min(allowance, round(max(0, left[slug]) * fraction))
                    if cents:
                        options.append(Cut(slug=slug, speed="now", effective=start, cents=cents))
                        allowance -= cents
        if end == payday:
            break
        carry = min(0, unspent)
        following = plan(session, account_id, end)
        assert following
        period = following
    balance = closing - charges - saving - flexible
    gap = max(0, buffer - balance)
    uncovered = gap
    cuts = []
    for cut in sorted(options, key=lambda c: (c.effective, c.speed != "now", c.slug)):
        if cut.speed != "months" and cut.cents and uncovered:
            cents = min(cut.cents, uncovered)
            cuts.append(cut.model_copy(update={"cents": cents}))
            uncovered -= cents
    return Projection(
        closing=closing,
        charges=charges,
        saving=saving,
        flexible=flexible,
        balance=balance,
        buffer=buffer,
        gap=gap,
        cuts=tuple(cuts),
        uncovered=uncovered,
    )
