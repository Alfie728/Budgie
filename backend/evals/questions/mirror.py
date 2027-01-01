"""The questions as a LangSmith dataset, and a run as an experiment (decision 136)."""

from collections.abc import Sequence

from langsmith import Client

from ..shared import upload
from .cases import CASES, VERSION
from .report import Report, Row

NAME = "questions"
# The held-out questions come in Milestone 8 (decision 157).
SPLIT = "development"


def _rows() -> list[upload.Row]:
    return [
        upload.Row(
            case_id=case.id,
            split=SPLIT,
            inputs={
                "question": case.text,
                "earlier": list(case.earlier),
                "persona": case.persona,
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


def _scores(row: Row) -> dict[str, bool]:
    """A judge that gave no verdict leaves no score."""
    scores = {"passed": row.scores.passed}
    if row.opinion and row.opinion.direct is not None:
        scores["direct"] = row.opinion.direct
    return scores


def experiment(client: Client, report: Report, rows: Sequence[Row], run: str) -> str:
    """`run` is the name of its folder. Trials were scored here, so no model is called again."""
    version = report.versions
    name = (
        f"{NAME}-{version.cases[:12]}-{SPLIT}-{version.instructions[:12]}-"
        f"{version.job.model}-{version.job.effort}-{run[:12]}"
    )
    results = [
        upload.Result(
            case_id=row.case_id,
            outputs={"answer": row.ran.text, "steps": [step.words for step in row.ran.steps]},
            scores=_scores(row),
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
        metadata={
            **version.model_dump(mode="json"),
            "dataset_splits": [SPLIT],
            "model": version.job.model,
        },
        examples=len(CASES),
        trials=len(report.trials),
    )
    return name
