"""The balance chain check, with no stored row order (decision 64).

A row is a step between two balances: from the balance before it (balance
minus amount) to the balance after it. A day is complete if its steps can be
lined up from the day before's closing balance, using every step once.
"""

from collections import Counter
from collections.abc import Iterable
from datetime import date
from typing import Protocol

from budgie.model import Model


class Gap(Model):
    """A break in the balance chain: rows are missing after one date and before the other."""

    after: date
    before: date


class Row(Protocol):
    """What the check needs from a transaction."""

    @property
    def posted_date(self) -> date: ...
    @property
    def amount_cents(self) -> int: ...
    @property
    def balance_cents(self) -> int: ...


class _Line(Model):
    """A day's steps in one line.

    A day that ends where it began can be entered at any of its balances, and
    leaves from the same one: it has several `starts` and no single `end`.
    """

    starts: frozenset[int]
    end: int | None


def find_gaps(rows: Iterable[Row]) -> list[Gap]:
    """Gaps over all of an account's rows, given in any order."""
    return trace(rows)[0]


def trace(rows: Iterable[Row]) -> tuple[list[Gap], int | None]:
    """The closing balance is known only if every possible ordering agrees."""
    days: dict[date, list[tuple[int, int]]] = {}
    for row in rows:
        step = (row.balance_cents - row.amount_cents, row.balance_cents)
        days.setdefault(row.posted_date, []).append(step)

    gaps: list[Gap] = []
    closing: frozenset[int] | None = None  # balances the day before may have ended on, if known
    day_before: date | None = None
    for day in sorted(days):
        line = _line_up(days[day])
        if line is None:
            # Rows are missing inside the day itself, so where it ended is not known.
            gaps.append(Gap(after=day_before or day, before=day))
            closing = None
        else:
            carried_on = line.starts if closing is None else closing & line.starts
            if not carried_on:
                assert day_before is not None
                gaps.append(Gap(after=day_before, before=day))
                carried_on = line.starts  # carry on from the day's own starting point
            closing = carried_on if line.end is None else frozenset({line.end})
        day_before = day
    return gaps, next(iter(closing)) if closing and len(closing) == 1 else None


def _line_up(steps: list[tuple[int, int]]) -> _Line | None:
    """Arrange a day's steps end to end, using each once, or None if they cannot be.

    This counts the steps out of and into each balance rather than walking
    them. A walk has to choose when two rows start from the same balance, and
    the wrong choice dead-ends and looks like a gap. The steps line up when
    they are all connected and every balance has as many steps out as in,
    except the start (one more out) and the end (one more in).
    """
    out_of: Counter[int] = Counter()
    into: Counter[int] = Counter()
    touching: dict[int, set[int]] = {}
    for before, after in steps:
        out_of[before] += 1
        into[after] += 1
        touching.setdefault(before, set()).add(after)
        touching.setdefault(after, set()).add(before)

    balances = frozenset(touching)
    first = next(iter(balances))
    reached, to_visit = {first}, [first]
    while to_visit:
        for balance in touching[to_visit.pop()] - reached:
            reached.add(balance)
            to_visit.append(balance)
    if reached != balances:
        return None

    surplus = {balance: out_of[balance] - into[balance] for balance in balances}
    starts = [balance for balance, extra in surplus.items() if extra == 1]
    ends = [balance for balance, extra in surplus.items() if extra == -1]
    if any(abs(extra) > 1 for extra in surplus.values()):
        return None
    if not starts and not ends:
        return _Line(starts=balances, end=None)
    if len(starts) == 1 and len(ends) == 1:
        return _Line(starts=frozenset(starts), end=ends[0])
    return None
