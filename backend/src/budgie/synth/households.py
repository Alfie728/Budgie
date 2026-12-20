"""Independent weekly and month-end histories, in invented cents (decision 120)."""

import random
from datetime import date, timedelta

from budgie.cycles.calendar import DAY, month

from .history import Kind, Label, Planned, Plant, TrueEvent
from .persona import CARD, OPENING_CENTS, START


class _History:
    def __init__(self) -> None:
        self.rows: list[Planned] = []

    def add(
        self,
        day: date,
        cents: int,
        plant: Plant,
        kind: Kind,
        label: Label = "everyday",
        *,
        location: str | None = None,
    ) -> None:
        name = plant.brand
        purchased = day
        if kind == "pay":
            description = f"Salary {name}"
            text = [description]
        elif plant.pair:
            description = f"Transfer To {name} NetBank"
            memo = plant.pair[1]
            text = [description]
            if memo:
                text.append(memo)
                description += f" {memo}"
        elif kind == "direct-debit":
            description = f"Direct Debit 000123 {name}"
            text = [description]
        else:
            purchased -= timedelta(days=2)
            if cents > 0:
                name = f"Refund {name}"
            description = name + (f" ({location})" if location else "")
            text = [f"{name.upper()} {(location or 'Mockford').upper()} NS AUS", CARD]
        event = TrueEvent(
            **plant.model_dump(),
            purchase_date=purchased,
            posted_date=day,
            description=description,
            kind=kind,
            amount_cents=cents,
            label=label,
        )
        self.rows.append(Planned(event=event, statement_text=text, order=(len(self.rows),)))


def weekly(rng: random.Random) -> list[Planned]:
    history = _History()
    pay = Plant(brand="Sample Press", category="income", schedule="weekly")
    rent = Plant(
        brand="Jo Sample",
        category="rent_or_mortgage",
        pair=("Jo Sample", "rent"),
        schedule="weekly",
    )
    dinner = Plant(brand="Jo Sample", category="eating_out", pair=("Jo Sample", "dinner"))
    cafe = Plant(brand="Sample Bean", category="eating_out", merchant_type="cafe")
    shop = Plant(brand="Sample Basket", category="groceries", merchant_type="grocer")
    meal = Plant(brand="Sample Diner", category="eating_out", merchant_type="restaurant")
    bill = Plant(
        brand="Mock Water", category="utilities", merchant_type="water", schedule="quarterly"
    )
    savings = Plant(brand="Week Pot", category="savings", pair=("Week Pot", ""))
    for week in range(104):
        day = START + timedelta(weeks=week, days=2)
        history.add(day, 100000, pay, "pay", "income")
        if week == 50:
            history.add(day, 30000, pay.model_copy(update={"schedule": None}), "pay", "bonus")
        history.add(day, -40000, rent, "transfer", "rent")
        history.add(day, -35000, savings, "transfer")
        history.add(
            day + timedelta(days=1),
            -rng.randint(450, 600),
            cafe,
            "card",
            location="Eastport" if week % 2 else "Westport",
        )
        if week % 2:
            history.add(day + timedelta(days=2), -8000, meal, "card", "meal")
        else:
            history.add(day + timedelta(days=2), -14000, shop, "card")
        if week % 5 == 0:
            history.add(day + timedelta(days=3), -2200, dinner, "transfer")
        if week % 13 == 12:
            history.add(day + timedelta(days=4), -26000, bill, "direct-debit", "quarterly bill")
    return history.rows


def monthly(rng: random.Random) -> list[Planned]:
    history = _History()
    pay = Plant(brand="Example Forge", category="income", schedule="monthly")
    rent = Plant(
        brand="Mock Flats",
        category="rent_or_mortgage",
        pair=("Mock Flats", "rent"),
        schedule="monthly",
    )
    savings = Plant(brand="Month Pot", category="savings", pair=("Month Pot", ""))
    ride = Plant(brand="Sample Lift", category="rideshare_and_taxi", merchant_type="rideshare")
    cover = Plant(
        brand="Mock Roads",
        category="car_insurance_and_registration",
        merchant_type="registration",
        schedule="yearly",
    )
    shop = Plant(brand="Mock Shoes", category="shopping", merchant_type="clothing")
    balance = OPENING_CENTS
    for i in range(24):
        first = month(START, i)
        if i:
            history.add(first + DAY, -150000, rent, "transfer", "rent")
            # Move everything except $720 to savings after rent. The annual
            # registration bill leaves very little for the last week of November.
            history.add(first + DAY * 4, -(balance - 150000 - 72000), savings, "transfer")
            balance = 72000
        for offset in (6, 11, 17, 23):
            fare = rng.randint(2000, 3000)
            history.add(first + DAY * offset, -fare, ride, "card")
            balance -= fare
        if first.month == 11:
            history.add(first + DAY * 21, -54000, cover, "direct-debit", "registration")
            balance -= 54000
        if i == 22:
            history.add(first + DAY * 28, -9000, shop, "card")
            balance -= 9000
        if i == 23:
            history.add(first + DAY * 5, 9000, shop, "card", "refund")
            balance += 9000
        wage = 300000 if i < 17 else 320000
        history.add(month(first, 1) - DAY, wage, pay, "pay", "income")
        balance += wage
    return history.rows
