"""Edit a proposal without opening a transaction or writing any of the plan."""

from budgie.cycles import Cycle

from .levels import period_index, spread
from .models import Draft, PlanPreview, Selection, Terms


def _standing(draft: Draft, selection: Selection, regular: dict[str, int]) -> dict[str, Terms]:
    terms = {}
    for line in draft.lines:
        slug = line.slug
        cents = regular[slug]
        if selection.until and slug in selection.amounts:
            if line.prior:
                terms[slug] = line.prior
                continue
            if line.amount is None:
                continue
            cents = line.amount
        fixed = slug in draft.choices.amounts or cents != line.amount
        terms[slug] = Terms(cents=cents, annual=None if fixed else line.annual, since=line.since)
    return terms


def amount_for(terms: Terms, cycle: Cycle) -> int:
    if terms.annual is None:
        return cycle.share(terms.cents)
    return spread(terms.annual, cycle, period_index(terms.since, cycle))


def review(draft: Draft, selection: Selection) -> PlanPreview:
    if (selection.level is None) == (selection.target is None):
        raise ValueError("Choose one level or a custom target")
    target = selection.target
    original = draft.amounts
    amounts = original.copy()
    if target is None:
        level = next((level for level in draft.levels if level.name == selection.level), None)
        if not level:
            raise ValueError("Level unavailable")
        target = level.target
        amounts.update(level.amounts)
    if not selection.amounts.keys() <= amounts.keys():
        raise ValueError("Unknown budget line")
    if selection.until and (
        not selection.amounts
        or selection.until < draft.cycle.end
        or draft.cycle.settings.schedule().containing(selection.until) != selection.until
    ):
        raise ValueError("Temporary amounts must end on a future cycle boundary")
    amounts.update(selection.amounts)
    approved = {k: v for k, v in amounts.items() if v is not None}
    if len(approved) != len(amounts):
        raise ValueError("Supply missing budget amounts")
    buffer = selection.buffer if selection.buffer is not None else draft.cycle.settings.buffer
    if draft.expected is None:
        raise ValueError("Confirm wages for incomplete pay history")
    if buffer is None:
        raise ValueError("Confirm the cash buffer")
    regular_target = target
    target = draft.cycle.share(target)
    regular_amounts = approved
    approved = {slug: draft.cycle.share(cents) for slug, cents in regular_amounts.items()}
    standing = _standing(draft, selection, regular_amounts)
    resumed_balance = None
    if selection.until and len(standing) == len(regular_amounts):
        settings = draft.cycle.settings
        resumed = Cycle(
            start=selection.until,
            end=settings.schedule().shift(selection.until, 1),
            settings=settings,
        )
        expected = draft.income_for(resumed)
        assert expected is not None
        resumed_balance = (
            expected - regular_target - sum(amount_for(t, resumed) for t in standing.values())
        )
    return PlanPreview(
        standing=standing,
        resumed_balance=resumed_balance,
        regular_amounts=regular_amounts,
        regular_target=regular_target,
        draft=draft,
        selection=selection,
        target=target,
        amounts=approved,
        changes={k: (original[k], v) for k, v in regular_amounts.items() if original[k] != v},
        buffer=buffer,
        balance=draft.expected - target - sum(approved.values()),
    )
