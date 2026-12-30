"""Ask a question about the money, and get the answer as it is written (decision 152)."""

from collections.abc import Generator, Iterator, Mapping
from contextvars import copy_context
from dataclasses import dataclass
from datetime import date
from typing import Any, cast
from uuid import uuid4

from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langsmith import Client, tracing_context
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie.model import Model
from budgie.privacy import mask
from budgie.threads import Outcome, Step, Usage

from . import prompt, tools, wording
from .figures import Gate
from .loop import FAILED, LIMIT, REFUSED, ModelProblem, Rules, allowed, in_order, question


class Status(Model):
    """A progress line, such as "Adding up your spending"."""

    text: str


class Words(Model):
    """A piece of the answer. A piece from a later attempt replaces the earlier ones."""

    text: str
    attempt: int


class Turn(Model):
    """The whole answer, exactly once and last. `trace` finds it in LangSmith, when that is on."""

    text: str
    outcome: Outcome
    steps: tuple[Step, ...]
    usage: Usage
    trace: str | None = None


Event = Status | Words | Turn


@dataclass(frozen=True)
class Tracing:
    """Where to send traces. Everything in one is already masked (decision 155)."""

    client: Client
    project: str


class Chat:
    """One agent with read-only lookups, the figure check and a memory for each thread.

    A problem with the model never raises: it arrives as the turn's outcome. The
    caller runs one question at a time for each thread, and saves what it shows.
    """

    def __init__(
        self,
        engine: Engine,
        checkpoints: BaseCheckpointSaver[Any],
        model: BaseChatModel,
        tracing: Tracing | None = None,
    ) -> None:
        # Postgres itself refuses a write from a lookup, whatever the code does.
        self._engine = engine.execution_options(postgresql_readonly=True)
        self._tracing = tracing
        self._agent = create_agent(
            model,
            tools=tools.build(self._engine),
            system_prompt=prompt.INSTRUCTIONS,
            middleware=[Rules()],
            checkpointer=checkpoints,
            context_schema=tools.Context,
        )

    def ask(self, account: int, thread: date | None, text: str, today: date) -> Iterator[Event]:
        """`thread` is its cycle's start date, or None for Setup."""
        asked = mask(text)
        with Session(self._engine) as session:
            note = prompt.note(session, account, thread, today)
        run = uuid4()
        answer = _Answer(asked)
        updates = self._run(
            {"messages": [question(note, asked)]},
            {
                "run_id": run,
                "run_name": "chat",
                "configurable": {"thread_id": f"{account}:{thread or 'setup'}"},
            },
            tools.Context(account, today),
        )
        try:
            for kind, data in updates:
                yield from answer.words(data) if kind == "messages" else answer.update(data)
        except ModelProblem as problem:
            answer.outcome = problem.outcome
            answer.text = REFUSED if problem.outcome == "refused" else FAILED
        finally:
            updates.close()
        assert answer.outcome, "The agent ended without an outcome"
        yield Turn(
            text=answer.text,
            outcome=answer.outcome,
            steps=tuple(answer.steps),
            usage=Usage(input_tokens=answer.read, output_tokens=answer.written),
            trace=str(run) if self._tracing else None,
        )

    def _run(
        self, messages: Any, config: RunnableConfig, context: tools.Context
    ) -> Generator[tuple[str, Any]]:
        """The agent's own events, each step taken inside one tracing setting.

        A web server moves a stream between threads, which would lose a setting
        made in one of them. Left alone, LangChain also traces whenever the
        environment says so, and Budgie decides that for itself.
        """
        place = copy_context()
        setting = (
            tracing_context(
                enabled=True, client=self._tracing.client, project_name=self._tracing.project
            )
            if self._tracing
            else tracing_context(enabled=False)
        )
        place.run(setting.__enter__)

        def start() -> Generator[Any]:
            # A generator, though its type says only that it can be iterated.
            return cast(
                "Generator[Any]",
                self._agent.stream(
                    messages,
                    config,
                    context=context,
                    stream_mode=["messages", "updates"],
                    version="v2",
                ),
            )

        stream = place.run(start)
        try:
            while (part := place.run(next, stream, None)) is not None:
                yield part["type"], part["data"]
        finally:
            place.run(stream.close)


class _Answer:
    """What has been shown and found so far for one question."""

    def __init__(self, asked: str) -> None:
        self.asked = asked
        self._saved: list[dict[str, Any]] = []
        self.outcome: Outcome | None = None
        self.text = ""
        self.read = self.written = 0
        self._attempt = 1
        self._shown = False
        self._gate = self._new_gate()

    @property
    def steps(self) -> list[Step]:
        return in_order(self._saved)

    def _new_gate(self) -> Gate:
        return Gate(allowed(self.asked, self.steps))

    def words(self, data: Any) -> Iterator[Event]:
        message, about = data
        if about.get("langgraph_node") == "model" and isinstance(message, AIMessageChunk):
            yield from self._show(self._gate.feed(message.text))

    def _show(self, ready: str) -> Iterator[Event]:
        if ready:
            self._shown = True
            yield Words(text=ready, attempt=self._attempt)

    def _start_again(self) -> Iterator[Event]:
        """The next words replace the ones on screen, which are cleared straight away."""
        self._gate = self._new_gate()
        if self._shown:
            self._attempt += 1
            self._shown = False
            yield Words(text="", attempt=self._attempt)

    def update(self, data: Mapping[str, Any]) -> Iterator[Event]:
        for node, change in data.items():
            for each in change if isinstance(change, list) else [change]:
                if node == "model":
                    yield from self._model(each)
                elif each:
                    yield from self._rules(each)

    def _model(self, change: Mapping[str, Any]) -> Iterator[Event]:
        """One finished model call. The rules have not looked at it yet."""
        message = change["messages"][-1]
        assert isinstance(message, AIMessage)
        if usage := message.usage_metadata:
            self.read += usage["input_tokens"]
            self.written += usage["output_tokens"]
        if message.tool_calls:
            yield from self._start_again()
            if len(self._saved) < LIMIT:
                for line in dict.fromkeys(wording.doing(c["name"]) for c in message.tool_calls):
                    yield Status(text=line)

    def _rules(self, change: Mapping[str, Any]) -> Iterator[Event]:
        """What the rules recorded: a step, a blocked answer or the end."""
        steps = change.get("steps")
        if isinstance(steps, list):
            self._saved += steps
            self._gate = self._new_gate()
        if change.get("tries"):
            yield from self._start_again()
            yield Status(text="Checking the figures again")
        if outcome := change.get("outcome"):
            self.outcome, self.text = outcome, change["answer"]
            if outcome == "answered":
                yield from self._show(self._gate.finish())
