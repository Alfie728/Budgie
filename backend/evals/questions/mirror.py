"""The questions as a LangSmith dataset, and a run as an experiment (decision 136)."""

from collections.abc import Sequence
from uuid import uuid4

from langsmith import Client

from ..shared import upload
from .cases import CASES, VERSION
from .report import Report, Row

NAME = "questions"


def _rows() -> list[upload.Row]:
    return [
        upload.Row(
            case_id=case.id,
            split="development",
            inputs={
                "question": case.text,
                "earlier": list(case.earlier),
                "person": case.person,
                "thread": case.thread,
            },
            outputs={"answer": case.answer, "any_figure": list(case.figures)},
            metadata={
                "case_id": case.id,
                "purpose": case.purpose,
                "about": case.about,
                "dataset": VERSION,
            },
        )
        for case in CASES
    ]


def sync(client: Client) -> None:
    upload.sync(client, NAME, _rows())


def verify(client: Client) -> None:
    upload.verify(client, NAME, _rows())


def experiment(client: Client, report: Report, rows: Sequence[Row]) -> str:
    name = f"{NAME}-{report.versions.job.effort}-{uuid4().hex[:8]}"
    results = [
        upload.Result(
            case_id=row.case_id,
            outputs={"answer": row.ran.text, "steps": [step.words for step in row.ran.steps]},
            scores={"passed": row.scores.passed}
            | ({"direct": row.opinion.direct} if row.opinion else {}),
            metadata={"trial": row.trial, "missed": row.scores.missed()},
        )
        for row in rows
    ]
    upload.experiment(
        client,
        NAME,
        _rows(),
        results,
        name=name,
        metadata=report.versions.model_dump(mode="json"),
        examples=len(CASES),
        trials=len(report.trials),
    )
    return name
