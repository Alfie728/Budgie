"""Live synthetic checks. Keep individual answers out of the report."""

from collections import defaultdict
from pathlib import Path
from typing import Literal

from sqlalchemy.orm import Session

from budgie import config, llm
from budgie.categorise.taxonomy_v1 import TYPES
from budgie.model import Model

from .dataset import Dataset, Example, calls
from .report import TRIALS, Coverage, Trial, coverage, grade, summarise
from .runner import TRANSPORT, observe
from .shared import trials as shared
from .shared.guard import Guard


class Versions(Model):
    dataset: str
    prompt_schema: str
    job: llm.Job
    implementation: str
    scorer: str
    call_size: Literal[10, 25]
    review_cutoff: float


def versions(data: Dataset, size: Literal[10, 25] = 10) -> Versions:
    types = [
        llm.MerchantType(slug=slug, name=name, definition=definition)
        for slug, name, definition in sorted(TYPES)
    ]
    folder = Path(__file__).parent
    return Versions(
        scorer=shared.files_digest(folder / name for name in ("score.py", "report.py")),
        call_size=size,
        review_cutoff=config.load().review_cutoff,
        dataset=data.version,
        prompt_schema=llm.request_digest(llm.Request(cases=[], types=types)),
        job=llm.TAGGING,
        implementation=shared.code_digest(),
    )


class ContractError(RuntimeError):
    """Identify the failing job without displaying model inputs or replies."""


def contract(session: Session, guard: Guard, data: Dataset, *, upload: bool) -> None:
    for job in (llm.TAGGING, llm.CHAT):
        model = llm.Live(guard.settings, upload=upload, job=job)
        (result,) = observe(session, data.development[:1], model)
        if not result.answer:
            reason = result.failure or "no checked answer"
            raise ContractError(f"Contract failed for {job.model} ({reason}).")
    print("Both structured jobs passed. Live refusal unverified.")


class Report(Model):
    split: Literal["development", "held-out"]
    versions: Versions
    split_digest: str
    complete: bool
    trials: list[Trial]
    golden_pass: bool | None
    forbidden_clear: bool
    coverage: Coverage | None
    sometimes: int
    saved_all: bool


def split_digest(examples: tuple[Example, ...]) -> str:
    return shared.cases_digest(examples)


def measure(
    session: Session,
    examples: tuple[Example, ...],
    model: llm.Tagger,
    version: Versions,
    *,
    split: Literal["development", "held-out"],
    directory: Path,
) -> Report:
    guard = Guard(config.load())
    if version.review_cutoff != guard.settings.review_cutoff:
        raise config.ConfigError("Review cutoff changed before measurement")
    batches = tuple(calls(examples, version.call_size))
    if not batches or (split == "held-out" and version.call_size != 10):
        raise ValueError("Invalid measurement layout")
    directory.mkdir(parents=True, exist_ok=True)
    trials = []
    passes: dict[str, list[bool]] = defaultdict(list)
    golden: list[bool] = []
    with (directory / "cases.jsonl").open("x") as stream:
        for trial in range(1, TRIALS + 1):
            rows = []
            for call, batch in enumerate(batches, 1):
                outcomes = observe(session, batch, model)
                group = grade(trial, call, batch, outcomes, version.review_cutoff)
                for r in group:
                    stream.write(r.model_dump_json() + "\n")
                    if r.scores.passed is not None:
                        passes[r.case_id].append(r.scores.passed)
                    if r.purpose == "golden":
                        golden.append(r.scores.passed is True)
                stream.flush()
                rows.extend(group)
            trials.append(summarise(rows))
    report = Report(
        split=split,
        versions=version,
        split_digest=split_digest(examples),
        complete=not any(TRANSPORT.intersection(t.failed_calls) for t in trials),
        trials=trials,
        coverage=coverage(trials),
        golden_pass=all(golden) if golden else None,
        forbidden_clear=not any(any(t.forbidden.values()) for t in trials),
        sometimes=len(shared.sometimes(passes)),
        saved_all=all(t.saved_all for t in trials),
    )
    with (directory / "report.json").open("x") as stream:
        stream.write(report.model_dump_json(indent=2) + "\n")
    return report


class Comparison(shared.Comparison):
    saved_all: bool


def compare(reference: Report, candidate: Report) -> Comparison:
    """Read the threshold from the earlier run, never from the candidate."""
    if (
        not reference.complete
        or not candidate.complete
        or reference.coverage is None
        or candidate.coverage is None
        or reference.split != candidate.split
        or reference.split_digest != candidate.split_digest
        or reference.versions.dataset != candidate.versions.dataset
        or reference.versions.scorer != candidate.versions.scorer
        or len(reference.trials) != TRIALS
        or len(candidate.trials) != TRIALS
    ):
        raise ValueError("Comparison needs complete trials on the same split and scorer")
    return Comparison(
        reference_floor=reference.coverage.floor,
        mean=candidate.coverage.mean,
        coverage_pass=candidate.coverage.mean >= reference.coverage.floor,
        golden_pass=candidate.golden_pass,
        forbidden_clear=candidate.forbidden_clear,
        saved_all=candidate.saved_all,
        sometimes=candidate.sometimes,
    )
