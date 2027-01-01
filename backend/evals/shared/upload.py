"""Mirror a synthetic dataset to LangSmith, and add a run to it (decision 136)."""

from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4, uuid5

from langsmith import Client, schemas
from langsmith.utils import LangSmithError

from budgie import config
from budgie.model import Model

from ..guard import Guard


class MirrorError(RuntimeError):
    """A safe error to print without client or request details."""


class Row(Model):
    """One case, as LangSmith holds it."""

    case_id: str
    split: str
    inputs: dict[str, Any]
    outputs: dict[str, Any]
    metadata: dict[str, Any]


class Result(Model):
    """One case in one trial, already scored here."""

    case_id: str
    outputs: dict[str, Any]
    scores: dict[str, Any]
    metadata: dict[str, Any]


@contextmanager
def connect() -> Iterator[Client]:
    guard = Guard(config.load())
    key = guard.settings.langsmith_key
    if not key:
        raise config.ConfigError("Upload requires LANGSMITH_API_KEY.")
    try:
        client = Client(api_key=key.get_secret_value())
        try:
            yield client
        finally:
            client.close()
    except LangSmithError:
        raise MirrorError("LangSmith request failed. Check the synthetic project.") from None


def _examples(dataset_id: UUID, rows: Sequence[Row]) -> dict[UUID, schemas.ExampleCreate]:
    return {
        (key := uuid5(dataset_id, row.case_id)): schemas.ExampleCreate.model_validate(
            {
                "id": key,
                "split": row.split,
                "inputs": row.inputs,
                "reference_outputs": row.outputs,
                "metadata": row.metadata,
            }
        )
        for row in rows
    }


def _differences(
    client: Client, dataset_id: UUID, rows: Sequence[Row]
) -> tuple[list[schemas.ExampleCreate], list[schemas.ExampleUpdate]]:
    expected = _examples(dataset_id, rows)
    changes = []
    for row in client.list_examples(dataset_id=dataset_id):
        local = expected.pop(row.id, None)
        if local is None:
            raise MirrorError("Unexpected LangSmith examples. Check the dataset before syncing.")
        if (
            row.inputs != local.inputs
            or row.outputs != local.reference_outputs
            or row.metadata != {**(local.metadata or {}), "dataset_split": [local.split]}
        ):
            changes.append(
                schemas.ExampleUpdate.model_validate(
                    {
                        "id": row.id,
                        "inputs": local.inputs,
                        "outputs": local.reference_outputs,
                        "metadata": local.metadata,
                        "split": local.split,
                    }
                )
            )
    return list(expected.values()), changes


def verify(client: Client, name: str, rows: Sequence[Row]) -> UUID:
    Guard(config.load())
    if client.has_dataset(dataset_name=name):
        dataset_id: UUID = client.read_dataset(dataset_name=name).id
        if not any(_differences(client, dataset_id, rows)):
            return dataset_id
    raise MirrorError("LangSmith dataset missing or stale. Sync before uploading a run.")


def sync(client: Client, name: str, rows: Sequence[Row]) -> None:
    Guard(config.load())
    dataset = (
        client.read_dataset(dataset_name=name)
        if client.has_dataset(dataset_name=name)
        else client.create_dataset(name)
    )
    missing, changes = _differences(client, dataset.id, rows)
    if missing:
        client.create_examples(dataset_id=dataset.id, examples=missing)
    if changes:
        client.update_examples(dataset_id=dataset.id, updates=changes)
    if any(_differences(client, dataset.id, rows)):
        raise MirrorError("LangSmith dataset still differs after sync.")


def experiment(
    client: Client,
    dataset: str,
    rows: Sequence[Row],
    results: Sequence[Result],
    *,
    name: str,
    metadata: Mapping[str, Any],
    examples: int,
    trials: int,
) -> None:
    """Attach trials that were scored here, without calling the model a second time."""
    dataset_id = verify(client, dataset, rows)
    inputs = {row.case_id: row.inputs for row in rows}
    project = client.create_project(
        name,
        reference_dataset_id=dataset_id,
        metadata=dict(metadata),
        num_examples=examples,
        num_repetitions=trials,
    )
    for result in results:
        run_id = uuid4()
        now = datetime.now(UTC)
        client.create_run(
            name=dataset,
            run_type="chain",
            project_name=name,
            id=run_id,
            trace_id=run_id,
            dotted_order=now.strftime("%Y%m%dT%H%M%S%fZ") + str(run_id),
            reference_example_id=uuid5(dataset_id, result.case_id),
            start_time=now,
            end_time=now,
            inputs=inputs[result.case_id],
            outputs=result.outputs,
            extra={"metadata": result.metadata},
        )
        for key, score in result.scores.items():
            client.create_feedback(run_id=run_id, trace_id=run_id, key=key, score=score)
    client.flush()
    client.update_project(project.id, end_time=datetime.now(UTC))
