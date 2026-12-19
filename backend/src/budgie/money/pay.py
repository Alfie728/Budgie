"""Confirmed wage estimates are fixed. A shorter cycle's share depends on its dates."""

from fractions import Fraction

from pydantic import NonNegativeInt

from budgie.cycles import Cycle
from budgie.cycles.calendar import PER_YEAR, Schedule

MONTHLY_PAYMENTS = {"weekly": 4, "fortnightly": 2, "monthly": 1}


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
            daily = Fraction(self.cents, (end - due).days)
            start_day = (max(due, cycle.start) - due).days
            end_day = (min(end, cycle.end) - due).days
            total += round(daily * end_day) - round(daily * start_day)
            due = end
        return total
