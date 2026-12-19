"""Edit a proposal without opening a transaction or writing any of the plan."""

from .models import Draft, PlanPreview, Selection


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
    return PlanPreview(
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
