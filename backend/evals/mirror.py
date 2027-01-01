"""The categorisation dataset and its runs, as LangSmith holds them (decision 136)."""

from pathlib import Path

from langsmith import Client

from .dataset import Dataset
from .measure import Report, split_digest
from .report import TRIALS, CaseResult
from .shared import upload
from .shared.upload import MirrorError, connect

__all__ = ["MirrorError", "connect", "experiment", "sync", "verify"]

NAME = "categorisation"


def _rows(data: Dataset) -> list[upload.Row]:
    version = data.version
    return [
        upload.Row(
            case_id=e.id,
            split=split,
            inputs={
                "description": e.event.description,
                "posted_date": e.event.posted_date.isoformat(),
                "amount_cents": e.event.amount_cents,
            },
            outputs={
                "categories": list(e.accepted_categories),
                "types": list(e.accepted_types),
                "brand": e.event.brand,
                "instruction": e.instruction,
            },
            metadata={
                "case_id": e.id,
                "persona": e.persona,
                "purpose": e.purpose,
                "difficulty": e.difficulty,
                "dataset": version,
            },
        )
        for split, examples in (("development", data.development), ("held-out", data.held_out))
        for e in examples
    ]


def verify(client: Client, data: Dataset) -> None:
    upload.verify(client, NAME, _rows(data))


def sync(client: Client, data: Dataset) -> None:
    upload.sync(client, NAME, _rows(data))


def experiment(client: Client, data: Dataset, report: Report, directory: Path) -> str:
    """Attach the locally scored trials without invoking the model a second time."""
    version = report.versions
    examples = data.development if report.split == "development" else data.held_out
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
    upload.experiment(
        client,
        NAME,
        _rows(data),
        [
            upload.Result(
                case_id=row.case_id,
                outputs=row.outcome.model_dump(mode="json"),
                scores=row.scores.model_dump(exclude_none=True),
                metadata={"trial": row.trial, "call": row.call, "case_id": row.case_id},
            )
            for row in rows
        ],
        name=name,
        metadata={
            **version.model_dump(mode="json"),
            "dataset_splits": [report.split],
            "split_digest": report.split_digest,
            "model": version.job.model,
        },
        examples=len(examples),
        trials=TRIALS,
    )
    return name
