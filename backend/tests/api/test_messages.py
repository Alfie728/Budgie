"""A question sent to a thread, its streamed answer, and what is saved (decision 152)."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from langchain_core.exceptions import ModelTimeoutError
from langgraph.checkpoint.postgres import PostgresSaver
from sqlalchemy import Engine

from budgie import api, db
from budgie.agents import Chat, lookups
from budgie.testing import Reply, ScriptedChat

MONDAY = date(2026, 3, 2)
SPENDING: tuple[str, dict[str, Any]] = ("get_spending", {})
ANSWER = "You spent $42.50 this month."
LOOKED_UP = [Reply(calls=(SPENDING,)), Reply(text=ANSWER)]


@pytest.fixture
def memory(database_url: str) -> Iterator[PostgresSaver]:
    memory = db.checkpoints(database_url)
    yield memory
    db.close(memory)


@pytest.fixture
def model() -> ScriptedChat:
    return ScriptedChat(script=[])


@pytest.fixture
def app(client: Any, upload: Any, engine: Engine, memory: Any, model: ScriptedChat) -> TestClient:
    """An imported history with no budget, so questions go to the Setup thread."""
    upload([(0, "Sample Cafe", -1250), (0, "Sample Grocer", -3000)], received=MONDAY)
    opened: TestClient = client(MONDAY, Chat(engine, memory, model))
    return opened


def events(reply: Any) -> list[dict[str, Any]]:
    assert reply.status_code == 200, reply.text
    assert reply.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[6:]) for line in reply.text.splitlines() if line.startswith("data: ")]


def ask(app: TestClient, text: str | None = "What did I spend?") -> list[dict[str, Any]]:
    return events(app.post("/api/threads/setup/messages", json={"text": text}))


def items(app: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = app.get("/api/threads/setup").json()["items"]
    return found


def test_an_answer_is_streamed_and_saved(app: TestClient, model: ScriptedChat) -> None:
    model.script += LOOKED_UP
    sent = ask(app)
    assert sent[0] == {"type": "status", "text": "Adding up your spending"}
    tokens = [e for e in sent if e["type"] == "token"]
    assert "".join(e["text"] for e in tokens) == ANSWER and len(tokens) > 3
    done = sent[-1]
    assert (done["type"], done["text"], done["outcome"]) == ("done", ANSWER, "answered")
    question, answer = items(app)
    assert question["content"] == {"kind": "question", "text": "What did I spend?"}
    assert answer["id"] == done["id"] and answer["as_of"] == "2026-03-02"
    assert answer["content"]["steps"] == done["steps"]
    assert (
        done["steps"][0]["words"]
        == "Your spending, 2 March 2026: $42.50. Budgie's data starts on 2 March 2026."
    )
    assert answer["content"]["usage"] == {"input_tokens": 200, "output_tokens": 20}


def test_a_failed_answer_keeps_the_question_to_try_again(
    app: TestClient, model: ScriptedChat
) -> None:
    model.script += [Reply(text="You", error=ModelTimeoutError("slow")), *LOOKED_UP]
    assert ask(app)[-1]["outcome"] == "failed"
    assert ask(app, None)[-1]["outcome"] == "answered"
    assert [(i["content"]["kind"], i["content"].get("outcome")) for i in items(app)] == [
        ("question", None),
        ("answer", "failed"),
        ("answer", "answered"),
    ]
    nothing = app.post("/api/threads/setup/messages", json={"text": None})
    assert nothing.status_code == 409


def test_a_mistake_in_the_code_ends_the_stream_with_an_error_and_keeps_the_question(
    app: TestClient,
    model: ScriptedChat,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise ZeroDivisionError(args)

    model.script += [Reply(calls=(SPENDING,)), *LOOKED_UP]
    with monkeypatch.context() as patch:
        patch.setattr(lookups, "spending", broken)
        sent = ask(app)
    assert sent[-1] == {"type": "error", "message": "Something went wrong. Your question is saved."}
    assert "ZeroDivisionError" in caplog.text and str(MONDAY.year) not in caplog.text
    assert len(items(app)) == 1
    assert ask(app, None)[-1]["outcome"] == "answered"


def test_a_question_with_an_account_number_is_saved_without_it(
    app: TestClient, model: ScriptedChat
) -> None:
    model.script += [Reply(text="I cannot see accounts.")]
    ask(app, "Is 123-456 1234 5678 mine?")
    assert items(app)[0]["content"]["text"] == "Is [number hidden] mine?"


@pytest.mark.parametrize(
    ("key", "body", "status"),
    [
        ("setup", {"text": "  "}, 422),
        ("setup", {"text": "x" * 2001}, 422),
        ("setup", {"text": None}, 409),
        ("2026-02-02", {"text": "Hello"}, 404),
        ("yesterday", {"text": "Hello"}, 404),
    ],
)
def test_a_question_that_cannot_be_taken_is_refused_before_anything_is_saved(
    app: TestClient, model: ScriptedChat, key: str, body: dict[str, Any], status: int
) -> None:
    reply = app.post(f"/api/threads/{key}/messages", json=body)
    assert reply.status_code == status and reply.json()["detail"]
    assert items(app) == [] and model.requests == []
    model.script += LOOKED_UP
    assert ask(app)[-1]["type"] == "done"  # The thread is free.


def test_without_a_key_for_claude_only_the_chat_is_off(client: Any) -> None:
    app = client(MONDAY)
    assert app.get("/api/threads/setup").json()["can_ask"] is False
    reply = app.post("/api/threads/setup/messages", json={"text": "Hello"})
    assert reply.status_code == 503 and "Anthropic key" in reply.json()["detail"]


@pytest.fixture
def address(
    engine: Engine, account_id: int, upload: Any, memory: Any, model: ScriptedChat, tmp_path: Path
) -> Iterator[str]:
    """A real server, because the test client cannot hang up part-way."""
    upload([(0, "Sample Cafe", -4250)], received=MONDAY)
    app = api.create_app(engine, lambda: MONDAY, tmp_path, chat=Chat(engine, memory, model))
    app.dependency_overrides[api.current_account] = lambda: account_id
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}/api/threads/setup"
    server.should_exit = True
    thread.join(5)


def test_one_question_at_a_time_and_a_closed_connection_frees_the_thread(
    address: str, model: ScriptedChat, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting, go = threading.Event(), threading.Event()
    real = lookups.spending

    def slow(*args: Any, **kwargs: Any) -> Any:
        waiting.set()
        assert go.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(lookups, "spending", slow)
    model.script += [*LOOKED_UP, *LOOKED_UP]
    with httpx.Client(timeout=10) as browser:
        with browser.stream(
            "POST", f"{address}/messages", json={"text": "What did I spend?"}
        ) as reply:
            next(reply.iter_lines())
            assert waiting.wait(10)
            second = browser.post(f"{address}/messages", json={"text": "And now?"})
            assert second.status_code == 409 and "last question" in second.json()["detail"]
        # The browser has gone, and the answer with it.
        go.set()
        asked = len(browser.get(address).json()["items"])
        assert asked == 1
        until = time.monotonic() + 5
        again = browser.post(f"{address}/messages", json={"text": None})
        while again.status_code == 409 and time.monotonic() < until:
            time.sleep(0.05)
            again = browser.post(f"{address}/messages", json={"text": None})
        assert '"outcome":"answered"' in again.text.replace(" ", "")
        kinds = [i["content"]["kind"] for i in browser.get(address).json()["items"]]
        assert kinds == ["question", "answer"]
