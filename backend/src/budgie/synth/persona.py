"""The first persona: paid fortnightly on Fridays. Every name and figure is invented.

The repo is public, so nothing here comes from anyone's real spending (decision 69).
"""

import random
from calendar import FRIDAY, SATURDAY, SUNDAY, THURSDAY, TUESDAY, WEDNESDAY
from datetime import date, timedelta

from budgie.model import Model
from budgie.synth.history import (
    Kind,
    Label,
    Planned,
    Plant,
    TrueEvent,
    card_posting,
    is_posting_day,
    next_posting_day,
)

START = date(2024, 12, 1)
END = date(2026, 11, 30)
OPENING_CENTS = 125040

CARD = "Card xx4821"
FIRST_PAYDAY = date(2024, 12, 6)
PAY_CENTS = 241560
# Days into each fortnight, counted from a payday.
_PAYDAY, _DAY_AFTER_PAYDAY = 0, 1


class Merchant(Model):
    # The trading name the export prints, such as `Example Eats (Sydney)`.
    export: str
    # The raw text the statement prints, such as `EXAMPLE EATS SYDNEY NS AUS`.
    statement: str


GROCER = Merchant(
    export="Example Grocer (Sampleville)", statement="EXAMPLE GROCER SAMPLEVILLE NS AUS"
)
DELIVERY = Merchant(export="Example Eats (Sydney)", statement="EXAMPLE EATS SYDNEY NS AUS")
CAFE = Merchant(export="Example Cafe (Sydney)", statement="EXAMPLE CAFE SYDNEY NS AUS")
FAST_FOOD = (
    Merchant(export="Example Burger (Mockford)", statement="EXAMPLE BURGER MOCKFORD NS AUS"),
    Merchant(
        export="Sample Fried Chicken (Sydney)", statement="SAMPLE FRIED CHICKEN SYDNEY NS AUS"
    ),
)
# More than ten tea shops, two of them stalls paid through Square.
TEA_SHOPS = (
    Merchant(
        export="Example Tea House (via Sq)", statement="SQ *EXAMPLE TEA HOUSE MOCKFORD NS AUS"
    ),
    Merchant(export="Sample Boba (Sydney)", statement="SAMPLE BOBA SYDNEY NS AUS"),
    Merchant(export="Leaf Example (Sampleville)", statement="LEAF EXAMPLE SAMPLEVILLE NS AUS"),
    Merchant(export="Teacup Sample (Mockford)", statement="TEACUP SAMPLE MOCKFORD NS AUS"),
    Merchant(export="Example Pearl Tea (Sydney)", statement="EXAMPLE PEARL TEA SYDNEY NS AUS"),
    Merchant(export="Sample Chai Bar (via Sq)", statement="SQ *SAMPLE CHAI BAR SYDNEY NS AUS"),
    Merchant(export="Example Matcha (Sampleville)", statement="EXAMPLE MATCHA SAMPLEVILLE NS AUS"),
    Merchant(export="Brew Sample (Mockford)", statement="BREW SAMPLE MOCKFORD NS AUS"),
    Merchant(export="Example Milk Tea (Sydney)", statement="EXAMPLE MILK TEA SYDNEY NS AUS"),
    Merchant(
        export="Sample Tea Garden (Sampleville)", statement="SAMPLE TEA GARDEN SAMPLEVILLE NS AUS"
    ),
    Merchant(export="Example Oolong (Mockford)", statement="EXAMPLE OOLONG MOCKFORD NS AUS"),
    Merchant(export="Sample Taro Tea (Sydney)", statement="SAMPLE TARO TEA SYDNEY NS AUS"),
)
MUSIC = Merchant(export="Sample Music Co (Sydney)", statement="SAMPLE MUSIC CO SYDNEY NS AUS")
STORAGE = Merchant(export="Example Cloud Storage", statement="EXAMPLE CLOUD STORAGE SYDNEY AUS")
# A week away with five restaurant visits: a decoy for habit detection.
HOLIDAY_RESTAURANTS = (
    Merchant(export="Example Grill (Coastville)", statement="EXAMPLE GRILL COASTVILLE NS AUS"),
    Merchant(export="Sample Bistro (Coastville)", statement="SAMPLE BISTRO COASTVILLE NS AUS"),
    Merchant(
        export="Example Fish House (Coastville)", statement="EXAMPLE FISH HOUSE COASTVILLE NS AUS"
    ),
)
HOLIDAY_FIRST, HOLIDAY_LAST = date(2025, 7, 14), date(2025, 7, 18)

# Awkward rows.
IDENTICAL_COFFEES = date(2025, 6, 10)
# A purchase, its refund, then another purchase of the same size, all posted together. The
# two purchases leave the same balance on the same day: rows alike in date, amount and
# balance (decision 74).
TWIN_BOUGHT, TWIN_BOUGHT_AGAIN = date(2025, 10, 4), date(2025, 10, 5)
BAKERY = Merchant(export="Example Bakery (Sydney)", statement="EXAMPLE BAKERY SYDNEY NS AUS")
BAKERY_REFUND = Merchant(
    export="Refund Example Bakery (Sydney)", statement="Refund EXAMPLE BAKERY SYDNEY NS AUS"
)
ESPRESSO = Merchant(
    export="Sample Espresso Bar (Mockford)", statement="SAMPLE ESPRESSO BAR MOCKFORD NS AUS"
)
TWIN_CENTS = 1000
# On the Saturday after payday, after the rent, everything above this goes to savings.
KEEP_CENTS = 90000
# Savings top up the everyday account before the holiday.
FROM_SAVINGS_DAY, FROM_SAVINGS_CENTS = date(2025, 7, 12), 150000
# A large one-off overdraws the account. A fee follows that day, and savings cover the
# overdraft the next day anything posts. It is bought in the week after a payday, when
# the balance is at most the buffer, so it always overdraws.
LARGE_ONE_OFF_DAY, LARGE_ONE_OFF_CENTS = date(2026, 3, 17), 249900
ELECTRONICS = Merchant(
    export="Example Electronics (Sydney)", statement="EXAMPLE ELECTRONICS SYDNEY NS AUS"
)
OVERDRAW_FEE_CENTS = 1500
COVER_CENTS = 250000

RENT_CENTS = 78000
GYM_CENTS = 1495
STREAMING_CENTS = 1699
STORAGE_CENTS = 449
# The music subscription rises in price once.
MUSIC_CENTS, MUSIC_RISEN_CENTS, MUSIC_RISES = 1299, 1399, date(2025, 8, 1)


# An order that sorts after every other event posted the same day.
_LAST_IN_DAY = date.max.toordinal() + 1


def _card_plant(merchant: Merchant, label: Label) -> Plant:
    brand = merchant.export.removeprefix("Refund ").split(" (")[0]
    if label == "subscription":
        return Plant(
            brand=brand, category="subscriptions", merchant_type="subscription", schedule="monthly"
        )
    if merchant == GROCER:
        return Plant(brand=brand, category="groceries", merchant_type="grocer")
    if merchant == ELECTRONICS:
        return Plant(brand=brand, category="shopping", merchant_type="electronics")
    types = {
        "habit: tea": "tea_and_boba",
        "habit: food delivery": "food_delivery",
        "habit: fast food": "fast_food",
        "decoy: holiday week": "restaurant",
    }
    return Plant(brand=brand, category="eating_out", merchant_type=types.get(label, "cafe"))


_SAVINGS = Plant(brand="Savings", category="savings", pair=("Savings", ""))
_PLANTS = {
    "income": Plant(brand="Example Works Pty Ltd", category="income", schedule="fortnightly"),
    "rent": Plant(
        brand="Example Realty",
        category="rent_or_mortgage",
        pair=("Example Realty", "rent"),
        schedule="fortnightly",
    ),
    "awkward: own account": _SAVINGS,
    "awkward: overdraw fee": Plant(brand="Overdrawn Fee", category="bank_fees_and_interest"),
    "awkward: comma": Plant(
        brand="Sam Example", category="eating_out", pair=("Sam Example", "dinner, drinks")
    ),
    "decoy: weekly charge": Plant(
        brand="Example Gym", category="fitness", merchant_type="gym", schedule="weekly"
    ),
    "subscription": Plant(
        brand="Example Streaming",
        category="subscriptions",
        merchant_type="subscription",
        schedule="monthly",
    ),
}


class _Planner:
    """Collects the persona's events, each in a fixed order within its posting day."""

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.planned: list[Planned] = []

    def card(self, purchased: date, merchant: Merchant, amount_cents: int, label: Label) -> date:
        """Plan a card purchase, and return the day it posts."""
        return self.cards_together([(purchased, merchant, amount_cents)], label)

    def cards_together(self, purchases: list[tuple[date, Merchant, int]], label: Label) -> date:
        """Card purchases that post on the same day, one straight after another."""
        posted = card_posting(self.rng, max(purchased for purchased, _, _ in purchases))
        first = (purchases[0][0].toordinal(), len(self.planned))
        for position, (purchased, merchant, amount_cents) in enumerate(purchases):
            event = TrueEvent(
                **_card_plant(merchant, label).model_dump(),
                purchase_date=purchased,
                posted_date=posted,
                kind="card",
                label=label,
                description=merchant.export,
                amount_cents=amount_cents,
            )
            self.planned.append(
                Planned(
                    event=event, statement_text=[merchant.statement, CARD], order=(*first, position)
                )
            )
        return posted

    def same_day(
        self,
        day: date,
        kind: Kind,
        description: str,
        statement_text: list[str],
        amount_cents: int,
        label: Label,
        *,
        last: bool = False,
    ) -> None:
        """Transfers, pay, direct debits and fees post the day they happen.

        `last` puts the event after everything else posted that day.
        """
        assert is_posting_day(day), "only card purchases happen on a Sunday or Monday"
        self._add(
            TrueEvent(
                **_PLANTS[label].model_dump(),
                purchase_date=day,
                posted_date=day,
                kind=kind,
                label=label,
                description=description,
                amount_cents=amount_cents,
            ),
            statement_text,
            last=last,
        )

    def _add(self, event: TrueEvent, statement_text: list[str], *, last: bool) -> None:
        start = _LAST_IN_DAY if last else event.purchase_date.toordinal()
        order = (start, len(self.planned))
        self.planned.append(Planned(event=event, statement_text=statement_text, order=order))


def plan(rng: random.Random) -> list[Planned]:
    """Every event from the first day to the last, posted by the last day."""
    planner = _Planner(rng)
    day = START
    while day <= END:
        _one_day(planner, day)
        day += timedelta(days=1)
    posted = [item for item in planner.planned if item.event.posted_date <= END]
    return posted + _sweeps_to_savings(posted)


def _sweeps_to_savings(planned: list[Planned]) -> list[Planned]:
    """A transfer to savings at the end of each Saturday after payday, of all but a buffer.

    The amount depends on the balance, so the rest of the history is planned first.
    """
    sweeps: list[Planned] = []
    balance = OPENING_CENTS
    by_day: dict[date, int] = {}
    for item in planned:
        by_day[item.event.posted_date] = (
            by_day.get(item.event.posted_date, 0) + item.event.amount_cents
        )
    for day in sorted(by_day):
        balance += by_day[day]
        amount = (balance - KEEP_CENTS) // 5000 * 5000
        if _fortnight_day(day) == _DAY_AFTER_PAYDAY and amount > 0:
            event = TrueEvent(
                **_SAVINGS.model_dump(),
                purchase_date=day,
                posted_date=day,
                kind="transfer",
                label="awkward: own account",
                description="Transfer To Savings NetBank",
                amount_cents=-amount,
            )
            order = (_LAST_IN_DAY,)
            sweeps.append(
                Planned(event=event, statement_text=["Transfer To Savings NetBank"], order=order)
            )
            balance -= amount
    return sweeps


def _one_day(planner: _Planner, day: date) -> None:
    rng = planner.rng
    weekday = day.weekday()
    if _fortnight_day(day) == _PAYDAY:
        planner.same_day(
            day,
            "pay",
            "Salary Example Works Pty Ltd",
            ["Direct Credit 401187 EXAMPLE WORKS PTY", "Salary"],
            PAY_CENTS,
            "income",
        )
    if _fortnight_day(day) == _DAY_AFTER_PAYDAY:
        planner.same_day(
            day,
            "transfer",
            "Transfer To Example Realty NetBank rent",
            ["Transfer To Example Realty NetBank", "rent"],
            -RENT_CENTS,
            "rent",
        )
    if day == FROM_SAVINGS_DAY:
        planner.same_day(
            day,
            "transfer",
            "Transfer From Savings NetBank",
            ["Transfer From Savings NetBank"],
            FROM_SAVINGS_CENTS,
            "awkward: own account",
        )
    if day == LARGE_ONE_OFF_DAY:
        posted = planner.card(day, ELECTRONICS, -LARGE_ONE_OFF_CENTS, "awkward: large one-off")
        planner.same_day(
            posted,
            "fee",
            "Overdrawn Fee",
            ["Overdrawn Fee"],
            -OVERDRAW_FEE_CENTS,
            "awkward: overdraw fee",
            last=True,
        )
        planner.same_day(
            next_posting_day(posted + timedelta(days=1)),
            "transfer",
            "Transfer From Savings NetBank",
            ["Transfer From Savings NetBank"],
            COVER_CENTS,
            "awkward: own account",
        )
    if weekday == SATURDAY and rng.random() < 0.15:
        planner.same_day(
            day,
            "transfer",
            "Transfer To Sam Example CommBank App dinner, drinks",
            ["Transfer To Sam Example CommBank App", "dinner, drinks"],
            -rng.randint(2500, 6000),
            "awkward: comma",
        )
    if weekday == WEDNESDAY:
        planner.same_day(
            day,
            "direct-debit",
            "Direct Debit 552019 Example Gym",
            ["Direct Debit 552019 EXAMPLE GYM", "MEMBERSHIP"],
            -GYM_CENTS,
            "decoy: weekly charge",
        )
    if day == _monthly(day, 3):
        planner.same_day(
            day,
            "direct-debit",
            "Direct Debit 300118 Example Streaming",
            ["Direct Debit 300118 EXAMPLE STREAMING", "EXS-4471"],
            -STREAMING_CENTS,
            "subscription",
        )
    if day.day == 14:
        price = MUSIC_RISEN_CENTS if day >= MUSIC_RISES else MUSIC_CENTS
        planner.card(day, MUSIC, -price, "subscription")
    if day.day == 22:
        planner.card(day, STORAGE, -STORAGE_CENTS, "subscription")
    if HOLIDAY_FIRST <= day <= HOLIDAY_LAST:
        restaurant = HOLIDAY_RESTAURANTS[day.toordinal() % len(HOLIDAY_RESTAURANTS)]
        planner.card(day, restaurant, -rng.randint(4500, 9500), "decoy: holiday week")
    if day == IDENTICAL_COFFEES:
        coffee = (day, CAFE, -520)
        planner.cards_together([coffee, coffee], "awkward: identical coffees")
    if day == TWIN_BOUGHT_AGAIN:
        twins = [
            (TWIN_BOUGHT, BAKERY, -TWIN_CENTS),
            (TWIN_BOUGHT_AGAIN, BAKERY_REFUND, TWIN_CENTS),
            (TWIN_BOUGHT_AGAIN, ESPRESSO, -TWIN_CENTS),
        ]
        planner.cards_together(twins, "awkward: twin rows")
    if TUESDAY <= weekday <= FRIDAY and rng.random() < 0.6:
        planner.card(day, CAFE, -rng.randint(450, 580), "everyday")
    if rng.random() < 0.4:
        planner.card(day, rng.choice(TEA_SHOPS), -rng.randint(580, 850), "habit: tea")
    if rng.random() < 0.25:
        planner.card(day, rng.choice(FAST_FOOD), -rng.randint(900, 1900), "habit: fast food")
    if weekday in (THURSDAY, SUNDAY) and rng.random() < 0.85:
        planner.card(day, DELIVERY, -rng.randint(2200, 4800), "habit: food delivery")
    if weekday == SATURDAY:
        planner.card(day, GROCER, -rng.randint(6000, 14000), "everyday")


def _fortnight_day(day: date) -> int:
    """How many days into its pay fortnight this day is: 0 on a payday."""
    return (day - FIRST_PAYDAY).days % 14


def _monthly(day: date, day_of_month: int) -> date:
    """This month's date for a monthly charge: its day, or the next day anything posts."""
    return next_posting_day(day.replace(day=day_of_month))
