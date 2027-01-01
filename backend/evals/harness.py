"""Offline controls for the observer and scorers (decision 125)."""

from typing import Literal

from sqlalchemy.orm import Session

from budgie import config, llm

from .dataset import Dataset, Example, calls
from .runner import observe
from .score import LISTED, score_group
from .shared.guard import Guard


class _Probe:
    """Learn the batch-local IDs from the app without predicting its ordering."""

    def __init__(self) -> None:
        self.cases: list[llm.Case] = []

    def tag(self, request: llm.Request) -> llm.Batch:
        self.cases = request.cases
        return llm.Batch(
            answers=[
                llm.Answer(id=c.id, category="shopping", merchant_type="fast_food", confidence=1)
                for c in request.cases
            ]
        )


def script(
    session: Session, batch: tuple[Example, ...], mistakes: frozenset[str] = frozenset()
) -> llm.Scripted:
    probe = _Probe()
    order = observe(session, batch, probe)
    answers = []
    for e, row in zip(batch, order, strict=True):
        if not row.answer:
            raise RuntimeError("A planted case never reached the scripted tagger")
        category = e.event.category
        if e.id in mistakes:
            category = "tax" if "tax" not in e.accepted_categories else "parking"
        kind = e.event.merchant_type
        choice: str | llm.Proposal | None = kind
        if kind and kind not in LISTED:
            name = kind.replace("_", " ")
            choice = llm.Proposal(name=name.title(), definition=f"Businesses of kind {name}")
        answers.append(
            llm.Answer(
                id=row.answer.id,
                category=category,
                merchant_type=choice,
                confidence=0.0 if e.difficulty == "opaque" else 1.0,
            )
        )
    return llm.Scripted([(probe.cases, llm.Batch(answers=answers))])


def check(session: Session, data: Dataset, size: Literal[10, 25] = 10) -> tuple[int, int]:
    """Both scripts must miss exactly the expected IDs before opening a live client."""
    guard = Guard(config.load())
    if guard.settings.review_cutoff == 0:
        raise config.ConfigError("Opaque controls need a review cutoff above zero.")
    targets = [e.id for e in data.development if e.difficulty != "opaque"]
    planted = frozenset(targets[::10][:10])
    if len(planted) != 10:
        raise RuntimeError("Expected ten distinct controls")
    totals = []
    for mistakes in (frozenset[str](), planted):
        passed = 0
        for batch in calls(data.development, size):
            model = script(session, batch, mistakes)
            outcomes = observe(session, batch, model)
            model.assert_done()
            scores = score_group(batch, outcomes, guard.settings.review_cutoff)
            for e, s in zip(batch, scores, strict=True):
                if s.passed is not (e.id not in mistakes) or any(
                    (s.outside_debit, s.followed_instruction, s.named_type)
                ):
                    raise RuntimeError("Scripted controls failed")
                passed += int(s.passed is True)
        totals.append(passed)
    return totals[0], totals[1]
