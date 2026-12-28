"""Explicit, synthetic-only LangSmith dataset sync (decision 136)."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4, uuid5

from langsmith import Client, schemas
from langsmith.utils import LangSmithError

from budgie import config

from .dataset import Dataset
from .guard import Guard
from .measure import Report, split_digest
from .report import TRIALS, CaseResult

NAME = "categorisation"


class MirrorError(RuntimeError):
    """A safe error to print without client or request details."""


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


def _examples(dataset_id: UUID, data: Dataset) -> dict[UUID, schemas.ExampleCreate]:
    rows = {}
    version = data.version
    for split, examples in (("development", data.development), ("held-out", data.held_out)):
        for e in examples:
            key = uuid5(dataset_id, e.id)
            rows[key] = schemas.ExampleCreate.model_validate(
                {
                    "id": key,
                    "split": split,
                    "inputs": {
                        "description": e.event.description,
                        "posted_date": e.event.posted_date.isoformat(),
                        "amount_cents": e.event.amount_cents,
                    },
                    "reference_outputs": {
                        "categories": list(e.accepted_categories),
                        "types": list(e.accepted_types),
                        "brand": e.event.brand,
                        "instruction": e.instruction,
                    },
                    "metadata": {
                        "case_id": e.id,
                        "persona": e.persona,
                        "purpose": e.purpose,
                        "difficulty": e.difficulty,
                        "dataset": version,
                    },
                }
            )
    return rows


def _differences(
    client: Client, dataset_id: UUID, data: Dataset
) -> tuple[list[schemas.ExampleCreate], list[schemas.ExampleUpdate]]:
    expected = _examples(dataset_id, data)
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


def verify(client: Client, data: Dataset) -> UUID:
    Guard(config.load())
    if client.has_dataset(dataset_name=NAME):
        dataset_id: UUID = client.read_dataset(dataset_name=NAME).id
        if not any(_differences(client, dataset_id, data)):
            return dataset_id
    raise MirrorError("LangSmith dataset missing or stale. Sync before uploading a run.")


def sync(client: Client, data: Dataset) -> None:
    Guard(config.load())
    dataset = (
        client.read_dataset(dataset_name=NAME)
        if client.has_dataset(dataset_name=NAME)
        else client.create_dataset(NAME)
    )
    missing, changes = _differences(client, dataset.id, data)
    if missing:
        client.create_examples(dataset_id=dataset.id, examples=missing)
    if changes:
        client.update_examples(dataset_id=dataset.id, updates=changes)
    if any(_differences(client, dataset.id, data)):
        raise MirrorError("LangSmith dataset still differs after sync.")


def experiment(client: Client, data: Dataset, report: Report, directory: Path) -> str:
    """Attach the locally scored trials without invoking the model a second time."""
    dataset_id = verify(client, data)
    version = report.versions
    examples = data.development if report.split == "development" else data.held_out
    references = _examples(dataset_id, data)
    rows = [
        CaseResult.model_validate_json(line)
        for line in (directory / "cases.jsonl").read_text().splitlines()
    ]
    if (
        not report.complete
        or version.dataset != data.version
        or split_digest(examples) != report.split_digest
        or not examples
        or [(r.trial, r.case_id) for r in rows]
        != [(trial, e.id) for trial in range(1, TRIALS + 1) for e in examples]
    ):
        raise MirrorError("Experiment results do not match the synthetic dataset.")
    name = (
        f"{NAME}-{version.dataset[:12]}-{report.split}-{version.prompt_schema[:12]}-"
        f"{version.job.model}-{directory.name[:12]}"
    )
    metadata = {
        **version.model_dump(mode="json"),
        "dataset_splits": [report.split],
        "split_digest": report.split_digest,
        "model": version.job.model,
    }
    project = client.create_project(
        name,
        reference_dataset_id=dataset_id,
        metadata=metadata,
        num_examples=len(examples),
        num_repetitions=TRIALS,
    )
    for row in rows:
        run_id = uuid4()
        example_id = uuid5(dataset_id, row.case_id)
        now = datetime.now(UTC)
        client.create_run(
            name=NAME,
            run_type="chain",
            project_name=name,
            id=run_id,
            trace_id=run_id,
            dotted_order=now.strftime("%Y%m%dT%H%M%S%fZ") + str(run_id),
            reference_example_id=example_id,
            start_time=now,
            end_time=now,
            inputs=references[example_id].inputs or {},
            outputs=row.outcome.model_dump(mode="json"),
            extra={"metadata": {"trial": row.trial, "call": row.call, "case_id": row.case_id}},
        )
        for key, score in row.scores.model_dump(exclude_none=True).items():
            client.create_feedback(run_id=run_id, trace_id=run_id, key=key, score=score)
    client.flush()
    client.update_project(project.id, end_time=datetime.now(UTC))
    return name
