"""Ask one question the way the app does, in a throwaway world (decisions 77 and 152)."""

import hashlib
import json
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import accounts, categorise, config, cycles, ledger, llm, synth
from budgie.agents import Chat, Event, Turn, Words, prompt, tools
from budgie.cycles.calendar import DAY
from budgie.model import Model
from budgie.synth import demo
from budgie.synth.setup import sort
from budgie.testing import Reply
from budgie.threads import Outcome, Step, Usage

from ..shared.guard import Guard
from ..shared.world import database
from .cases import CASES, TODAY, Case, Persona

# The day the newcomer first uploaded a file. They never confirm a budget.
_JOINED = date(2026, 10, 12)


class Said(Model):
    """One reply from Claude, as it came. Its private thinking is left out."""

    text: str = ""
    calls: tuple[tuple[str, dict[str, Any]], ...] = ()
    stop: str | None = None

    def reply(self) -> Reply:
        return Reply(text=self.text, calls=self.calls, stop=self.stop)


class Exchange(Model):
    question: str
    answer: str


class Ran(Model):
    """What happened when one question was asked."""

    note: str
    earlier: tuple[Exchange, ...] = ()
    # What was on the screen in each attempt, including words that were replaced.
    shown: tuple[str, ...]
    text: str
    outcome: Outcome
    steps: tuple[Step, ...]
    usage: Usage
    seconds: float
    replies: tuple[Said, ...]
    retried: bool = False
    # Claude could not be reached. A refusal or a reply cut short is an answer, though a wrong one.
    unreachable: bool = False


class World(Model, arbitrary_types_allowed=True):
    engine: Engine
    personas: dict[Persona, int]

    def thread(self, session: Session, case: Case) -> date | None:
        if case.thread == "setup":
            return None
        account = self.personas[case.persona]
        cycle = cycles.at(session, account, TODAY)
        if case.thread == "finished":
            cycle = cycles.at(session, account, cycle.start - DAY)
        return cycle.start


@contextmanager
def world(guard: Guard) -> Iterator[World]:
    """A new database with everyone in it, loaded once for a whole run."""
    with database(guard) as engine:
        yield World(engine=engine, personas=load(engine, guard.settings))


def load(engine: Engine, settings: config.Settings) -> dict[Persona, int]:
    personas: list[Persona] = list(dict.fromkeys(case.persona for case in CASES))

    def one(persona: Persona) -> int:
        with Session(engine) as session:
            with session.begin():
                account = accounts.create(session)
            if persona == "newcomer":
                _join(session, account, settings)
            else:
                demo.load(session, account, persona, TODAY, settings)
            session.commit()
            return account

    with ThreadPoolExecutor(len(personas)) as pool:
        return dict(zip(personas, pool.map(one, personas), strict=True))


def _join(session: Session, account: int, settings: config.Settings) -> None:
    """Two uploads, with what was bought sorted and nothing confirmed."""
    for day in (_JOINED, TODAY):
        made = synth.generate(1, day, profile=settings.profile, persona="fortnightly")
        ledger.import_file(session, account, made.export, received_on=day)
        if day == _JOINED:
            sort(session, account, "fortnightly", settings)
    categorise.run(session, account, settings=settings)


class _Recorder(BaseCallbackHandler):
    """Keeps each reply, so that a paid run can be replayed for free."""

    def __init__(self) -> None:
        self.replies: list[Said] = []
        self.broke = False

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self.broke = True

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        made = response.generations[0][0]
        self.broke = False
        assert isinstance(made, ChatGeneration) and isinstance(made.message, AIMessage)
        message = made.message
        self.replies.append(
            Said(
                text=message.text,
                calls=tuple((call["name"], call["args"]) for call in message.tool_calls),
                stop=message.response_metadata.get("stop_reason"),
            )
        )


def _listen(events: Iterator[Event]) -> tuple[tuple[str, ...], Turn]:
    """What was on the screen in each attempt, and the turn that ended it."""
    shown: dict[int, str] = {}
    for event in events:
        if isinstance(event, Words):
            shown[event.attempt] = shown.get(event.attempt, "") + event.text
        elif isinstance(event, Turn):
            return tuple(text for text in shown.values() if text), event
    raise AssertionError("The chat ended without a turn")


def _add(one: Usage, other: Usage) -> Usage:
    return Usage(
        input_tokens=one.input_tokens + other.input_tokens,
        output_tokens=one.output_tokens + other.output_tokens,
    )


def ask(world: World, case: Case, model: BaseChatModel) -> Ran:
    """Ask the case's question, after any earlier ones, with a memory of its own."""
    account = world.personas[case.persona]
    with Session(world.engine) as session:
        thread = world.thread(session, case)
        note = prompt.note(session, account, thread, TODAY)
    recorder = _Recorder()
    model = model.model_copy(update={"callbacks": [recorder]})
    chat = Chat(world.engine, InMemorySaver(), model)
    started = time.monotonic()
    earlier: list[Exchange] = []
    usage = Usage(input_tokens=0, output_tokens=0)
    for text in case.earlier:
        shown, turn = _listen(chat.ask(account, thread, text, TODAY))
        usage = _add(usage, turn.usage)
        if turn.outcome != "answered":
            break  # A follow-up would measure nothing, so this turn is the result.
        earlier.append(Exchange(question=text, answer=turn.text))
    else:
        shown, turn = _listen(chat.ask(account, thread, case.text, TODAY))
        usage = _add(usage, turn.usage)
    return Ran(
        note=note,
        earlier=tuple(earlier),
        shown=shown,
        text=turn.text,
        outcome=turn.outcome,
        steps=turn.steps,
        usage=usage,
        seconds=round(time.monotonic() - started, 1),
        replies=tuple(recorder.replies),
        unreachable=turn.outcome == "failed" and recorder.broke,
    )


def ask_again(world: World, case: Case, model: Callable[[], BaseChatModel]) -> Ran:
    """One more try when Claude could not be reached (decision 133). Any other failure stands."""
    ran = ask(world, case, model())
    if not ran.unreachable:
        return ran
    again = ask(world, case, model())
    return again.model_copy(update={"usage": _add(ran.usage, again.usage), "retried": True})


def instructions(engine: Engine) -> str:
    """Identifies what Claude is told: the instructions, and each lookup's words and inputs."""
    lookups = [[t.name, t.description, t.args] for t in tools.build(engine)]
    said = json.dumps([prompt.INSTRUCTIONS, lookups], sort_keys=True)
    return hashlib.sha256(said.encode()).hexdigest()


def claude(guard: Guard, job: llm.Job) -> Callable[[], BaseChatModel]:
    key = guard.settings.anthropic_key
    if not key:
        raise config.ConfigError("A live run requires ANTHROPIC_API_KEY.")
    return lambda: llm.chat(key, job)
