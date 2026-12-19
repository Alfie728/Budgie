"""Local calendar arithmetic shared by recurring payments and budget cycles."""

from calendar import monthrange
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Literal

from budgie.model import Model

Rhythm = Literal["weekly", "fortnightly", "monthly"]
PER_YEAR = {"weekly": 52, "fortnightly": 26, "monthly": 12}
DAY = timedelta(days=1)
_DAYS = {"weekly": 7, "fortnightly": 14}


def month(day: date, offset: int, *, preferred: int | None = None) -> date:
    year, index = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return date(year, index + 1, min(preferred or day.day, monthrange(year, index + 1)[1]))


class Schedule(Model):
    rhythm: Rhythm
    anchor: date

    def periods_since(self, since: date, day: date) -> int:
        if self.rhythm == "monthly":
            return (day.year - since.year) * 12 + day.month - since.month
        return (day - since).days // _DAYS[self.rhythm]

    def shift(self, due: date, count: int) -> date:
        if self.rhythm == "monthly":
            return month(due, count, preferred=self.anchor.day)
        return due + DAY * count * _DAYS[self.rhythm]

    def containing(self, day: date) -> date:
        if self.rhythm == "monthly":
            start = self.shift(day, 0)
            return start if start <= day else self.shift(start, -1)
        return day - DAY * ((day - self.anchor).days % _DAYS[self.rhythm])

    def dates(self, start: date, end: date) -> Iterator[date]:
        due = self.containing(start)
        while due < end:
            if due >= start:
                yield due
            due = self.shift(due, 1)
