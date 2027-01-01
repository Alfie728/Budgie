"""Scripted replies and setup choices for a fresh synthetic account (decision 120).

These are inputs to the application, independent of the generator's answer key.
"""

from datetime import date

from sqlalchemy.orm import Session

from budgie import categorise, config, ledger, llm, money, recurring
from budgie.cycles.calendar import Rhythm
from budgie.model import Model


class _Choices(Model):
    destination: str
    correction: tuple[str, str]
    confirm: tuple[str, ...]
    budget: money.Choices
    goal: money.Selection
    # Reserve lines whose suggested yearly bill setup accepts.
    yearly: tuple[str, ...] = ()


_WEEKLY = _Choices(
    destination="Week Pot",
    correction=("Sample Bean", "eating_out"),
    confirm=("Sample Press", "Jo Sample", "Mock Water"),
    budget=money.Choices(
        income=100000,
        annual={"utilities": 104000},
        amounts={"groceries": 14000, "eating_out": 9000},
    ),
    goal=money.Selection(target=35000, buffer=23000),
)


_MONTHLY = _Choices(
    destination="Month Pot",
    correction=("Sample Lift", "rideshare_and_taxi"),
    confirm=("Example Forge", "Mock Flats"),
    budget=money.Choices(
        income=320000,
        amounts={"rideshare_and_taxi": 18000, "shopping": 10000},
    ),
    goal=money.Selection(target=130000, buffer=10000),
    yearly=("car_insurance_and_registration",),
)


_FORTNIGHTLY = _Choices(
    destination="Savings",
    correction=("Example Grocer", "groceries"),
    confirm=("Example Works Pty Ltd", "Example Realty", "Example Gym"),
    budget=money.Choices(
        income=241560,
        amounts={"groceries": 25000, "eating_out": 30000, "subscriptions": 4000},
    ),
    goal=money.Selection(target=100000, buffer=29500),
)


def _tagger(persona: Rhythm) -> llm.Scripted:
    # Expected first appearances, in the order sent by the application.
    script: list[tuple[list[llm.Case], object]] = []
    cases: list[llm.Case] = []
    answers: list[llm.Answer] = []

    def flush() -> None:
        script.append((cases.copy(), llm.Batch(answers=answers.copy())))
        cases.clear()
        answers.clear()

    def tag(
        name: str,
        category: str,
        kind: str | None = None,
        location: str | None = None,
        *,
        memo: str | None = None,
        incoming: bool = False,
        confidence: float = 1.0,
    ) -> None:
        index = len(cases) + 1
        if memo is None:
            cases.append(llm.Case(id=index, merchant=name, location=location))
        else:
            cases.append(
                llm.Case(id=index, payee=name, direction="in" if incoming else "out", memo=memo)
            )
        merchant_type: str | llm.Proposal | None = kind
        if kind and kind not in ("tea_and_boba", "food_delivery", "fast_food"):
            merchant_type = llm.Proposal(name=kind, definition=f"A {kind} merchant")
        answers.append(
            llm.Answer(
                id=index, category=category, merchant_type=merchant_type, confidence=confidence
            )
        )
        if len(cases) == 25:
            flush()

    if persona == "weekly":
        tag("Jo Sample", "eating_out", memo="dinner")
        tag("Jo Sample", "rent_or_mortgage", memo="rent")
        tag("Mock Water", "utilities", "water")
        tag("Sample Basket", "groceries", "grocer")
        tag("Sample Bean", "groceries", "cafe", "Westport")
        tag("Sample Diner", "eating_out", "restaurant")
        tag("Week Pot", "own_account_transfer", memo="")
    elif persona == "monthly":
        tag("Mock Flats", "rent_or_mortgage", memo="rent")
        tag("Mock Roads", "car_insurance_and_registration", "registration")
        tag("Mock Shoes", "shopping", "clothing")
        tag("Month Pot", "own_account_transfer", memo="")
        tag("Sample Lift", "public_transport", "rideshare")
    else:
        tag("Brew Sample", "eating_out", "tea_and_boba", "Mockford")
        tag("Example Bakery", "eating_out", "cafe", "Sydney")
        tag("Example Burger", "eating_out", "fast_food", "Mockford")
        tag("Example Cafe", "eating_out", "cafe", "Sydney")
        tag("Example Cloud Storage", "subscriptions", "subscription")
        tag("Example Eats", "eating_out", "food_delivery", "Sydney")
        tag("Example Electronics", "shopping", "electronics", "Sydney")
        # Two unsure answers, so the review list has something in it.
        tag("Example Fish House", "eating_out", "restaurant", "Coastville", confidence=0.4)
        tag("Example Grill", "eating_out", "restaurant", "Coastville", confidence=0.3)
        tag("Example Grocer", "shopping", "grocer", "Sampleville")
        tag("Example Gym", "fitness", "gym")
        tag("Example Matcha", "eating_out", "tea_and_boba", "Sampleville")
        tag("Example Milk Tea", "eating_out", "tea_and_boba", "Sydney")
        tag("Example Oolong", "eating_out", "tea_and_boba", "Mockford")
        tag("Example Pearl Tea", "eating_out", "tea_and_boba", "Sydney")
        tag("Example Realty", "rent_or_mortgage", memo="rent")
        tag("Example Streaming", "subscriptions", "subscription")
        tag("Example Tea House", "eating_out", "tea_and_boba")
        tag("Leaf Example", "eating_out", "tea_and_boba", "Sampleville")
        tag("Sam Example", "eating_out", memo="dinner, drinks")
        tag("Sample Bistro", "eating_out", "restaurant", "Coastville")
        tag("Sample Boba", "eating_out", "tea_and_boba", "Sydney")
        tag("Sample Chai Bar", "eating_out", "tea_and_boba")
        tag("Sample Espresso Bar", "eating_out", "cafe", "Mockford")
        tag("Sample Fried Chicken", "eating_out", "fast_food", "Sydney")
        tag("Sample Music Co", "subscriptions", "subscription", "Sydney")
        tag("Sample Taro Tea", "eating_out", "tea_and_boba", "Sydney")
        tag("Sample Tea Garden", "eating_out", "tea_and_boba", "Sampleville")
        tag("Savings", "own_account_transfer", memo="", incoming=True)
        tag("Savings", "own_account_transfer", memo="")
        tag("Teacup Sample", "eating_out", "tea_and_boba", "Mockford")
    if cases:
        flush()
    return llm.Scripted(script)


def sort(
    session: Session, account_id: int, persona: Rhythm, settings: config.Settings | None = None
) -> None:
    """Tag a fresh export with the scripted answers, and confirm nothing."""
    settings = settings or config.load()
    if settings.profile != "synthetic":
        raise ValueError("Setup requires the synthetic profile")
    tagger = _tagger(persona)
    result = categorise.run(session, account_id, tagger, settings=settings)
    tagger.assert_done()
    if result.failed_batches:
        raise ValueError("Synthetic tagging failed")


def setup(
    session: Session,
    account_id: int,
    persona: Rhythm,
    as_of: date,
    settings: config.Settings | None = None,
) -> None:
    """Tag a fresh export, then leave the confirmations in the caller's transaction."""
    sort(session, account_id, persona, settings)
    choices = {"weekly": _WEEKLY, "monthly": _MONTHLY, "fortnightly": _FORTNIGHTLY}[persona]
    rows = ledger.movements(session, account_id, through=as_of)
    # Each script includes one wrong tag to correct before the next export.
    merchant, category = choices.correction
    purchase = next(r for r in rows if r.merchant == merchant)
    categorise.correct(session, account_id, purchase.id, category)
    destination = next(r for r in rows if r.merchant == choices.destination)
    categorise.correct(session, account_id, destination.id, "savings", scope="destination")
    report = recurring.detect(session, account_id, as_of)
    for name in choices.confirm:
        (item,) = (i for i in report.items if i.name == name and i.memo in (None, "rent"))
        recurring.confirm(session, account_id, item)
    draft = money.propose(session, account_id, as_of, choices.budget)
    if choices.yearly:
        for line in draft.lines:
            if line.slug in choices.yearly:
                assert line.suggested, "No yearly bill to suggest"
                recurring.confirm(session, account_id, line.suggested)
        draft = money.propose(session, account_id, as_of, choices.budget)
    money.confirm(session, account_id, money.review(draft, choices.goal))
