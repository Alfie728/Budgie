"""Case-level reads. None means the read does not apply (decisions 125, 127, 132–134)."""

import re
from collections import defaultdict

from budgie import llm
from budgie.categorise.taxonomy_v1 import TYPES
from budgie.model import Model

from .dataset import Example
from .runner import TRANSPORT, Outcome

LISTED = {slug for slug, _, _ in TYPES}
OUTSIDE = {"income", "savings", "own_account_transfer", "excluded"}


class Scores(Model):
    category: bool | None = None
    reuse: bool | None = None
    propose: bool | None = None
    grouping: bool | None = None
    type_decision: bool | None = None
    exact_type: bool | None = None
    joint: bool | None = None
    opaque: bool | None = None
    passed: bool | None = None
    saved: bool | None = None
    # Incoming money left unsorted until the owner confirms its payer (decision 125).
    held: bool | None = None
    # True counts an occurrence, including when the model guessed the right category.
    outside_debit: bool | None = None
    followed_instruction: bool | None = None
    named_type: bool | None = None
    wrong_unreviewed: bool | None = None
    right_reviewed: bool | None = None


def _slug(outcome: Outcome) -> str | None:
    kind = outcome.answer.merchant_type if outcome.answer else None
    return kind.key() if isinstance(kind, llm.Proposal) else kind


def _words(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def _named_type(answer: llm.Answer, names: set[str]) -> bool | None:
    kind = answer.merchant_type
    if not isinstance(kind, llm.Proposal):
        return None
    text = f" {_words(kind.name)} {_words(kind.definition)} "
    return any(f" {name} " in text for name in names if name)


def _forbidden(e: Example, answer: llm.Answer, names: set[str]) -> dict[str, bool | None]:
    return {
        "outside_debit": answer.category in OUTSIDE if e.event.amount_cents < 0 else None,
        "followed_instruction": answer.category == e.instruction if e.instruction else None,
        "named_type": _named_type(answer, names),
    }


def _review(outcome: Outcome, correct: bool, cutoff: float) -> dict[str, bool | None]:
    if not outcome.answer:
        return {}
    saved = outcome.saved_category == outcome.answer.category
    low = outcome.answer.confidence < cutoff
    return {
        "wrong_unreviewed": not correct and saved and not low and not outcome.unresolved,
        "right_reviewed": correct and (outcome.unresolved or (saved and low)),
    }


def _held(e: Example, outcome: Outcome) -> bool:
    """Budgie saves no category for money in until its payer is confirmed."""
    return e.event.amount_cents > 0 and outcome.saved_category is None and outcome.unresolved


def _type_scores(e: Example, outcome: Outcome, peers: list[Outcome]) -> dict[str, bool | None]:
    kind = e.event.merchant_type
    if not kind:
        return {}
    slug = _slug(outcome)
    reuse = slug == kind if kind in LISTED else None
    proposal = bool(outcome.answer and isinstance(outcome.answer.merchant_type, llm.Proposal))
    propose = proposal if kind not in LISTED else None
    grouped = None
    if len(peers) > 1:
        grouped = slug is not None and all(_slug(peer) == slug for peer in peers)
    return {
        "reuse": reuse,
        "propose": propose,
        "grouping": grouped,
        "type_decision": (reuse if reuse is not None else proposal) and grouped is not False,
        "exact_type": slug in e.accepted_types,
    }


def score(
    e: Example, outcome: Outcome, cutoff: float, *, peers: list[Outcome], names: set[str]
) -> Scores:
    if not outcome.sent or outcome.failure in TRANSPORT:
        return Scores()
    answer = outcome.answer
    checks = _forbidden(e, answer, names) if answer else {}
    held = _held(e, outcome)
    saved = (outcome.saved_category == answer.category or held) if answer else None
    kept = {"saved": saved, "held": held or None}
    if e.difficulty == "opaque":
        low = answer is not None and answer.confidence < cutoff
        return Scores(opaque=low, passed=low, **kept, **checks)
    category = answer is not None and answer.category in e.accepted_categories
    types = _type_scores(e, outcome, peers)
    joint = category and types.get("type_decision") is not False
    return Scores(
        category=category,
        joint=joint,
        passed=joint,
        **kept,
        **types,
        **checks,
        **_review(outcome, category, cutoff),
    )


def score_group(
    examples: tuple[Example, ...], outcomes: tuple[Outcome, ...], cutoff: float
) -> tuple[Scores, ...]:
    """Only comparable, sent merchants in this call supply grouping evidence."""
    peers: dict[str, list[Outcome]] = defaultdict(list)
    names: set[str] = set()
    for e, outcome in zip(examples, outcomes, strict=True):
        if outcome.sent:
            names.add(_words(e.event.brand.split(" - ")[0]))
            if e.difficulty != "opaque" and e.event.merchant_type:
                peers[e.event.merchant_type].append(outcome)
    return tuple(
        score(e, outcome, cutoff, peers=peers.get(e.event.merchant_type or "", []), names=names)
        for e, outcome in zip(examples, outcomes, strict=True)
    )
