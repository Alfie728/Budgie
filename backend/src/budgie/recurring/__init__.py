"""Posted evidence for recurring items (decision 111)."""

from collections import defaultdict
from collections.abc import Collection
from datetime import date
from fractions import Fraction
from statistics import median
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie import accounts, categorise, ledger
from budgie.cycles.calendar import DAY, PER_YEAR, Interval, Schedule, month
from budgie.model import Model

from .tables import Recurring


class Item(Schedule):
    merchant_id: int
    name: str
    memo: str | None
    kind: Literal["income", "commitment", "subscription"]
    amount: int
    last: date
    next_due: date
    missed: tuple[date, ...]
    unverified: tuple[date, ...] = ()
    as_of: date
    new_price: int | None = None
    matches: dict[date, int]
    category: str | None
    tolerance: int
    confirmed: bool = False
    needs_review: bool = False

    @property
    def accepted(self) -> bool:
        """Someone confirmed it, and nothing since has put it in doubt."""
        return self.confirmed and not self.needs_review

    @property
    def missed_in_a_row(self) -> int:
        """How many due dates have gone by unpaid since the last payment."""
        return sum(due > self.last for due in self.missed)

    @property
    def a_year(self) -> int:
        """What it comes to in a year, at its newest price."""
        return (self.new_price or self.amount) * PER_YEAR[self.rhythm]


class Detection(Model):
    items: tuple[Item, ...]
    one_offs: tuple[int, ...]
    destinations: tuple[int, ...]
    as_of: date
    coverage: ledger.Coverage

    @property
    def last_posted(self) -> date | None:
        return self.coverage.last

    @property
    def gaps(self) -> tuple[ledger.Gap, ...]:
        return self.coverage.gaps


def _match(
    schedule: Schedule, rows: list[ledger.Movement], as_of: date, tolerance: int
) -> dict[date, ledger.Movement]:
    dates = schedule.dates(rows[0].posted_date - DAY * tolerance, as_of + DAY * (tolerance + 1))
    edges = [
        (abs((r.posted_date - d).days), d, r.id, r)
        for d in dates
        for r in rows
        if abs((r.posted_date - d).days) <= tolerance
    ]
    taken = set()
    matches = {}
    for _, due, key, row in sorted(edges):
        if due not in matches and key not in taken:
            taken.add(key)
            matches[due] = row
    return matches


# One representative date per possible day of month, weekday or fortnight phase.
# Fitting these independently keeps a delayed first posting from fixing the rhythm.
_PHASES = [Schedule(rhythm="monthly", anchor=date(2000, 1, d)) for d in range(1, 32)]
_PHASES += [Schedule(rhythm="weekly", anchor=date(2000, 1, d)) for d in range(1, 8)]
_PHASES += [Schedule(rhythm="fortnightly", anchor=date(2000, 1, d)) for d in range(1, 15)]
# January, May and March start the three quarterly phases. Each has 31 days.
_PHASES += [
    Schedule(rhythm="quarterly", anchor=date(2000, m, d)) for m in (1, 5, 3) for d in range(1, 32)
]


def _since(rhythm: Interval, as_of: date) -> date:
    """Six months of evidence, a year for quarterly bills and two for yearly ones."""
    return month(as_of, {"quarterly": -12, "yearly": -24}.get(rhythm, -6)) + DAY


def _bank(row: ledger.Movement) -> bool:
    """A bank-initiated payment posts on time. A card purchase can post days later."""
    return (
        row.amount_cents > 0
        or row.memo is not None
        or row.description.lower().startswith("direct debit ")
    )


def _candidate(rows: list[ledger.Movement], as_of: date, saved: Item | None) -> Item | None:
    if saved:
        rows = [r for r in rows if r.posted_date >= _since(saved.rhythm, as_of)]
    if not saved and len(rows) < 3:
        return None
    if not rows:
        assert saved
        missed = tuple(
            saved.dates(
                max(saved.next_due, _since(saved.rhythm, as_of)), as_of - DAY * saved.tolerance
            )
        )
        return saved.model_copy(
            update=dict(
                as_of=as_of,
                matches={},
                confirmed=True,
                missed=missed,
                next_due=saved.shift(missed[-1], 1) if missed else saved.next_due,
            )
        )
    first = rows[0]
    assert first.merchant_id is not None and first.merchant
    income = first.amount_cents > 0
    tolerance = saved.tolerance if saved else 2 if _bank(first) else 4
    best = (-1, 0)
    item = None
    for schedule in [saved] if saved else _PHASES:
        if schedule.rhythm == "quarterly" and income:
            continue
        recent = [r for r in rows if r.posted_date >= _since(schedule.rhythm, as_of)]
        if not saved and len(recent) < 3:
            continue
        matches = _match(schedule, recent, as_of, tolerance)
        if not saved and len(matches) < 3:
            continue
        error = sum(abs((r.posted_date - d).days) for d, r in matches.items())
        if (len(matches), -error) <= best:
            continue
        # A typed due date has no posted evidence. Absence counts from that date.
        start = (
            max(_since(saved.rhythm, as_of), min(saved.matches, default=saved.next_due))
            if saved
            else min(matches)
        )
        missed = tuple(
            d for d in schedule.dates(start, as_of - DAY * tolerance) if d not in matches
        )
        if not saved and len(missed) * 4 > len(matches):
            continue
        ordered = [matches[d] for d in sorted(matches)]
        amounts = [abs(r.amount_cents) for r in ordered]
        amount = saved.amount if saved else round(median(Fraction(cents) for cents in amounts))
        steady = sum(abs(n - amount) * 10 <= amount for n in amounts)
        if not saved and not income and steady * 5 < len(matches) * 4:
            continue
        best = len(matches), -error
        price = None
        if not income and len(amounts) >= 2 and amounts[-2] == amounts[-1] != amount:
            price = amounts[-1]
        latest = ordered[-1] if ordered else first
        item = Item(
            merchant_id=first.merchant_id,
            name=first.merchant,
            memo=first.memo,
            kind=saved.kind
            if saved
            else "income"
            if income
            else "subscription"
            if latest.category == "subscriptions"
            else "commitment",
            rhythm=schedule.rhythm,
            anchor=schedule.anchor,
            amount=amount,
            as_of=as_of,
            last=latest.posted_date if ordered or not saved else saved.last,
            next_due=schedule.shift(max([*matches, *missed]), 1)
            if matches or missed
            else saved.next_due
            if saved
            else as_of,
            missed=missed,
            matches={d: r.id for d, r in matches.items()},
            category=latest.category,
            confirmed=saved is not None,
            new_price=price,
            tolerance=tolerance,
        )
    return item


def detect(session: Session, account_id: int, as_of: date) -> Detection:
    """Re-fit posted evidence. Confirmed schedules and prices stay pinned."""
    saved = {
        (r.merchant_id, r.incoming): Item.model_validate_json(r.evidence)
        for r in session.scalars(
            select(Recurring).where(
                Recurring.account_id == account_id, Recurring.confirmed_on <= as_of
            )
        )
    }
    groups: dict[tuple[int, bool], list[ledger.Movement]] = defaultdict(list)
    # A missing charge retains its confirmed schedule. An explicit reclassification
    # remains visible for review, even after the corrected postings leave the window.
    corrected = {}
    transfers: dict[int, list[ledger.Movement]] = defaultdict(list)
    flows = []
    start = month(as_of, -6) + DAY
    since = _since("yearly", as_of)
    for row in ledger.movements(session, account_id, through=as_of):
        eligible = row.category not in (
            "excluded",
            "savings",
            "own_account_transfer",
        ) and not row.description.lower().startswith(("refund ", "credit interest"))
        if row.posted_date >= start and eligible:
            flows.append(row)
        if not row.merchant or not row.merchant_id:
            continue
        key = row.merchant_id, row.amount_cents > 0
        if row.source == "user" and not row.override and key in saved:
            corrected[key] = row.category
        if row.posted_date < since:
            continue
        if row.posted_date >= start and row.memo is not None and row.source != "user":
            transfers[row.merchant_id].append(row)
        if not eligible:
            continue
        if row.amount_cents > 0 and row.category not in ("income", None):
            continue
        groups[row.merchant_id, row.amount_cents > 0].append(row)
    coverage = ledger.coverage(session, account_id, as_of)
    items = []
    for key in sorted(groups.keys() | saved.keys()):
        if (
            key in saved
            and key not in groups
            and corrected.get(key) in ("excluded", "savings", "own_account_transfer")
        ):
            items.append(
                saved[key].model_copy(
                    update={
                        "as_of": as_of,
                        "needs_review": True,
                        "category": corrected[key],
                        "matches": {},
                        "missed": (),
                    }
                )
            )
        elif item := _candidate(groups.get(key, []), as_of, saved.get(key)):
            # Absence only counts when the entire posting window was observed.
            unverified = tuple(
                day
                for day in item.missed
                if not coverage.covers(day - DAY * item.tolerance, day + DAY * (item.tolerance + 1))
            )
            items.append(
                item.model_copy(
                    update={
                        "missed": tuple(day for day in item.missed if day not in unverified),
                        "unverified": unverified,
                    }
                )
            )
    pay = min(
        (item.amount for item in items if item.kind == "income" and not item.needs_review),
        default=None,
    )
    matched = {key for item in items for key in item.matches.values()}
    one_offs = tuple(
        r.id for r in flows if pay and r.id not in matched and abs(r.amount_cents) >= pay
    )
    destinations = []
    for rows in transfers.values():
        first = rows[0]
        text = f"{first.merchant} {first.memo}".casefold()
        if "sav" in text or "invest" in text or sum(r.amount_cents % 1000 == 0 for r in rows) >= 2:
            destinations.append(first.id)
    return Detection(
        as_of=as_of,
        coverage=coverage,
        items=tuple(items),
        one_offs=tuple(one_offs),
        destinations=tuple(destinations),
    )


def _yearly(row: ledger.Movement, as_of: date) -> Item:
    assert row.merchant_id is not None and row.merchant
    return Item(
        merchant_id=row.merchant_id,
        name=row.merchant,
        memo=row.memo,
        kind="subscription" if row.category == "subscriptions" else "commitment",
        rhythm="yearly",
        anchor=row.posted_date,
        amount=-row.amount_cents,
        last=row.posted_date,
        next_due=month(row.posted_date, 12),
        missed=(),
        as_of=as_of,
        matches={row.posted_date: row.id},
        category=row.category,
        tolerance=2 if _bank(row) else 4,
    )


def yearly(
    session: Session, account_id: int, as_of: date, categories: Collection[str]
) -> Item | None:
    """Suggest a yearly bill from the only charge in these categories in the last year.

    Detection needs three charges, which a yearly bill takes three years to show.
    """
    rows = [
        r
        for r in ledger.movements(session, account_id, start=month(as_of, -12) + DAY, through=as_of)
        if r.category in categories and r.amount_cents < 0
    ]
    if len(rows) != 1 or rows[0].merchant_id is None:
        return None
    return _yearly(rows[0], as_of)


def _known(session: Session, account_id: int, item: Item) -> bool:
    # Detection re-fits a confirmed yearly bill. Only a suggestion needs its charge.
    if item.rhythm != "yearly" or item.confirmed:
        return item in detect(session, account_id, item.as_of).items
    start = month(item.as_of, -12) + DAY
    rows = ledger.movements(session, account_id, start=start, through=item.as_of)
    row = next((r for r in rows if r.id in item.matches.values()), None)
    return row is not None and item == _yearly(row, item.as_of)


def confirm(session: Session, account_id: int, item: Item, due: date | None = None) -> None:
    """Only an unchanged candidate from this account can become a recurring item.

    A yearly bill can take a typed next due date in place of the suggested one.
    """
    with session.begin_nested():
        accounts.lock(session, account_id)
        if not _known(session, account_id, item):
            raise ValueError("Unknown or changed recurring item")
        if due is not None:
            if item.rhythm != "yearly" or due <= item.as_of:
                raise ValueError("Only a yearly bill takes a typed due date, after the upload")
            item = item.model_copy(update={"anchor": due, "next_due": due, "matches": {}})
        if item.confirmed:
            return
        if item.kind == "income" and (item.memo is None or item.category != "income"):
            categorise.correct(
                session,
                account_id,
                next(iter(item.matches.values())),
                "income",
                scope="payer" if item.memo is None else "merchant",
            )
        session.add(
            Recurring(
                account_id=account_id,
                merchant_id=item.merchant_id,
                incoming=item.kind == "income",
                confirmed_on=item.as_of,
                evidence=item.model_copy(update={"confirmed": True}).model_dump_json(),
            )
        )
