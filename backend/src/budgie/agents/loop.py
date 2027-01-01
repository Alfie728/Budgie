"""The rules around Claude (decision 153): count, reuse, stop, check, and tidy the memory.

Claude decides what to look up and writes the answer. Everything here is code.
The record of a question is kept apart from the conversation: what was asked,
each step, and why it stopped.
"""

import json
import logging
from collections.abc import Callable
from typing import Annotated, Any, NotRequired

from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelRequest,
    ModelResponse,
    ToolCallRequest,
    hook_config,
)
from langchain_core.exceptions import ModelError, ModelRefusalError
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
    ToolCall,
    ToolMessage,
)
from langchain_core.tools import ToolException
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.runtime import Runtime
from langgraph.types import Command, Overwrite
from pydantic import BaseModel, JsonValue, ValidationError
from sqlalchemy.exc import SQLAlchemyError

from budgie.privacy import mask, mask_inputs
from budgie.threads import Outcome, Step

from . import figures, prompt, wording
from .tools import Context

LIMIT = 10
WITHHELD = (
    "I could not confirm the figures in my answer, so I have not shown it. "
    "What I looked up is below."
)
STOPPED = (
    f"I used all {LIMIT} lookups before I could finish an answer. What I looked up is below. "
    "A narrower question should work."
)
REFUSED = "Claude would not answer that one. You can try again, or ask it another way."
FAILED = "I could not finish an answer. Your question is saved, so you can try again."

_log = logging.getLogger(__name__)
# What a message is for, kept on the message itself. Claude is not sent this.
_ROLE = "budgie"


def _add(old: list[dict[str, Any]] | None, new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return (old or []) + new


class Record(AgentState[Any]):
    """The conversation, and beside it the record of the question being answered."""

    question: NotRequired[str]
    steps: NotRequired[Annotated[list[dict[str, Any]], _add]]
    tries: NotRequired[int]
    outcome: NotRequired[Outcome | None]
    answer: NotRequired[str]


class ModelProblem(Exception):
    """Claude could not be reached, or gave up part-way. It ends the turn and never the app."""

    def __init__(self, outcome: Outcome) -> None:
        self.outcome: Outcome = outcome
        super().__init__(outcome)


def marked_as(message: BaseMessage, role: str) -> bool:
    return message.additional_kwargs.get(_ROLE) == role


def question(note: str, text: str) -> HumanMessage:
    """The dated note goes with the question, so the fixed instructions never change."""
    return HumanMessage(
        [{"type": "text", "text": note}, {"type": "text", "text": text}],
        additional_kwargs={_ROLE: "question"},
    )


def allowed(text: str, steps: list[Step]) -> set[int]:
    """The amounts an answer may use: looked up for this question, or typed in it."""
    return figures.typed(text) | figures.looked_up(step.result for step in steps)


def _saved(number: int, step: Step) -> dict[str, Any]:
    """Numbered, because lookups that run side by side finish in any order."""
    return {"number": number, "step": step.model_dump(mode="json")}


def in_order(saved: list[dict[str, Any]]) -> list[Step]:
    return [Step.model_validate(s["step"]) for s in sorted(saved, key=lambda s: s["number"])]


def _without_thinking(message: AnyMessage) -> AnyMessage:
    if not isinstance(message, AIMessage) or isinstance(message.content, str):
        return message
    kept = [
        block
        for block in message.content
        if isinstance(block, str) or block.get("type") not in ("thinking", "redacted_thinking")
    ]
    return message.model_copy(update={"content": kept})


def tidy(messages: list[AnyMessage]) -> list[AnyMessage]:
    """What Claude keeps from earlier questions (decision 154).

    Questions, answers and lookups stay. Private thinking, blocked answers and
    the notes about them go. A question that never got an answer goes whole,
    because its last lookup may have no result, which the API refuses.
    """
    kept: list[AnyMessage] = []
    turn: list[AnyMessage] = []
    for message in messages:
        if marked_as(message, "question"):
            turn = []
        turn.append(message)
        if marked_as(message, "answer"):
            kept += [_without_thinking(m) for m in turn if not marked_as(m, "blocked")]
            turn = []
    return kept


def _marked(message: AIMessage, role: str) -> AIMessage:
    return message.model_copy(
        update={"additional_kwargs": message.additional_kwargs | {_ROLE: role}}
    )


def _answer(text: str) -> AIMessage:
    return AIMessage(text, additional_kwargs={_ROLE: "answer"})


def _lookup_key(request: ToolCallRequest, call: ToolCall) -> str:
    """The same for two lookups whose inputs match once the defaults are filled in."""
    schema = request.tool.tool_call_schema if request.tool else None
    inputs: Any = call["args"]
    if call["name"] != request.tool_call["name"]:
        return ""
    if isinstance(schema, type) and issubclass(schema, BaseModel):
        try:
            inputs = schema.model_validate(inputs).model_dump(mode="json")
        except ValidationError:
            pass
    return json.dumps([call["name"], inputs], sort_keys=True, default=str)


class Rules(AgentMiddleware[Record, Context]):
    """Budgie's rules, added to LangChain's own agent loop."""

    state_schema = Record

    def before_agent(self, state: Record, runtime: Runtime[Context]) -> dict[str, Any]:
        """Once, before a new question. Never in the middle of one."""
        *earlier, new = state["messages"]
        block = new.content[-1]
        return {
            "messages": [RemoveMessage(id=REMOVE_ALL_MESSAGES), *tidy(earlier), new],
            "question": block["text"] if isinstance(block, dict) else block,
            "steps": Overwrite([]),
            "tries": 0,
            "outcome": None,
            "answer": "",
        }

    def wrap_model_call(
        self,
        request: ModelRequest[Context],
        handler: Callable[[ModelRequest[Context]], ModelResponse[Any]],
    ) -> ModelResponse[Any]:
        import anthropic
        import httpx2

        try:
            return handler(request)
        except ModelRefusalError:
            raise ModelProblem("refused") from None
        except (
            ModelError,
            anthropic.AnthropicError,
            httpx2.HTTPError,
            TimeoutError,
            ConnectionError,
        ) as error:
            # The kind of problem only. Its message can quote what was sent.
            _log.warning("The chat model failed: %s", type(error).__name__)
            raise ModelProblem("failed") from None

    def wrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[Any]],
    ) -> ToolMessage | Command[Any]:
        call = request.tool_call
        name, inputs = call["name"], call["args"]
        steps = in_order(request.state.get("steps") or [])
        batch = request.state["messages"][-1].tool_calls
        # Several can be asked for at once, and each sees the same count from before them.
        place = next(i for i, each in enumerate(batch) if each["id"] == call["id"])
        number = len(steps) + place + 1
        key = _lookup_key(request, call)

        def end(ended: Any, text: str, words: str, result: JsonValue = None) -> Command[Any]:
            if number == LIMIT:
                text = f"{text}\n\n{prompt.last_lookup(LIMIT)}"
            step = Step(
                tool=name, inputs=mask_inputs(inputs), result=result, ended=ended, words=mask(words)
            )
            bad = ended in ("failed", "limit")
            message = ToolMessage(
                text, tool_call_id=call["id"], name=name, status="error" if bad else "success"
            )
            return Command(update={"messages": [message], "steps": [_saved(number, step)]})

        if number > LIMIT:
            return end("limit", prompt.last_lookup(LIMIT), wording.over_limit(name, inputs, LIMIT))
        for step in steps:
            if step.ended == "ok" and key == _lookup_key(
                request, ToolCall(name=step.tool, args=step.inputs, id=None)
            ):
                text = json.dumps(step.result, ensure_ascii=False)
                return end("repeat", text, wording.repeated(step.words), step.result)
        if any(key == _lookup_key(request, each) for each in batch[:place]):
            return end("repeat", prompt.SAME, wording.repeated(""))
        try:
            reply = handler(request)
        except ToolException as error:
            return end("failed", mask(str(error)), wording.failed(name, inputs))
        except SQLAlchemyError as error:
            _log.warning("A lookup failed: %s: %s", name, type(error).__name__)
            return end("failed", prompt.FAILED, wording.failed(name, inputs))
        assert isinstance(reply, ToolMessage)
        if reply.status == "error":  # An unknown tool, or inputs of the wrong type.
            return end("failed", mask(reply.text), wording.failed(name, inputs))
        result = json.loads(reply.text)
        return end("ok", reply.text, wording.done(name, inputs, result), result)

    @hook_config(can_jump_to=["model", "end"])
    def after_model(self, state: Record, runtime: Runtime[Context]) -> dict[str, Any] | None:
        message = state["messages"][-1]
        assert isinstance(message, AIMessage)
        steps = in_order(state.get("steps") or [])
        stop = message.response_metadata.get("stop_reason")
        if stop == "refusal":
            return {"outcome": "refused", "answer": REFUSED, "jump_to": "end"}
        if stop not in ("end_turn", "tool_use", "stop_sequence"):  # Cut short, for one.
            _log.warning("The chat model stopped early: %s", stop)
            return {"outcome": "failed", "answer": FAILED, "jump_to": "end"}
        if message.tool_calls:
            if len(steps) < LIMIT:
                return None
            # It was told to answer and asked again. The request has no result, so it goes.
            asked_for = [
                Step(
                    tool=call["name"],
                    inputs=mask_inputs(call["args"]),
                    ended="limit",
                    words=mask(wording.over_limit(call["name"], call["args"], LIMIT)),
                )
                for call in message.tool_calls
            ]
            return {
                "messages": [RemoveMessage(id=str(message.id)), _answer(STOPPED)],
                "steps": [_saved(LIMIT + i, step) for i, step in enumerate(asked_for, 1)],
                "outcome": "stopped",
                "answer": STOPPED,
                "jump_to": "end",
            }
        text = message.text.strip()
        if not text:
            return {"outcome": "failed", "answer": FAILED, "jump_to": "end"}
        bad = figures.wrong(text, allowed(state.get("question", ""), steps))
        if not bad:
            return {"messages": [_marked(message, "answer")], "outcome": "answered", "answer": text}
        blocked = _marked(message, "blocked")
        if state.get("tries"):
            return {
                "messages": [blocked, _answer(WITHHELD)],
                "outcome": "withheld",
                "answer": WITHHELD,
                "jump_to": "end",
            }
        note = HumanMessage(prompt.not_shown(bad), additional_kwargs={_ROLE: "blocked"})
        return {"messages": [blocked, note], "tries": 1, "jump_to": "model"}
