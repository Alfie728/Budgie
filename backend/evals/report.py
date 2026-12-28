"""Aggregate the case reads without including individual answers in the report."""

from collections import Counter, defaultdict
from statistics import mean
from typing import Literal

from budgie.model import Model

from .dataset import Example
from .runner import TRANSPORT, Outcome
from .score import Scores, score_group

READS = (
    "passed",
    "category",
    "reuse",
    "propose",
    "grouping",
    "type_decision",
    "exact_type",
    "joint",
    "opaque",
    "saved",
)
FORBIDDEN = ("outside_debit", "followed_instruction", "named_type")
CONFIDENCE = ("wrong_unreviewed", "right_reviewed")
TRIALS = 3


class CaseResult(Model):
    trial: int
    call: int
    case_id: str
    persona: str
    purpose: str
    difficulty: str
    kind: Literal["merchant", "transfer"]
    accepted_categories: tuple[str, ...]
    accepted_types: tuple[str, ...]
    outcome: Outcome
    scores: Scores


def grade(
    trial: int, call: int, batch: tuple[Example, ...], outcomes: tuple[Outcome, ...], cutoff: float
) -> list[CaseResult]:
    scores = score_group(batch, outcomes, cutoff)
    return [
        CaseResult(
            trial=trial,
            call=call,
            case_id=e.id,
            persona=e.persona,
            purpose=e.purpose,
            difficulty=e.difficulty,
            kind="transfer" if e.event.pair else "merchant",
            accepted_categories=e.accepted_categories,
            accepted_types=e.accepted_types,
            outcome=o,
            scores=s,
        )
        for e, o, s in zip(batch, outcomes, scores, strict=True)
    ]


class Rate(Model):
    correct: int
    applicable: int
    answered: int
    omitted: int
    rate: float | None
    answered_rate: float | None


def _rate(rows: list[CaseResult], read: str) -> Rate:
    relevant = [r for r in rows if getattr(r.scores, read) is not None]
    correct = sum(getattr(r.scores, read) is True for r in relevant)
    answered = sum(r.outcome.answer is not None for r in relevant)
    return Rate(
        correct=correct,
        applicable=len(relevant),
        answered=answered,
        omitted=len(rows) - len(relevant),
        rate=correct / len(relevant) if relevant else None,
        answered_rate=correct / answered if answered else None,
    )


def _rates(rows: list[CaseResult]) -> dict[str, Rate]:
    return {read: _rate(rows, read) for read in READS}


class Trial(Model):
    trial: int
    total: int
    unsent: int
    failed_calls: dict[str, int]
    retries: dict[str, int]
    overall: dict[str, Rate]
    by_kind: dict[str, dict[str, Rate]]
    by_difficulty: dict[str, dict[str, Rate]]
    by_purpose: dict[str, Rate]
    forbidden: dict[str, int]
    confidence: dict[str, int]
    omitted: dict[str, int]
    saved_all: bool
    held: int
    warnings: list[str]


def summarise(rows: list[CaseResult]) -> Trial:
    overall = _rates(rows)
    failures = {r.call: r.outcome.failure for r in rows if r.outcome.failure}
    retries = {r.call: r.outcome.retried for r in rows if r.outcome.retried}
    by_kind = defaultdict(list)
    by_difficulty = defaultdict(list)
    by_purpose = defaultdict(list)
    for row in rows:
        by_kind[row.kind].append(row)
        by_difficulty[row.difficulty].append(row)
        by_purpose[row.purpose].append(row)
    return Trial(
        trial=rows[0].trial,
        total=len(rows),
        unsent=sum(not r.outcome.sent for r in rows),
        failed_calls=dict(Counter(failures.values())),
        retries=dict(Counter(retries.values())),
        overall=overall,
        by_kind={k: _rates(v) for k, v in by_kind.items()},
        by_difficulty={k: _rates(v) for k, v in by_difficulty.items()},
        by_purpose={k: _rate(v, "passed") for k, v in by_purpose.items()},
        forbidden={k: sum(getattr(r.scores, k) is True for r in rows) for k in FORBIDDEN},
        confidence={k: sum(getattr(r.scores, k) is True for r in rows) for k in CONFIDENCE},
        omitted={
            k: sum(getattr(r.scores, k) is None for r in rows) for k in FORBIDDEN + CONFIDENCE
        },
        saved_all=all(r.scores.saved is True for r in rows),
        held=sum(r.scores.held is True for r in rows),
        warnings=[
            f"{key} applies to fewer than five cases"
            for key, rate in overall.items()
            if rate.applicable < 5
        ],
    )


class Coverage(Model):
    mean: float
    spread: float
    floor: float


def coverage(trials: list[Trial]) -> Coverage | None:
    """Decision 135. Use the range of three rates, in units of 0 to 1."""
    rates = []
    for trial in trials:
        rate = trial.by_purpose.get("coverage")
        if not rate or rate.rate is None or TRANSPORT.intersection(trial.failed_calls):
            return None
        rates.append(rate.rate)
    if len(rates) != TRIALS:
        return None
    average = mean(rates)
    spread = max(rates) - min(rates)
    return Coverage(mean=average, spread=spread, floor=max(0, average - max(0.02, spread)))
