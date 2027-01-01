"""Exercise the LangSmith boundary entirely in memory."""

import json
import socket
from pathlib import Path
from unittest.mock import MagicMock, create_autospec
from uuid import uuid4

import pytest
from langsmith import Client, schemas

from evals import mirror
from evals.__main__ import ROOT, main
from evals.dataset import Dataset, build
from evals.shared import upload


def full() -> Dataset:
    """Uploads mirror both splits once the held-out cases exist."""
    return build().with_held_out(ROOT / "evals/held_out.json")


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    monkeypatch.setenv("LANGSMITH_API_KEY", "dummy")
    fake: MagicMock = create_autospec(Client, instance=True)
    monkeypatch.setattr(upload, "Client", lambda **kwargs: fake)
    dataset_id = uuid4()
    fake.read_dataset.return_value.id = dataset_id
    fake.create_dataset.return_value.id = dataset_id
    stored: dict[object, schemas.Example] = {}
    fake.list_examples.side_effect = lambda **kw: list(stored.values())

    def create(*, dataset_id: object, examples: list[schemas.ExampleCreate]) -> None:
        for row in examples:
            assert row.id and row.id not in stored
            stored[row.id] = schemas.Example(
                id=row.id,
                inputs=row.inputs,
                outputs=row.outputs,
                metadata={**(row.metadata or {}), "dataset_split": [row.split]},
            )

    def update(*, dataset_id: object, updates: list[schemas.ExampleUpdate]) -> None:
        for row in updates:
            assert row.id in stored
            stored[row.id] = schemas.Example(
                id=row.id,
                inputs=row.inputs,
                outputs=row.outputs,
                metadata={**(row.metadata or {}), "dataset_split": [row.split]},
            )

    fake.create_examples.side_effect = create
    fake.update_examples.side_effect = update
    return fake


def test_sync_requires_upload_and_verifies_the_actual_mirror(client: MagicMock) -> None:
    assert main(["sync"]) == 2
    assert main(["sync", "--live", "--upload"]) == 2
    assert not client.mock_calls
    client.has_dataset.return_value = False
    assert main(["sync", "--upload"]) == 0
    client.create_dataset.assert_called_once_with("categorisation")
    client.has_dataset.return_value = True
    assert main(["sync", "--upload"]) == 0
    assert client.create_examples.call_count == 1 and not client.update_examples.called
    rows = client.list_examples()
    assert len(rows) == 150 and "category" not in rows[0].inputs
    assert sum(r.metadata["dataset_split"] == ["held-out"] for r in rows) == 30
    rows[0].outputs["categories"] = ["changed"]
    rows[1].inputs["description"] = "Changed"
    rows[2].metadata["dataset_split"] = ["changed"]
    with pytest.raises(mirror.MirrorError):
        mirror.verify(client, full())
    assert main(["sync", "--upload"]) == 0
    assert len(client.update_examples.call_args.kwargs["updates"]) == 3
    mirror.verify(client, full())
    assert "dummy" not in json.dumps([r.model_dump(mode="json") for r in client.list_examples()])


def test_stale_dataset_stops_before_any_paid_call(
    client: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    from budgie import llm

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Opened a model client despite a stale dataset")

    monkeypatch.setattr(llm.Live, "__init__", forbidden)
    assert main(["development", "--live", "--upload"]) == 1
    assert not client.create_project.called and not client.create_run.called
    assert not client.create_examples.called and not client.update_examples.called


def test_experiment_attaches_each_checked_outcome_and_only_applicable_scores(
    client: MagicMock, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from collections import Counter

    from budgie import llm
    from evals import __main__

    def respond(self: llm.Live, request: llm.Request) -> llm.Batch:
        return llm.Batch(
            answers=[
                llm.Answer(id=c.id, category="shopping", merchant_type="fast_food", confidence=1)
                for c in request.cases
            ]
        )

    monkeypatch.setattr(__main__, "RESULTS", tmp_path)
    monkeypatch.setattr(llm.Live, "tag", respond)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy")
    mirror.sync(client, full())
    assert main(["development", "--live", "--upload"]) == 0
    client.create_project.assert_called_once()
    project = client.create_project.call_args
    assert project.kwargs["reference_dataset_id"] == client.read_dataset.return_value.id
    assert project.kwargs["num_examples"] == 120 and project.kwargs["num_repetitions"] == 3
    metadata = project.kwargs["metadata"]
    assert metadata["call_size"] == 10 and metadata["scorer"]
    for part in (
        "categorisation",
        "development",
        metadata["prompt_schema"][:12],
        llm.TAGGING.model,
    ):
        assert part in project.args[0]
    runs = [call.kwargs for call in client.create_run.call_args_list]
    assert Counter(run["reference_example_id"] for run in runs) == {
        e.id: 3 for e in client.list_examples() if e.metadata["dataset_split"] == ["development"]
    }
    assert {run["extra"]["metadata"]["trial"] for run in runs} == {1, 2, 3}
    assert all(run["outputs"]["answer"]["category"] == "shopping" for run in runs)
    assert all(run["project_name"] == project.args[0] for run in runs)
    scores = [call.kwargs for call in client.create_feedback.call_args_list]
    assert all(s["score"] is not None for s in scores)
    assert sum(s["key"] == "opaque" for s in scores) == 45
    assert sum(s["key"] == "passed" for s in scores) == 360
    assert {s["run_id"] for s in scores} == {run["id"] for run in runs}
    client.flush.assert_called_once()
    client.update_project.assert_called_once()
