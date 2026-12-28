import json
import socket
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from langsmith import Client
from sqlalchemy.orm import Session

from budgie import categorise, config, ledger, llm


@pytest.fixture(autouse=True)
def offline_synthetic(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail closed even if the SDK changes its HTTP transport."""
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    monkeypatch.delenv("BUDGIE_DATABASE_URL_REAL", raising=False)

    def offline(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected network connection")

    monkeypatch.setattr(socket.socket, "connect", offline)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "https://example.invalid")


def test_command_local_by_default_and_live_requires_keys(
    database_url: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from budgie import cli

    monkeypatch.setenv("BUDGIE_DATABASE_URL_SYNTHETIC", database_url)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    path = tmp_path / "sensitive-name.csv"
    path.write_bytes(
        b'"Transaction Date","Description","Amount","Balance"\n'
        b'"01/12/2026","Private Example","-1","100"'
    )
    assert cli.main(["import", str(path)]) == 0
    assert "sensitive" not in capsys.readouterr().out
    assert cli.main(["categorise"]) == 0
    assert capsys.readouterr().out == "Pending: 1\nFailed batches: 0\n"
    assert cli.main(["categorise", "--live"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
    monkeypatch.setenv("ANTHROPIC_API_KEY", "invented")
    assert cli.main(["categorise", "--live"]) == 2
    assert "LANGSMITH_API_KEY" in capsys.readouterr().err


def test_command_on_a_milestone_1_database_asks_for_the_migrations(
    empty_database_url: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    from alembic import command

    from budgie import cli, db

    engine = db.engine(empty_database_url)
    try:
        with engine.begin() as connection:
            command.upgrade(db._alembic_config(connection), "0001_ledger")
            connection.exec_driver_sql("INSERT INTO accounts (name) VALUES ('Everyday account')")
    finally:
        engine.dispose()
    monkeypatch.setenv("BUDGIE_DATABASE_URL_SYNTHETIC", empty_database_url)
    assert cli.main(["categorise"]) == 1
    assert "Run the migrations first" in capsys.readouterr().err


@pytest.mark.parametrize("stop", ["end_turn", "refusal", "max_tokens"])
def test_live_wire_payload_and_trace_offline(
    session: Session, account_id: int, monkeypatch: pytest.MonkeyPatch, stop: str
) -> None:
    settings = config.load(
        {
            "ANTHROPIC_API_KEY": "dummy",
            "LANGSMITH_API_KEY": "dummy",
            "BUDGIE_OWNER_NAME": "Taylor Example",
            "BUDGIE_OWNER_ADDRESS": "10 Mock Street",
        }
    )
    traces: list[dict[str, Any]] = []
    wire: list[dict[str, Any]] = []

    def send(transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        wire.append(json.loads(request.content))
        reply = {
            "answers": [
                {
                    "id": 1,
                    "category": "shopping",
                    "merchant_type": "fast_food",
                    "confidence": 0.5,
                }
            ]
        }
        return httpx.Response(
            200,
            json={
                "id": "test",
                "type": "message",
                "role": "assistant",
                "model": wire[0]["model"],
                "stop_reason": stop,
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": [{"type": "text", "text": json.dumps(reply)}],
            },
        )

    def trace(client: Client, **kwargs: Any) -> None:
        traces.append(kwargs)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", send)
    monkeypatch.setattr(Client, "create_run", trace)
    ledger.import_file(
        session,
        account_id,
        b'"Transaction Date","Description","Amount","Balance"\n'
        b'"02/12/2026","Transfer To Taylor Example NetBank dinner","-21","101"\n'
        b'"01/12/2026","Direct Debit 000001 Safe Shop","-12.34","122"',
    )
    result = categorise.run(session, account_id, llm.Live(settings))
    assert result.pending == (1 if stop == "end_turn" else 2)
    sent, withheld = result.rows
    assert (
        sent.sent
        and sent.failure
        == {"end_turn": None, "refusal": "refusal", "max_tokens": "truncated"}[stop]
    )
    assert not withheld.sent and withheld.failure is None and withheld.answer is None
    assert len(wire) == len(traces) == 1
    assert traces[0]["project_name"] == "budgie-synthetic"
    assert wire[0]["output_config"]["format"]["type"] == "json_schema"
    schema = json.dumps(wire[0]["output_config"]["format"]["schema"])
    assert '"minimum"' not in schema and '"maximum"' not in schema
    assert (
        llm.Batch.model_json_schema()["$defs"]["Answer"]["properties"]["confidence"]["type"]
        == "number"
    )
    assert wire[0]["output_config"]["effort"] == "low"
    assert wire[0]["max_tokens"] == 4096
    assert traces[0]["inputs"] == {"system": wire[0]["system"], "messages": wire[0]["messages"]}
    assert json.loads(wire[0]["messages"][0]["content"]) == [{"id": 1, "merchant": "Safe Shop"}]
    for payload in (wire, traces):
        content = json.dumps(payload, default=str)
        assert "Safe Shop" in content and "groceries" in content
        assert all(
            v not in content for v in ["Taylor", "dinner", "000001", "12.34", "/12/2026", "dummy"]
        )
    real = config.load(
        {
            "BUDGIE_PROFILE": "real",
            "BUDGIE_DATABASE_URL_REAL": "postgresql://example.invalid/unused",
            "ANTHROPIC_API_KEY": "dummy",
            "LANGSMITH_API_KEY": "dummy",
        }
    )
    assert llm.Live(real).project == "budgie-real"


def test_live_adapter_refuses_mismatched_profile_and_unchecked_requests(
    session: Session, account_id: int
) -> None:
    real = config.load(
        {
            "BUDGIE_PROFILE": "real",
            "BUDGIE_DATABASE_URL_REAL": "postgresql://example.invalid/unused",
            "ANTHROPIC_API_KEY": "dummy",
            "LANGSMITH_API_KEY": "dummy",
        }
    )
    with pytest.raises(ValueError):
        categorise.run(session, account_id, llm.Live(real))
    with pytest.raises(ValueError):
        llm.Live(real).tag(llm.Request(cases=[llm.Case(id=1, merchant="Unsafe 123456")], types=[]))


@pytest.mark.parametrize("envelope", ["plain", "thinking", "redacted_thinking"])
def test_synthetic_live_check_without_upload_needs_no_trace_key(
    monkeypatch: pytest.MonkeyPatch,
    envelope: str,
) -> None:
    def no_tracer(*args: object, **kwargs: object) -> None:
        pytest.fail("A local run must not open a trace client")

    def respond(transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        assert payload["output_config"]["format"]["type"] == "json_schema"
        content = [{"type": "text", "text": '{"answers":[]}'}]
        if envelope == "thinking":
            content.insert(0, {"type": envelope, "thinking": "", "signature": "fixture"})
        if envelope == "redacted_thinking":
            content.insert(0, {"type": envelope, "data": "fixture"})
        return httpx.Response(
            200,
            json={
                "id": "invented",
                "type": "message",
                "role": "assistant",
                "model": payload["model"],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": content,
            },
        )

    monkeypatch.setattr(Client, "__init__", no_tracer)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", respond)
    settings = config.load(
        {
            "ANTHROPIC_API_KEY": "dummy",
            "BUDGIE_OWNER_NAME": "Taylor Example",
            "BUDGIE_OWNER_ADDRESS": "10 Mock Street",
        }
    )
    request = llm.Request(cases=[llm.Case(id=1, merchant="Sample Shop")], types=[])
    assert llm.Live(settings, upload=False).tag(request) == llm.Batch(answers=[])


@pytest.mark.parametrize(
    "content",
    [
        [],
        [{"type": "thinking", "thinking": '{"answers":[]}'}],
        [{"type": "text", "text": "{}"}, {"type": "text", "text": '{"answers":[]}'}],
        [{"type": "tool_use"}, {"type": "text", "text": '{"answers":[]}'}],
        [{"type": "text", "text": 1}],
    ],
)
def test_structured_replies_require_one_unambiguous_text_block(content: object) -> None:
    with pytest.raises(llm.BatchFailure, match="invalid"):
        llm._answer_text(content)


def test_adapter_preserves_transport_timeout(
    session: Session, account_id: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    def timeout(transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timeout", request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", timeout)
    settings = config.load(
        {
            "ANTHROPIC_API_KEY": "dummy",
            "BUDGIE_OWNER_NAME": "Taylor Example",
            "BUDGIE_OWNER_ADDRESS": "10 Mock Street",
        }
    )
    ledger.import_file(
        session,
        account_id,
        b'"Transaction Date","Description","Amount","Balance"\n'
        b'"01/12/2026","Safe Shop","-12.34","122"',
    )
    result = categorise.run(session, account_id, llm.Live(settings, upload=False))
    assert result.rows[0].failure == "timeout"
