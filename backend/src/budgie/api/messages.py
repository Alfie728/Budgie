"""One question, from the message sent to the answer saved (decision 152).

The question is saved before the answer starts, so a lost connection keeps it.
The answer is saved when it is complete, and only then is `done` sent.
"""

import logging
import time
import traceback
from collections.abc import Generator
from datetime import date
from threading import Lock

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import ledger, threads
from budgie.agents import Chat, Status, Turn, Words
from budgie.privacy import mask

from . import events

_log = logging.getLogger(__name__)
# Outcomes that leave the question open, so it can be tried again.
_OPEN = ("failed", "refused")


class Refused(ValueError):
    """The question was not taken, with the reason to show."""

    def __init__(self, status: int, reason: str) -> None:
        self.status = status
        super().__init__(reason)


class Running:
    """The threads with an answer on its way. Each takes one question at a time."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._threads: set[tuple[int, date | None]] = set()

    def start(self, account: int, thread: date | None) -> None:
        with self._lock:
            if (account, thread) in self._threads:
                raise Refused(409, "Still working on your last question. Try again in a moment.")
            self._threads.add((account, thread))

    def end(self, account: int, thread: date | None) -> None:
        with self._lock:
            self._threads.discard((account, thread))


class Asking:
    """A question that has been taken. It holds its thread until `end` is called."""

    def __init__(self, running: Running, account: int, thread: date | None, today: date) -> None:
        running.start(account, thread)
        self._running = running
        self.account = account
        self.thread = thread
        self.today = today
        self.text = ""
        self.answer: Generator[events.StreamEvent] | None = None

    def end(self) -> None:
        """Stop the answer if it is still going, then free the thread.

        A browser that goes away leaves the answer part-way, perhaps with a
        lookup or a call to Claude running on another thread. That has to finish
        first, so that two answers never write to one conversation.
        """
        while self.answer is not None:
            try:
                self.answer.close()
                break
            except ValueError:  # Still running.
                time.sleep(0.05)
        self._running.end(self.account, self.thread)


def accept(
    running: Running,
    session: Session,
    account: int,
    thread: date | None,
    text: str | None,
    today: date,
) -> Asking:
    """Take a question and save it, or find the last one again when there is no text."""
    if text is not None and not text.strip():
        raise Refused(422, "Type a question first.")
    asking = Asking(running, account, thread, today)
    try:
        # Read once the thread is held, or an answer finishing now could be asked for again.
        items = threads.open_thread(session, account, thread, today)
        if text is None:
            asking.text = _unanswered(items)
        else:
            # Hidden before it is saved, so no copy of the number is kept (decision 155).
            asking.text = mask(text.strip())
            question = threads.Question(text=asking.text)
            threads.append(session, account, thread, question, today=today)
    except BaseException:
        asking.end()
        raise
    return asking


def _unanswered(items: tuple[threads.ThreadItem, ...]) -> str:
    for item in reversed(items):
        if isinstance(item.content, threads.Question):
            return item.content.text
        if isinstance(item.content, threads.Answer) and item.content.outcome not in _OPEN:
            break
    raise Refused(409, "There is no question waiting for an answer.")


def answer(chat: Chat, engine: Engine, asking: Asking) -> Generator[events.StreamEvent]:
    """The answer as it is written, then `done` once it is saved."""
    try:
        for event in chat.ask(asking.account, asking.thread, asking.text, asking.today):
            if isinstance(event, Status):
                yield events.Status(text=event.text)
            elif isinstance(event, Words):
                yield events.Token(text=event.text, attempt=event.attempt)
            else:
                yield _save(engine, asking, event)
    except Exception as error:
        # Where it broke and never what it said, which can quote the user's data (decision 95).
        place = "".join(traceback.format_tb(error.__traceback__))
        _log.error("An answer broke: %s\n%s", type(error).__name__, place)
        yield events.Error(message="Something went wrong. Your question is saved.")


def _save(engine: Engine, asking: Asking, turn: Turn) -> events.Done:
    with Session(engine) as session, session.begin():
        item = threads.append(
            session,
            asking.account,
            asking.thread,
            threads.Answer(
                text=turn.text, outcome=turn.outcome, steps=turn.steps, usage=turn.usage
            ),
            today=asking.today,
            as_of=ledger.as_of(session, asking.account, asking.today),
            trace_id=turn.trace,
        )
    return events.Done(id=item.id, text=turn.text, outcome=turn.outcome, steps=turn.steps)
