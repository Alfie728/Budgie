"""The figures the lookups give Claude, against the pages' own figures and sums done by hand."""

import re
from datetime import date, timedelta
from typing import Any

import pytest
from langsmith import Client
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import accounts, categorise, config, cycles, ledger, money, recurring
from budgie.agents import Chat, Tracing, Turn
from budgie.agents.results import dollars
from budgie.cycles.calendar import Rhythm
from budgie.synth import demo
from budgie.testing import Reply, ScriptedChat

from .conftest import CURRENT, FINISHED, TODAY, Ask


def answer(chat: Chat, account: int, thread: date | None, text: str) -> Turn:
    *_, turn = chat.ask(account, thread, text, TODAY)
    assert isinstance(turn, Turn)
    return turn


@pytest.fixture
def look(ask: Ask) -> Any:
    """Run one lookup the way Claude does, and give back its step."""

    def one(tool: str, *, today: date = TODAY, thread: date = CURRENT, **inputs: Any) -> Any:
        replies = Reply(calls=((tool, inputs),)), Reply(text="Done.")
        return ask("?", *replies, today=today, thread=thread).turn.steps[0]

    return one


def test_amounts_are_written_in_full() -> None:
    assert [dollars(c) for c in (0, 5, 123450, -1200, 100000000)] == [
        "$0.00",
        "$0.05",
        "$1,234.50",
        "-$12.00",
        "$1,000,000.00",
    ]


def test_safe_to_spend_shows_its_working(look: Any) -> None:
    result = look("get_safe_to_spend").result
    # 2415.60 - 1000.00 - 809.90 - 179.37 = 426.33
    assert result["safe_to_spend"] == "$426.33"
    assert result["until_payday"] == "2026-12-04" and result["as_of"] == "2026-11-25"
    assert result["how_worked_out"] == {
        "income": "$2,415.60",
        "savings_target": "$1,000.00",
        "fixed_bills": "$809.90",
        "already_spent": "$179.37",
    }
    assert result["cash_check"] == {"balance_before_payday": "$347.06", "buffer": "$295.00"}


def test_the_overview_matches_the_budget_table(look: Any) -> None:
    result = look("get_cycle_overview").result
    lines = {line["name"]: line for line in result["lines"]}
    assert lines["Eating out"] == {
        "name": "Eating out",
        "kind": "flexible",
        "budget": "$300.00",
        "spent": "$84.73",
        "left": "$215.27",
    }
    assert (result["first_day"], result["last_day"]) == ("2026-11-20", "2026-12-03")
    assert result["figures_through"] == "2026-11-25" and result["status"] == "current"
    assert result["saved"] == "$1,200.00" and "still_to_save" not in result


def test_periods_are_counted_from_today_in_any_thread(look: Any) -> None:
    def dates(**inputs: Any) -> tuple[str, str]:
        result = look("get_spending", thread=FINISHED, **inputs).result
        return result["first_day"], result["last_day"]

    assert dates(period="current") == ("2026-11-20", "2026-11-25")
    assert dates(period="previous") == ("2026-11-06", "2026-11-19")
    assert dates(period="2026-11-10") == ("2026-11-06", "2026-11-19")
    assert dates(date_from="2026-11-01", date_to="2026-11-03") == ("2026-11-01", "2026-11-03")
    assert dates(date_from="2026-11-24") == ("2026-11-24", "2026-11-25")
    safe = look("get_safe_to_spend", thread=FINISHED)
    assert safe.result["today"] == "2026-11-25" and safe.result["safe_to_spend"] == "$426.33"


@pytest.mark.parametrize("group_by", ["category", "merchant", "budget_line", "week"])
def test_every_grouping_adds_up_to_the_same_total(
    look: Any, session: Session, person: int, group_by: str
) -> None:
    start, end = date(2026, 11, 6), date(2026, 11, 19)
    whole = sum(money.spending(session, person, start, end).values())
    result = look("get_spending", period="previous", group_by=group_by, limit=20).result
    assert result["total"] == dollars(whole)
    assert result["groups_found"] == len(result["groups"])
    cents = [int(re.sub(r"\D", "", group["spent"])) for group in result["groups"]]
    assert sum(cents) == whole


def test_a_merchant_type_is_found_in_the_persons_own_words(look: Any) -> None:
    step = look("get_spending", merchant_type="bubble tea", period="all")
    assert step.result["counting"] == ["Tea and boba"]
    assert step.words.startswith(
        "Your spending for bubble tea, 3 December 2024 to 25 November 2026"
    )
    unknown = look("get_spending", merchant_type="skydiving").result
    assert "total" not in unknown
    assert any(kind.startswith("Food delivery") for kind in unknown["merchant_types"])


def test_a_comparison_is_like_for_like_and_already_worked_out(look: Any) -> None:
    result = look("get_spending", category="Eating out", compare=True).result
    assert result["total"] == "$84.73"
    # Six days in, so against the first six days of the cycle before.
    assert result["compared_with"] == {
        "first_day": "2026-11-06",
        "last_day": "2026-11-11",
        "total": "$44.96",
    }
    assert result["more_than_before"] == "$39.77" and "less_than_before" not in result
    finished = look("get_spending", period="previous", compare=True).result["compared_with"]
    assert (finished["first_day"], finished["last_day"]) == ("2026-10-23", "2026-11-05")
    days = look("get_spending", date_from="2026-11-10", date_to="2026-11-12", compare=True).result
    assert days["compared_with"]["first_day"] == "2026-11-07"


def test_a_part_of_a_cycle_is_not_compared_as_if_it_were_whole(look: Any) -> None:
    """The history starts on 3 December 2024, inside the cycle before this one."""
    result = look("get_spending", period="2024-12-10", compare=True).result
    assert "compared_with" not in result and "more_than_before" not in result
    assert any("does not have all of the dates before" in note for note in result["missing"])


def test_transactions_are_searched_filtered_and_capped(look: Any) -> None:
    gym = look("find_transactions", text="example gym")
    assert gym.result["found"] == 104 and len(gym.result["rows"]) == 10
    assert gym.result["rows"][0] == {
        "date": "2026-11-25",
        "name": "Example Gym",
        "amount": "$14.95",
        "direction": "out",
        "category": "Fitness",
        "bank_text": "Direct Debit [number hidden] Example Gym",
    }
    assert gym.words.endswith("104 found, 10 looked at.")
    exact = look("find_transactions", amount=14.95, period="current").result
    assert [row["amount"] for row in exact["rows"]] == ["$14.95"]
    pay = look("find_transactions", direction="in", at_least=1000, sort="largest", limit=1).result
    assert pay["rows"][0]["direction"] == "in"
    assert look("find_transactions", text="no such shop").result["found"] == 0
    assert look("find_transactions", limit=21).ended == "failed"


def test_a_cycle_newer_than_the_data_says_so_and_never_shows_nothing_spent(look: Any) -> None:
    later = date(2026, 12, 8)
    for tool in ("get_safe_to_spend", "get_cycle_overview"):
        result = look(tool, today=later, thread=date(2026, 12, 4)).result
        assert result["missing"] == ["Budgie has no data for this cycle yet."]
        assert "$" not in str(result)
    spent = look("get_spending", today=later, thread=date(2026, 12, 4)).result
    assert "total" not in spent and "last updated 25 November 2026" in spent["missing"][0]


# Purchases, savings, the balance and bills


def test_a_purchase_is_checked_against_what_is_safe_to_spend(look: Any) -> None:
    step = look("check_affordability", amount=180)
    # 426.33 - 180.00 = 246.33
    assert step.result["affordable"] == "yes" and step.result["amount"] == "$180.00"
    assert step.result["left_after"] == "$246.33" and "warning" not in step.result
    assert step.words.endswith("$180.00 fits, with $246.33 left.")
    exact = look("check_affordability", amount=426.33).result
    assert (exact["affordable"], exact["left_after"]) == ("yes", "$0.00")
    over = look("check_affordability", amount=500)
    assert over.result["affordable"] == "no" and over.result["short_by"] == "$73.67"
    assert "left_after" not in over.result
    assert over.words.endswith("$500.00 is $73.67 too much.")


def test_a_purchase_when_already_overspent(look: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    overview = money.overview

    def overspent(session: Session, account: int, as_of: date) -> money.Overview:
        figures = overview(session, account, as_of)
        assert figures.safe_to_spend
        safe = figures.safe_to_spend.model_copy(update={"remaining": -7367})
        return figures.model_copy(update={"safe_to_spend": safe})

    monkeypatch.setattr(money, "overview", overspent)
    step = look("check_affordability", amount=20)
    assert step.result["affordable"] == "no" and "short_by" not in step.result
    assert step.result["already_overspent_by"] == "$73.67"
    assert step.words.endswith("$20.00 does not fit, already overspent by $73.67.")


def test_the_jacket_leaves_what_the_design_says(engine: Engine, person: int) -> None:
    with Session(engine) as session:
        figures = money.overview(session, person, TODAY)
    safe = figures.safe_to_spend
    assert safe and figures.projection
    figures = figures.model_copy(
        update={"safe_to_spend": safe.model_copy(update={"remaining": 21240})}
    )
    verdict = money.afford(figures, 18000)
    assert verdict and (verdict.fits, verdict.left, verdict.gap) == (True, 3240, 0)
    # Without a projection the budget still answers, and the cash is left unchecked.
    unchecked = money.afford(figures.model_copy(update={"projection": None}), 18000)
    assert unchecked and (unchecked.fits, unchecked.gap) == (True, None)


def test_a_purchase_in_budget_can_still_leave_too_little_cash(engine: Engine, person: int) -> None:
    with Session(engine) as session:
        figures = money.overview(session, person, TODAY)
    cash = figures.projection
    assert cash
    # 347.06 expected, 295.00 to keep, so spending 52.06 past the day-to-day 410.63 is the edge.
    for cents, gap in ((41063 + 5206, 0), (41063 + 5207, 1)):
        verdict = money.afford(figures, cents)
        assert verdict and verdict.gap == gap


def test_a_date_after_payday_is_not_guessed_at(look: Any) -> None:
    afford = look("check_affordability", amount=50, by="2027-01-15").result
    assert "affordable" not in afford and "4 December 2026" in afford["missing"][0]
    later = look("project_balance", until="2027-01-15").result
    assert "4 December 2026" in later["missing"][0] and later["expected_balance"] == "$347.06"
    sooner = look("project_balance", until="2026-11-27").result
    assert "just before the next payday, 4 December 2026" in sooner["missing"][0]
    assert "missing" not in look("project_balance", until="2026-12-04").result
    assert look("check_affordability", amount=50, by="2026-11-20").ended == "failed"


def test_saving_is_measured_over_this_cycle_and_recent_ones(look: Any) -> None:
    step = look("get_goal_status")
    result = step.result
    assert (result["saved"], result["savings_target"]) == ("$1,200.00", "$1,000.00")
    assert "still_to_save" not in result and "how_long" not in result
    past = [(c["last_day"], c["saved"], c["target_met"]) for c in result["recent_finished_cycles"]]
    assert past == [
        ("2026-10-22", "$1,150.00", True),
        ("2026-11-05", "$1,150.00", True),
        ("2026-11-19", "$1,250.00", True),
    ]
    assert step.words.endswith("$1,200.00 saved of a $1,000.00 target.")


def test_an_amount_to_save_for_is_timed_at_both_rates(look: Any) -> None:
    result = look("get_goal_status", amount=30000).result
    target, average = result["how_long"]
    # 30 fortnights from 4 December 2026. 30,000 / 1,183.33 is 25.4, so 26.
    assert target == {
        "rate": "savings target",
        "saved_each_cycle": "$1,000.00",
        "takes": "30 fortnights, about 1 year and 2 months",
        "done_by": "2028-01-27",
    }
    assert average["saved_each_cycle"] == "$1,183.33"
    assert (average["takes"], average["done_by"]) == ("26 fortnights, about 1 year", "2027-12-02")
    assert "starting from nothing" in result["assumes"]

    begun = look("get_goal_status", amount=30000, already_saved=29500).result
    assert begun["amount_to_save"] == "$500.00"
    assert [p["takes"] for p in begun["how_long"]] == ["1 fortnight", "1 fortnight"]
    assert begun["how_long"][0]["done_by"] == "2026-12-17"
    there = look("get_goal_status", amount=100, already_saved=100).result
    assert there["amount_to_save"] == "$0.00" and "how_long" not in there
    never = look("get_goal_status", amount=1e9).result["how_long"][0]
    assert never["takes"] == "over 100 years" and "done_by" not in never
    # 3 x 1,183.33 1/3 is exactly 3,550.
    exact = look("get_goal_status", amount=3550).result["how_long"][1]
    assert exact["takes"].startswith("3 fortnights")


def test_a_cycle_counts_as_finished_only_once_it_is_over_and_complete(look: Any) -> None:
    # The last day of 6 to 19 November.
    last = look("get_goal_status", today=date(2026, 11, 19), thread=FINISHED).result
    assert [c["last_day"] for c in last["recent_finished_cycles"]] == ["2026-10-22", "2026-11-05"]

    # The next cycle has begun, and the data stops on 25 November.
    later = look(
        "get_goal_status", today=date(2026, 12, 5), thread=date(2026, 12, 4), amount=30000
    ).result
    assert "saved" not in later and later["missing"] == [
        "Budgie has no data for this cycle yet.",
        "Not every transaction is in for 20 November to 3 December 2026, so that cycle is "
        "left out.",
    ]
    # (1,150 + 1,250) / 2 = 1,200, and 30,000 / 1,200 = 25.
    target, average = later["how_long"]
    assert target["takes"].startswith("30 fortnights") and target["done_by"] == "2028-02-10"
    assert average["saved_each_cycle"] == "$1,200.00"
    assert average["takes"].startswith("25 fortnights")


def test_the_balance_before_payday_shows_its_parts(look: Any) -> None:
    step = look("project_balance")
    result = step.result
    # 772.64 - 14.95 - 0.00 - 410.63 = 347.06
    assert result["last_known_balance"] == "$772.64" and result["bills_still_to_come"] == "$14.95"
    assert result["day_to_day_spending_expected"] == "$410.63"
    assert (result["still_to_save"], result["expected_balance"]) == ("$0.00", "$347.06")
    assert "falls_short_by" not in result and "could_hold_back" not in result
    assert step.words == "Your balance before payday, 4 December 2026: $347.06 expected."


def test_regular_payments_are_listed_and_totalled(look: Any) -> None:
    step = look("list_recurring")
    result = step.result
    items = {item["name"]: item for item in result["regular"]["items"]}
    assert items["Example Gym"] == {
        "name": "Example Gym",
        "kind": "bill",
        "how_often": "weekly",
        "usual_amount": "$14.95",
        "last_paid": "2026-11-25",
        "next_due": "2026-12-02",
        "confirmed": True,
    }
    assert items["Example Cloud Storage"]["due_but_not_seen_yet"] == "2026-11-24"
    # 26 x 780.00 + 52 x 14.95 + 12 x (4.49 + 16.99 + 13.99). Pay is not in it.
    assert result["total_a_year"] == "$21,483.04" and result["total_a_month"] == "$1,790.25"
    # A weekly coffee looks regular, but nobody said it is a bill.
    assert "Example Cafe" not in items
    assert "Example Cafe" in str(result["looks_regular_but_not_confirmed"])
    assert step.words == "Your regular payments, today: 6 found, about $1,790.25 a month."

    subscriptions = look("list_recurring", kind="subscription").result
    assert {i["kind"] for i in subscriptions["regular"]["items"]} == {"subscription"}
    # 12 x 35.47
    assert subscriptions["total_a_year"] == "$425.64"
    assert "total_a_year" not in look("list_recurring", kind="income").result
    # A short list still says how many there are, and what they all come to.
    short = look("list_recurring", limit=2).result
    assert (len(short["regular"]["items"]), short["regular"]["count"]) == (2, 6)
    assert short["total_a_year"] == "$21,483.04"


def test_a_new_price_counts_in_the_totals(look: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    detect = recurring.detect

    def dearer(session: Session, account: int, as_of: date) -> recurring.Detection:
        report = detect(session, account, as_of)
        items = tuple(
            i.model_copy(update={"new_price": 2299}) if i.name == "Example Streaming" else i
            for i in report.items
        )
        return report.model_copy(update={"items": items})

    monkeypatch.setattr(recurring, "detect", dearer)
    result = look("list_recurring", kind="subscription").result
    # 12 x (4.49 + 22.99 + 13.99)
    assert result["total_a_year"] == "$497.64"


def test_a_bill_that_stopped_is_told_from_one_that_moved_day(engine: Engine, memory: Any) -> None:
    weeks = [date(2026, 9, 2) + timedelta(weeks=n) for n in range(13)]
    paid = [(day, "Club", 10) for day in weeks if day <= date(2026, 10, 14)]
    paid += [(day, "Dance", 20) for day in weeks if day <= date(2026, 11, 11)]
    # From Wednesdays to Sundays.
    paid += [
        (day if day <= date(2026, 10, 14) else day - timedelta(days=3), "Pool", 40) for day in weeks
    ]
    # Something every day, so that a missing payment is known to be missing.
    paid += [(date(2026, 9, 1) + timedelta(days=n), "Shop", 1 + n % 7) for n in range(86)]
    left, rows = 10000, ['"Transaction Date","Description","Amount","Balance"']
    for day, name, cost in sorted(paid):
        left -= cost
        rows.insert(
            1,
            f'"{day:%d/%m/%Y}","Direct Debit 000001 Sample {name}","-{cost}.00","{left}.00"',
        )
    with Session(engine) as session, session.begin():
        account = accounts.create(session)
        ledger.import_file(session, account, "\n".join(rows).encode(), received_on=TODAY)
        categorise.run(session, account)
        for item in recurring.detect(session, account, date(2026, 10, 1)).items:
            if item.name != "Sample Shop":
                recurring.confirm(session, account, item)
    model = ScriptedChat(script=[Reply(calls=(("list_recurring", {}),)), Reply(text="Done.")])
    (step,) = answer(Chat(engine, memory, model), account, None, "Bills?").steps
    result: Any = step.result
    (club,) = result["may_have_stopped"]["items"]
    assert (club["name"], club["last_paid"]) == ("Sample Club", "2026-10-14")
    # 21 and 28 October, 4, 11 and 18 November. 25 November could still be on its way.
    assert club["missed_in_a_row"] == 5 and "next_due" not in club
    items = {item["name"]: item for item in result["regular"]["items"]}
    assert set(items) == {"Sample Dance", "Sample Pool"}
    # Missed once could be a late payment.
    assert items["Sample Dance"]["missed_in_a_row"] == 1
    # The day it moved to is not known to the schedule, so no due date is given.
    pool = items["Sample Pool"]
    assert pool["last_paid"] == "2026-11-22" and "missed_in_a_row" not in pool
    assert "next_due" not in pool and "due_but_not_seen_yet" not in pool
    # 52 x (20.00 + 40.00)
    assert result["total_a_year"] == "$3,120.00"


def another(engine: Engine, rhythm: Rhythm, today: date = TODAY) -> int:
    """A second demo person, paid at another rhythm."""
    with Session(engine) as session:
        with session.begin():
            account = accounts.create(session)
        demo.load(session, account, rhythm, today, config.load({}))
        session.commit()
    return account


def test_a_shortfall_is_said_with_what_could_wait(engine: Engine, memory: Any) -> None:
    # $337.10 is safe to spend, with $200.00 too little in the bank.
    calls: tuple[tuple[str, dict[str, Any]], ...] = (
        ("project_balance", {}),
        ("check_affordability", {"amount": 180}),
        ("get_goal_status", {"amount": 5000}),
    )
    said = "It would leave you $200.00 below your buffer."
    model = ScriptedChat(script=[Reply(calls=calls[1:2]), Reply(text=said)])
    person = another(engine, "monthly")
    assert answer(Chat(engine, memory, model), person, None, "$180?").outcome == "answered"
    model = ScriptedChat(script=[Reply(calls=calls), Reply(text="Done.")])
    turn = answer(Chat(engine, memory, model), person, None, "Will I run short?")
    results: list[Any] = [step.result for step in turn.steps]
    balance, afford, goal = results
    # 162.10 - 262.10 = -100.00, and 100.00 to keep.
    assert (balance["expected_balance"], balance["falls_short_by"]) == ("-$100.00", "$200.00")
    assert balance["could_hold_back"] == [
        {"line": "Rideshare and taxi", "amount": "$72.10"},
        {"line": "Shopping", "amount": "$127.90"},
    ]
    assert afford["affordable"] == "in_budget_but_cash_is_short"
    assert afford["left_after"] == "$157.10" and afford["cash_short_by"] == "$200.00"
    assert [p["takes"] for p in goal["how_long"]] == ["4 months"]
    assert "only the target" in goal["missing"][0]


def test_a_payday_since_the_last_data_is_not_guessed_past(engine: Engine, memory: Any) -> None:
    person = another(engine, "weekly", date(2026, 11, 30))
    calls: tuple[tuple[str, dict[str, Any]], ...] = (
        ("check_affordability", {"amount": 50}),
        ("project_balance", {}),
        ("get_safe_to_spend", {}),
    )
    model = ScriptedChat(script=[Reply(calls=calls), Reply(text="I can't tell.")])
    *_, turn = Chat(engine, memory, model).ask(person, None, "$50?", date(2026, 12, 4))
    assert isinstance(turn, Turn)
    results: list[Any] = [step.result for step in turn.steps]
    for result in results:
        assert result["missing"] == [
            "Budgie's data stops on 30 November 2026, before the payday on 1 December 2026, so "
            "what is left since then is not known."
        ]
    # Not one figure, because each would be from before the payday.
    assert "affordable" not in results[0] and "$" not in str(results[1:])


def test_a_change_of_pay_rhythm_counts_in_the_new_cycles(engine: Engine, memory: Any) -> None:
    person = another(engine, "fortnightly")
    with Session(engine) as session, session.begin():
        now = cycles.at(session, person, TODAY).settings
        weekly = now.model_copy(update={"rhythm": "weekly", "payday": date(2026, 12, 4)})
        cycles.configure(session, person, TODAY, weekly)
    model = ScriptedChat(
        script=[Reply(calls=(("get_goal_status", {"amount": 30000}),)), Reply(text="Done.")]
    )
    (step,) = answer(Chat(engine, memory, model), person, None, "A car?").steps
    result: Any = step.result
    # 4 to 6 December is 3 days of a week, so it saves 3/7. Full weeks start on 7 December.
    # (30,000 - 428.57) / 1,000 is 29.6, so 30 more.
    target, average = result["how_long"]
    assert (target["saved_each_cycle"], target["done_by"]) == ("$1,000.00", "2027-07-04")
    assert target["takes"] == "31 weeks, about 7 months"
    # 1,183.33 a fortnight is 591.67 a week: (30,000 - 253.57) / 591.67 is 50.3, so 51 more.
    assert (average["saved_each_cycle"], average["done_by"]) == ("$591.67", "2027-11-28")
    assert average["takes"] == "52 weeks, about 1 year"


# With no budget


@pytest.fixture
def newcomer(engine: Engine) -> int:
    """Someone with an imported history and nothing confirmed."""
    with Session(engine) as session, session.begin():
        account = accounts.create(session)
        rows = [
            '"Transaction Date","Description","Amount","Balance"',
            '"24/11/2026","Sample Cafe","-12.50","87.50"',
            '"20/11/2026","Sample Grocer","-30.00","100.00"',
        ]
        ledger.import_file(session, account, "\n".join(rows).encode(), received_on=TODAY)
    return account


def test_without_a_budget_spending_is_answered_and_budgets_point_to_setup(
    engine: Engine, memory: Any, newcomer: int
) -> None:
    calls: tuple[tuple[str, dict[str, Any]], ...] = (
        ("get_spending", {}),
        ("get_spending", {"group_by": "budget_line"}),
        ("get_cycle_overview", {}),
        ("get_safe_to_spend", {}),
        ("check_affordability", {"amount": 180}),
        ("get_goal_status", {"amount": 30000}),
        ("project_balance", {}),
        ("list_recurring", {}),
    )
    model = ScriptedChat(script=[Reply(calls=calls), Reply(text="You spent $42.50.")])
    turn = answer(Chat(engine, memory, model), newcomer, None, "What did I spend?")
    assert turn.outcome == "answered"
    results: list[Any] = [step.result for step in turn.steps]
    spending, lines, overview, safe, afford, goal, balance, recurring = results
    assert spending["total"] == "$42.50" and "/t/setup" not in str(spending)
    for result in (lines, overview, safe, afford, goal, balance):
        assert "/t/setup" in str(result)
    assert "safe_to_spend" not in safe
    assert "affordable" not in afford and "how_long" not in goal
    # Bills are found in the history, so they need no budget.
    assert recurring["regular"]["count"] == 0 and "missing" not in recurring
    assert "No budget is confirmed yet." in model.requests[0][-1].text


def test_a_shop_in_another_account_is_never_found(
    engine: Engine, memory: Any, newcomer: int, person: int
) -> None:
    call = ("find_transactions", {"text": "Example Gym"})
    model = ScriptedChat(script=[Reply(calls=(call,)), Reply(text="None.")])
    turn = answer(Chat(engine, memory, model), newcomer, None, "Gym?")
    result: Any = turn.steps[0].result
    assert result["found"] == 0


# Traces


class Sent(Client):
    """LangSmith's client, keeping what it would send."""

    def __init__(self) -> None:
        super().__init__(api_url="http://127.0.0.1:9", api_key="invented", auto_batch_tracing=False)
        self.kept: list[dict[str, Any]] = []

    def create_run(self, *args: Any, **run: Any) -> None:
        self.kept.append(run)

    def update_run(self, *args: Any, **run: Any) -> None:
        self.kept.append(run)


@pytest.fixture
def forced_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """An environment that asks LangChain to trace everything, with nowhere to send it."""
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:9")
    monkeypatch.setenv("LANGSMITH_API_KEY", "invented")


def test_a_trace_holds_the_whole_turn_with_its_numbers_hidden(
    engine: Engine, memory: Any, person: int
) -> None:
    call = ("find_transactions", {"text": "Example Gym", "limit": 1})
    model = ScriptedChat(script=[Reply(calls=(call,)), Reply(text="It was $14.95.")])
    sent = Sent()
    chat = Chat(engine, memory, model, Tracing(client=sent, project="budgie-synthetic"))
    turn = answer(chat, person, CURRENT, "BSB 123-456: what is the gym?")
    projects = {run["session_name"] for run in sent.kept if "session_name" in run}
    assert projects == {"budgie-synthetic"}
    assert turn.trace in {str(run.get("id")) for run in sent.kept}
    everything = str(sent.kept)
    assert "Example Gym" in everything and "It was $14.95." in everything
    assert "123-456" not in everything and "552019" not in everything


def test_nothing_is_traced_unless_budgie_was_told_to(
    engine: Engine, memory: Any, person: int, forced_on: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def traced(*args: Any, **kwargs: Any) -> None:
        pytest.fail("A trace was sent")

    monkeypatch.setattr("langsmith.Client.create_run", traced)
    model = ScriptedChat(script=[Reply(calls=(("get_safe_to_spend", {}),)), Reply(text="$426.33")])
    turn = answer(Chat(engine, memory, model), person, CURRENT, "Left?")
    assert turn.outcome == "answered" and turn.trace is None
