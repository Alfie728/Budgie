"""Local calendar arithmetic shared by recurring payments and budget cycles."""

from calendar import monthrange
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Literal

from budgie.model import Model

Rhythm = Literal["weekly", "fortnightly", "monthly"]
# A bill can also fall due less often than any budget cycle.
Interval = Literal["weekly", "fortnightly", "monthly", "quarterly", "yearly"]
PER_YEAR = {"weekly": 52, "fortnightly": 26, "monthly": 12, "quarterly": 4, "yearly": 1}
DAY = timedelta(days=1)
_DAYS = {"weekly": 7, "fortnightly": 14}
_MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}


def month(day: date, offset: int, *, preferred: int | None = None) -> date:
    year, index = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return date(year, index + 1, min(preferred or day.day, monthrange(year, index + 1)[1]))


def _months(since: date, day: date) -> int:
    return (day.year - since.year) * 12 + day.month - since.month


class Schedule(Model):
    rhythm: Interval
    anchor: date

    def periods_since(self, since: date, day: date) -> int:
        if self.rhythm in _MONTHS:
            return _months(since, day) // _MONTHS[self.rhythm]
        return (day - since).days // _DAYS[self.rhythm]

    def shift(self, due: date, count: int) -> date:
        if self.rhythm in _MONTHS:
            return month(due, count * _MONTHS[self.rhythm], preferred=self.anchor.day)
        return due + DAY * count * _DAYS[self.rhythm]

    def containing(self, day: date) -> date:
        if self.rhythm in _MONTHS:
            step = _MONTHS[self.rhythm]
            offset = _months(self.anchor, day) // step * step
            start = month(self.anchor, offset)
            return start if start <= day else month(self.anchor, offset - step)
        return day - DAY * ((day - self.anchor).days % _DAYS[self.rhythm])

    def dates(self, start: date, end: date) -> Iterator[date]:
        due = self.containing(start)
        while due < end:
            if due >= start:
                yield due
            due = self.shift(due, 1)
