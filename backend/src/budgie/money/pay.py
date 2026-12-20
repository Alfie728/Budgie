"""Confirmed wage estimates are fixed. A shorter cycle's share depends on its dates."""

from datetime import date
from fractions import Fraction

from pydantic import NonNegativeInt

from budgie.cycles import Cycle
from budgie.cycles.calendar import PER_YEAR, Schedule

MONTHLY_PAYMENTS = {"weekly": 4, "fortnightly": 2, "monthly": 1}


def portion(cents: int, received: date, due: date, start: date, end: date) -> int:
    """Cumulative rounding allocates each cent once across adjacent periods."""
    daily = Fraction(cents, (due - received).days)
    return round(daily * (end - received).days) - round(daily * (start - received).days)


class Wage(Schedule):
    cents: NonNegativeInt

    def share(self, cycle: Cycle) -> int:
        rhythm = cycle.settings.rhythm
        if rhythm == "monthly":
            return cycle.share(self.cents * MONTHLY_PAYMENTS[self.rhythm])
        if PER_YEAR[rhythm] <= PER_YEAR[self.rhythm]:
            return cycle.share(self.cents * (PER_YEAR[self.rhythm] // PER_YEAR[rhythm]))
        # Difference of cumulative shares carries cents across adjacent cycles.
        due = self.containing(cycle.start)
        total = 0
        while due < cycle.end:
            end = self.shift(due, 1)
            total += portion(self.cents, due, end, max(due, cycle.start), min(end, cycle.end))
            due = end
        return total
