"""The figures the lookups give Claude, against the pages' own figures and sums done by hand."""

import re
from datetime import date
from typing import Any

import pytest
from langsmith import Client
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import accounts, ledger, money
from budgie.agents import Chat, Tracing, Turn
from budgie.agents.results import dollars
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
    )
    model = ScriptedChat(script=[Reply(calls=calls), Reply(text="You spent $42.50.")])
    turn = answer(Chat(engine, memory, model), newcomer, None, "What did I spend?")
    assert turn.outcome == "answered"
    results: list[Any] = [step.result for step in turn.steps]
    spending, lines, overview, safe = results
    assert spending["total"] == "$42.50" and "/t/setup" not in str(spending)
    for result in (lines, overview, safe):
        assert "/t/setup" in str(result)
    assert "safe_to_spend" not in safe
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
