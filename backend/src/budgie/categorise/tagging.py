"""Build one request per batch and check the complete answer before any write."""

from budgie import config, llm

from .parse import Identity
from .taxonomy_v1 import CATEGORIES

SLUGS = {c.slug for c in CATEGORIES}
SPENDING = {c.slug for c in CATEGORIES if c.spending}


def tag(
    settings: config.Settings,
    tagger: llm.Tagger,
    cases: dict[str, Identity],
    types: list[llm.MerchantType],
) -> dict[str, llm.Answer]:
    inputs = []
    for i, identity in enumerate(cases.values(), 1):
        if identity.direction:
            inputs.append(
                llm.Case(
                    id=i, payee=identity.name, direction=identity.direction, memo=identity.memo
                )
            )
        else:
            inputs.append(llm.Case(id=i, merchant=identity.name, location=identity.location))
    request = llm.Request(cases=inputs, types=types)
    try:
        by_id = _check(settings, request, tagger.tag(request))
    except TimeoutError:
        raise llm.BatchFailure("timeout") from None
    except ValueError:
        raise llm.BatchFailure("invalid") from None
    return {key: by_id[i] for i, key in enumerate(cases, 1)}


def _check(settings: config.Settings, request: llm.Request, raw: object) -> dict[int, llm.Answer]:
    inputs = request.cases
    if isinstance(raw, llm.Reply):
        if failure := llm.stop_failure(raw.stop_reason):
            raise llm.BatchFailure(failure)
        raw = raw.result
    answers = llm.Batch.model_validate(raw).answers
    by_id = {a.id: a for a in answers}
    if len(answers) != len(inputs) or by_id.keys() != set(range(1, len(inputs) + 1)):
        raise ValueError("Unexpected batch ids")
    valid_types = {t.slug for t in request.types}
    proposals: dict[str, llm.Proposal] = {}
    for case in inputs:
        answer = by_id[case.id]
        if answer.category not in SLUGS:
            raise ValueError("Invalid category")
        kind = answer.merchant_type
        if isinstance(kind, llm.Proposal):
            slug = kind.key()
            if (
                not slug
                or len(slug) > 60
                or not kind.definition.strip()
                or len(kind.definition) > 200
                or not llm.safe(settings, kind.name, kind.definition)
                or "\x00" in kind.name + kind.definition
                or proposals.setdefault(slug, kind) != kind
            ):
                raise ValueError("Invalid type proposal")
        elif kind not in valid_types and not (case.payee and kind is None):
            raise ValueError("Invalid type")
    return by_id
