"""Exercise opt-in commands with an in-memory provider and no network."""

import json
import socket
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from langsmith import Client

from budgie import llm
from evals import __main__, recordings
from evals.__main__ import main


@pytest.fixture
def wire(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected network connection or trace")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(Client, "create_run", forbidden)
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy")
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    calls: list[dict[str, Any]] = []

    def respond(transport: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body)
        cases = json.loads(body["messages"][0]["content"])
        answers = [
            dict(id=c["id"], category="shopping", merchant_type="fast_food", confidence=1.0)
            for c in cases
        ]
        return httpx.Response(
            200,
            json={
                "id": "fixture",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": [{"type": "text", "text": json.dumps({"answers": answers})}],
            },
        )

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", respond)
    return calls


@pytest.mark.parametrize("size", [10, 25])
def test_development_prints_aggregates_only(
    size: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    wire: list[dict[str, Any]],
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(__main__, "RESULTS", tmp_path)
    flags = ["--call-size", str(size)] if size == 25 else []
    assert main(["development", "--live", *flags]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["split"] == "development" and report["complete"]
    assert [trial["total"] for trial in report["trials"]] == [120] * 3
    assert report["versions"]["call_size"] == size
    assert [len(json.loads(c["messages"][0]["content"])) for c in wire] == (
        [10] * 36 if size == 10 else [25, 15] * 9
    )
    assert all(not trial["failed_calls"] for trial in report["trials"])
    assert "case_id" not in json.dumps(report) and "outcome" not in json.dumps(report)
    (directory,) = tmp_path.iterdir()
    assert json.loads((directory / "report.json").read_bytes()) == report
    assert len((directory / "cases.jsonl").read_text().splitlines()) == 360


def test_failed_controls_stop_before_any_model_client(
    monkeypatch: pytest.MonkeyPatch, wire: list[dict[str, Any]]
) -> None:
    def fail(*args: object) -> None:
        raise RuntimeError("Broken harness")

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Opened client before controls passed")

    monkeypatch.setattr(__main__, "check", fail)
    monkeypatch.setattr(llm.Live, "__init__", forbidden)
    assert main(["contract", "--live"]) == 1
    assert not wire


def test_contract_checks_both_jobs_without_upload(
    wire: list[dict[str, Any]], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["contract", "--live"]) == 0
    assert len(wire) == 2
    for call, job in zip(wire, (llm.TAGGING, llm.CHAT), strict=True):
        assert call["model"] == job.model
        assert call["output_config"]["format"]["type"] == "json_schema"
        assert call["output_config"]["effort"] == job.effort
        assert call["max_tokens"] == job.max_tokens
    assert "refusal unverified" in capsys.readouterr().out


def test_explicit_recording_stores_only_safe_development_responses(
    wire: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(recordings, "DIRECTORY", tmp_path)
    assert main(["record", "--live"]) == 0
    assert len(wire) == 4
    body = (tmp_path / recordings.FILENAME).read_text()
    assert not any(name in body for name in ("dummy", "headers", "messages", "system", "usage"))
    archive = recordings.Archive.model_validate_json(body)
    assert archive.source == "live-development"
    assert sum(len(r.case_ids) for r in archive.batches) == 40


def test_frozen_inputs_and_one_attempt_per_workspace(tmp_path: Path) -> None:
    from evals.baseline import Baseline, BaselineError
    from evals.dataset import build
    from evals.measure import versions

    version = versions(build())
    state = Baseline(tmp_path)
    with pytest.raises(BaselineError):
        state.reserve(version)
    state.freeze(version)
    for key in (
        "prompt_schema",
        "dataset",
        "implementation",
        "job",
        "scorer",
        "call_size",
        "review_cutoff",
    ):
        changed = version.model_copy(update={key: llm.CHAT if key == "job" else "changed"})
        with pytest.raises(BaselineError):
            state.reserve(changed)
    state.reserve(version)
    with pytest.raises(BaselineError):
        state.reserve(version)
    with pytest.raises(BaselineError):
        state.freeze(version)


def test_contract_identifies_failed_job_without_printing_the_reply(
    wire: list[dict[str, Any]], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def invalid(self: llm.Live, request: llm.Request) -> llm.Batch:
        raise llm.BatchFailure("invalid")

    monkeypatch.setattr(llm.Live, "tag", invalid)
    assert main(["contract", "--live"]) == 1
    error = capsys.readouterr().err
    assert llm.TAGGING.model in error and "invalid" in error
    assert "dummy" not in error and "Sample Diner" not in error
