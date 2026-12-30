"""Disposable PostgreSQL databases and a scripted chat model, for tests and synthetic evals."""

import json
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any

import psycopg
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel, generate_from_stream
from langchain_core.messages import AIMessageChunk, BaseMessage
from langchain_core.messages.tool import tool_call_chunk
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from psycopg import sql
from sqlalchemy import make_url

from budgie.model import Model


@contextmanager
def temporary_database(server_url: str, template: str | None = None) -> Iterator[str]:
    """Create a database, give its address, and drop it afterwards."""
    name = f"budgie_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server_url, autocommit=True) as server:
        create(server, name, template=template)
    try:
        yield database_url(server_url, name)
    finally:
        with psycopg.connect(server_url, autocommit=True) as server:
            drop(server, name)


def database_url(server_url: str, name: str) -> str:
    """The address of database `name` on the test server, which psycopg and SQLAlchemy both read."""
    return make_url(server_url).set(database=name).render_as_string(hide_password=False)


def create(server: psycopg.Connection, name: str, template: str | None = None) -> None:
    statement = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    if template is not None:
        statement += sql.SQL(" TEMPLATE {}").format(sql.Identifier(template))
    server.execute(statement)


def drop(server: psycopg.Connection, name: str) -> None:
    server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


class Reply(Model, arbitrary_types_allowed=True):
    """One scripted model call: what it says, the lookups it asks for, and how it ends.

    With an `error`, the text arrives first and the call then fails.
    """

    text: str = ""
    calls: tuple[tuple[str, dict[str, Any]], ...] = ()
    stop: str | None = None
    thinking: bool = False
    error: Exception | None = None


class ScriptedChat(BaseChatModel):
    """Claude's part of the chat, scripted. It streams in small pieces, as Claude does.

    LangChain's own fake cannot stream a request for a lookup. A call past the
    end of the script is a test failure, and every request is kept to look at.
    """

    script: list[Reply]
    requests: list[list[BaseMessage]] = []
    tools: list[str] = []
    size: int = 3

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        self.tools[:] = [tool.name for tool in tools]
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return generate_from_stream(self._stream(messages, stop, run_manager, **kwargs))

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        number = len(self.requests)
        if number >= len(self.script):
            raise AssertionError("Unexpected chat request")
        self.requests.append(list(messages))
        for message in self._pieces(self.script[number], number):
            chunk = ChatGenerationChunk(message=message)
            if run_manager:
                run_manager.on_llm_new_token(message.text, chunk=chunk)
            yield chunk

    def _pieces(self, reply: Reply, number: int) -> Iterator[AIMessageChunk]:
        if reply.thinking:
            block = {"type": "thinking", "thinking": "", "signature": f"private {number}"}
            yield AIMessageChunk(content=[block | {"index": 0}])
        for start in range(0, len(reply.text), self.size):
            piece = reply.text[start : start + self.size]
            yield AIMessageChunk(content=[{"type": "text", "text": piece, "index": 1}])
        if reply.error:
            raise reply.error
        for index, (name, inputs) in enumerate(reply.calls):
            identity = f"call_{number}_{index}"
            for part in ({"name": name, "args": "", "id": identity}, {"args": json.dumps(inputs)}):
                yield AIMessageChunk(
                    content="", tool_call_chunks=[tool_call_chunk(**part, index=index + 2)]
                )
        yield AIMessageChunk(
            content="",
            response_metadata={
                "stop_reason": reply.stop or ("tool_use" if reply.calls else "end_turn")
            },
            usage_metadata={"input_tokens": 100, "output_tokens": 10, "total_tokens": 110},
            chunk_position="last",
        )

    def assert_done(self) -> None:
        if len(self.requests) != len(self.script):
            raise AssertionError("Unused scripted reply")
