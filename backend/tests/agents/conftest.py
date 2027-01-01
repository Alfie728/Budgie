"""The demo person and a chat with a scripted model, asked through `Chat.ask`."""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date

import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import accounts, config, db
from budgie.agents import Chat, Event, Status, Turn, Words
from budgie.synth import demo
from budgie.testing import Reply, ScriptedChat

TODAY = date(2026, 11, 25)
CURRENT = date(2026, 11, 20)
FINISHED = date(2026, 11, 6)


@pytest.fixture(scope="module")
def person(engine: Engine) -> int:
    """Paid fortnightly, with a confirmed budget and $426.33 safe to spend."""
    with Session(engine) as session:
        with session.begin():
            account = accounts.the_account(session)
        demo.load(session, account, "fortnightly", TODAY, config.load({}))
        session.commit()
    return account


@pytest.fixture
def memory(database_url: str) -> Iterator[PostgresSaver]:
    """Emptied after each test, so that each starts with a new thread."""
    memory = db.checkpoints(database_url)
    yield memory
    for thread in {c.config.get("configurable", {})["thread_id"] for c in memory.list(None)}:
        memory.delete_thread(thread)
    db.close(memory)


@dataclass(frozen=True)
class Heard:
    """Everything one question produced."""

    events: list[Event]

    @property
    def turn(self) -> Turn:
        turns = [e for e in self.events if isinstance(e, Turn)]
        assert turns == self.events[-1:], "Exactly one turn, and last"
        return turns[0]

    @property
    def screens(self) -> list[str]:
        """What each attempt had on screen by its end."""
        shown: dict[int, str] = {}
        for event in self.events:
            if isinstance(event, Words):
                assert event.attempt == max([event.attempt, *shown]), "Never back to an old try"
                shown[event.attempt] = shown.get(event.attempt, "") + event.text
        return list(shown.values())

    @property
    def progress(self) -> list[str]:
        return [e.text for e in self.events if isinstance(e, Status)]


type Ask = Callable[..., Heard]


@pytest.fixture
def model() -> ScriptedChat:
    return ScriptedChat(script=[])


@pytest.fixture
def ask(engine: Engine, person: int, memory: PostgresSaver, model: ScriptedChat) -> Iterator[Ask]:
    """Ask with the replies the model will give. Unused or unexpected ones fail the test."""
    chat = Chat(engine, memory, model)

    def one(
        text: str, *replies: Reply, thread: date | None = CURRENT, today: date = TODAY
    ) -> Heard:
        model.script.extend(replies)
        return Heard(list(chat.ask(person, thread, text, today)))

    yield one
    model.assert_done()
