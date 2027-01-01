"""How a question is answered: the stops, the figure check, the memory and the outcomes."""

import logging
from typing import Any

import pytest
from langchain_core.exceptions import ModelRateLimitError, ModelRefusalError, ModelTimeoutError
from langchain_core.messages import AIMessage, BaseMessage, ToolMessage
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from budgie.agents import Chat, lookups
from budgie.testing import Reply, ScriptedChat

from .conftest import CURRENT, FINISHED, TODAY, Ask

SAFE: tuple[str, dict[str, Any]] = ("get_safe_to_spend", {})
SAFE_ANSWER = "You have $426.33 safe to spend until 4 December."


def spending(category: str = "Eating out", **more: object) -> tuple[str, dict[str, Any]]:
    return ("get_spending", {"category": category, **more})


def on(day: int) -> tuple[str, dict[str, Any]]:
    """A different lookup for each day."""
    return ("find_transactions", {"date_from": f"2026-10-{day:02}", "date_to": f"2026-10-{day:02}"})


def said(messages: list[BaseMessage]) -> list[tuple[str, str]]:
    return [(m.type, m.text) for m in messages]


def test_an_answer_is_looked_up_checked_and_shown(ask: Ask, model: ScriptedChat) -> None:
    heard = ask("What is safe to spend?", Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER))
    turn = heard.turn
    assert (turn.outcome, turn.text) == ("answered", SAFE_ANSWER)
    assert heard.screens == [SAFE_ANSWER]
    assert heard.progress == ["Checking what is safe to spend"]
    (step,) = turn.steps
    assert (step.tool, step.inputs, step.ended) == ("get_safe_to_spend", {}, "ok")
    assert step.words == "What is safe to spend, today: $426.33 safe to spend."
    assert turn.usage.input_tokens == 200 and turn.usage.output_tokens == 20
    assert model.tools == [
        "get_cycle_overview",
        "get_spending",
        "find_transactions",
        "get_safe_to_spend",
        "check_affordability",
        "get_goal_status",
        "project_balance",
        "list_recurring",
    ]


def test_a_question_that_needs_no_lookup_is_answered(ask: Ask) -> None:
    turn = ask("Can you pay my rent?", Reply(text="No, I can only read.")).turn
    assert (turn.outcome, turn.steps) == ("answered", ())


def test_words_before_a_lookup_are_replaced_by_the_answer(ask: Ask) -> None:
    heard = ask("Safe?", Reply(text="Let me check.", calls=(SAFE,)), Reply(text=SAFE_ANSWER))
    assert heard.screens == ["Let me check.", SAFE_ANSWER]


# The figure check


@pytest.mark.parametrize("size", [1, 2, 5, 40])
def test_a_wrong_amount_is_never_shown_and_is_tried_once_more(
    ask: Ask, model: ScriptedChat, size: int
) -> None:
    model.size = size
    heard = ask(
        "What is left?",
        Reply(calls=(SAFE,)),
        Reply(text="You have **$500.00** left."),
        Reply(text=SAFE_ANSWER),
    )
    assert (heard.turn.outcome, heard.turn.text) == ("answered", SAFE_ANSWER)
    assert heard.screens[-1] == SAFE_ANSWER
    assert not any("5" in screen for screen in heard.screens[:-1])
    assert "Checking the figures again" in heard.progress
    assert "$500.00" in model.requests[-1][-1].text  # It is told which amount.


def test_a_second_wrong_amount_withholds_the_answer(ask: Ask, model: ScriptedChat) -> None:
    heard = ask(
        "What is left?",
        Reply(calls=(SAFE,)),
        Reply(text="You have $500.00 left."),
        Reply(text="You have $501.00 left."),
    )
    assert heard.turn.outcome == "withheld"
    assert "$" not in "".join(heard.screens) + heard.turn.text
    assert "$426.33" in heard.turn.steps[0].words
    # The next question sees the lookup, and neither wrong answer.
    assert ask("And now?", Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER)).turn.outcome == "answered"
    sent = str(model.requests[-2])
    assert "$426.33" in sent and "$500.00" not in sent and "$501.00" not in sent


def test_an_amount_typed_in_the_message_passes(ask: Ask) -> None:
    turn = ask(
        "Can I afford a $180 jacket?",
        Reply(calls=(SAFE,)),
        Reply(text="Yes, $180.00 fits in the $426.33 left."),
    ).turn
    assert turn.outcome == "answered"


def test_an_earlier_amount_has_to_be_looked_up_again(ask: Ask) -> None:
    ask("What is left?", Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER))
    heard = ask(
        "Say that again?", Reply(text=SAFE_ANSWER), Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER)
    )
    assert heard.turn.outcome == "answered" and len(heard.turn.steps) == 1
    assert "$" not in heard.screens[0]


# The stops


def test_a_repeated_lookup_reuses_its_result(ask: Ask, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = []
    real = lookups.safe_to_spend

    def counted(*args: Any) -> Any:
        ran.append(args)
        return real(*args)

    monkeypatch.setattr(lookups, "safe_to_spend", counted)
    turn = ask(
        "Left?", Reply(calls=(SAFE, SAFE)), Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER)
    ).turn
    assert [step.ended for step in turn.steps] == ["ok", "repeat", "repeat"]
    assert len(ran) == 1 and turn.steps[2].result == turn.steps[0].result


def test_the_same_lookup_with_its_defaults_spelled_out_is_a_repeat(ask: Ask) -> None:
    calls = (spending(), spending(period="current", group_by="category", limit=10))
    turn = ask("?", Reply(calls=calls[:1]), Reply(calls=calls[1:]), Reply(text="$84.73")).turn
    assert [step.ended for step in turn.steps] == ["ok", "repeat"]


def test_a_failed_lookup_is_named_and_the_others_still_count(
    ask: Ask, model: ScriptedChat, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def down(*args: object) -> None:
        raise OperationalError("SELECT secret", {}, Exception("connection lost"))

    monkeypatch.setattr(lookups, "safe_to_spend", down)
    with caplog.at_level(logging.WARNING):
        turn = ask(
            "Left, and food?",
            Reply(calls=(SAFE, spending())),
            Reply(text="You spent $84.73. I could not check what is left."),
        ).turn
    assert [(s.tool, s.ended) for s in turn.steps] == [
        ("get_safe_to_spend", "failed"),
        ("get_spending", "ok"),
    ]
    assert turn.outcome == "answered"
    assert turn.steps[0].words == "Could not check what is safe to spend."
    failed = next(m for m in model.requests[-1] if isinstance(m, ToolMessage))
    assert failed.status == "error" and "SELECT" not in failed.text
    assert "SELECT" not in caplog.text


@pytest.mark.parametrize(
    "call",
    [
        ("get_spending", {"category": "Yachts"}),
        ("get_spending", {"period": "someday"}),
        ("get_spending", {"period": "2030-01-01"}),
        ("get_spending", {"group_by": "moon"}),
        ("get_spending", {"date_from": "2026-11-20", "date_to": "2026-11-01"}),
        ("delete_everything", {}),
    ],
)
def test_inputs_that_make_no_sense_are_a_failed_step(
    ask: Ask, call: tuple[str, dict[str, Any]]
) -> None:
    turn = ask("?", Reply(calls=(call,)), Reply(text="I could not check that.")).turn
    assert [step.ended for step in turn.steps] == ["failed"] and turn.outcome == "answered"


def test_a_mistake_in_the_code_is_not_hidden(ask: Ask, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*args: object) -> None:
        raise ZeroDivisionError

    monkeypatch.setattr(lookups, "safe_to_spend", broken)
    with pytest.raises(ZeroDivisionError):
        ask("Left?", Reply(calls=(SAFE,)))


def test_ten_lookups_are_allowed_and_then_it_answers(ask: Ask, model: ScriptedChat) -> None:
    replies = [Reply(calls=(on(day),)) for day in range(1, 11)]
    turn = ask("Search", *replies, Reply(text="Nothing stood out.")).turn
    assert turn.outcome == "answered"
    assert [step.ended for step in turn.steps] == ["ok"] * 10
    assert "All 10 lookups" in model.requests[-1][-1].text
    assert "All 10 lookups" not in model.requests[-2][-1].text


def test_an_eleventh_request_ends_the_turn(ask: Ask, model: ScriptedChat) -> None:
    replies = [Reply(calls=(on(day),)) for day in range(1, 12)]
    heard = ask("Search", *replies)
    turn = heard.turn
    assert turn.outcome == "stopped"
    assert [step.ended for step in turn.steps] == ["ok"] * 10 + ["limit"]
    assert len(heard.progress) == 10
    assert ask("And now?", Reply(text="Ask me something smaller.")).turn.outcome == "answered"
    _every_lookup_has_a_result(model.requests[-1])


def test_several_at_once_cannot_pass_the_limit(ask: Ask, model: ScriptedChat) -> None:
    first = Reply(calls=tuple(on(day) for day in range(1, 9)))
    second = Reply(calls=tuple(on(day) for day in range(9, 14)))
    turn = ask("Search", first, second, Reply(text="This is what I found.")).turn
    assert turn.outcome == "answered"
    assert [step.ended for step in turn.steps] == ["ok"] * 10 + ["limit"] * 3
    assert [step.inputs["date_from"] for step in turn.steps] == [
        f"2026-10-{day:02}" for day in range(1, 14)
    ]
    assert (
        ask("And now?", Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER)).turn.steps[0].ended == "ok"
    )
    _every_lookup_has_a_result(model.requests[-1])


def _every_lookup_has_a_result(messages: list[BaseMessage]) -> None:
    wanted = {c["id"] for m in messages if isinstance(m, AIMessage) for c in m.tool_calls}
    assert wanted == {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}


# The memory


def test_a_follow_up_sees_earlier_lookups_and_no_private_thinking(
    ask: Ask, model: ScriptedChat
) -> None:
    ask(
        "Eating out?",
        Reply(calls=(spending(),), thinking=True),
        Reply(text="You spent $999.00."),
        Reply(text="You spent $84.73.", thinking=True),
    )
    # Within one question it keeps its thinking.
    assert "private 0" in str(model.requests[1]) and "$999.00" in str(model.requests[2])
    ask("And groceries?", Reply(calls=(spending("Groceries"),)), Reply(text="$94.64."))
    sent = model.requests[3]
    assert [kind for kind, _ in said(sent)] == ["system", "human", "ai", "tool", "ai", "human"]
    assert "$84.73" in str(sent)
    assert "private" not in str(sent) and "$999.00" not in str(sent)
    assert sent[0].text == model.requests[0][0].text


def test_each_thread_has_its_own_memory(ask: Ask, model: ScriptedChat) -> None:
    ask("First thread", Reply(text="Hello."))
    ask("Second thread", Reply(text="Hello."), thread=FINISHED)
    ask("Setup thread", Reply(text="Hello."), thread=None)
    assert [len(request) for request in model.requests] == [2, 2, 2]


def test_the_note_names_today_and_the_threads_own_cycle(ask: Ask, model: ScriptedChat) -> None:
    ask("What is left?", Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER), thread=FINISHED)
    note = model.requests[0][-1].text
    assert "Today is Wednesday 25 November 2026." in note
    assert "6 November to 19 November 2026" in note or "6 to 19 November 2026" in note
    assert "finished" in note and "A budget is confirmed." in note
    assert "2026" not in model.requests[0][0].text


# Problems with the model


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        (Reply(text="I would rather", stop="refusal"), "refused"),
        (Reply(text="You ha", error=ModelRefusalError("no")), "refused"),
        (Reply(text="You have", stop="max_tokens"), "failed"),
        (Reply(calls=(SAFE,), stop="max_tokens"), "failed"),
        (Reply(text="You have", error=ModelTimeoutError("slow: private text")), "failed"),
        (Reply(error=ModelRateLimitError("busy")), "failed"),
        (Reply(error=ConnectionError("gone")), "failed"),
        (Reply(text=" "), "failed"),
    ],
)
def test_a_problem_with_the_model_is_an_outcome_and_can_be_tried_again(
    ask: Ask,
    model: ScriptedChat,
    reply: Reply,
    outcome: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    turn = ask("What is left?", Reply(calls=(SAFE,)), reply).turn
    assert turn.outcome == outcome
    assert [step.ended for step in turn.steps] == ["ok"]
    assert "private text" not in caplog.text + turn.text
    again = ask("What is left?", Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER)).turn
    assert again.outcome == "answered"
    # Nothing of the failed try is left.
    assert [kind for kind, _ in said(model.requests[2])] == ["system", "human"]


def test_an_answer_cut_off_part_way_leaves_a_working_thread(
    engine: Engine, person: int, memory: Any, model: ScriptedChat
) -> None:
    model.script += [Reply(calls=(SAFE,)), Reply(text=SAFE_ANSWER), Reply(text="Hello.")]
    chat = Chat(engine, memory, model)
    events = chat.ask(person, CURRENT, "What is left?", TODAY)
    next(events)
    events.close()  # type: ignore[attr-defined]
    asked = len(model.requests)
    model.script[asked:] = [Reply(text="Hello.")]
    assert [e for e in chat.ask(person, CURRENT, "Still there?", TODAY)][-1].text == "Hello."
    assert [kind for kind, _ in said(model.requests[-1])] == ["system", "human"]


# What a lookup may touch


def test_postgres_refuses_a_write_from_a_lookup(
    ask: Ask, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    def write(session: Any, *args: object) -> None:
        session.execute(text("UPDATE accounts SET name = 'Changed'"))
        session.commit()

    monkeypatch.setattr(lookups, "safe_to_spend", write)
    turn = ask("Rename it", Reply(calls=(SAFE,)), Reply(text="I could not do that.")).turn
    assert turn.steps[0].ended == "failed"
    with engine.connect() as connection:
        assert not connection.scalar(text("SELECT count(*) FROM accounts WHERE name = 'Changed'"))


def test_numbers_are_hidden_from_the_request_the_memory_and_the_steps(
    ask: Ask, model: ScriptedChat, engine: Engine, memory: Any
) -> None:
    heard = ask(
        "Find the direct debit from 4000 1234 5678 9010, BSB 123-456",
        Reply(calls=(("find_transactions", {"text": "Example Gym", "limit": 1}),)),
        Reply(text="It is your gym, $14.95 on 25 November."),
    )
    kept = str([c.checkpoint for c in memory.list(None)])
    for place in (str(model.requests), kept, heard.turn.model_dump_json()):
        assert "Example Gym" in place and "[number hidden]" in place
        assert not any(n in place for n in ("4000 1234", "123-456", "552019"))
