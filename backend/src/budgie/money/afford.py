"""Whether one more purchase fits before the next payday."""

from budgie.model import Model

from .overview import Overview


class Verdict(Model):
    """`left` is what stays safe to spend, below zero when it does not fit. `gap` is how far
    the balance would fall below the buffer, or None when Budgie cannot check the cash."""

    fits: bool
    left: int
    gap: int | None


def afford(figures: Overview, cents: int) -> Verdict | None:
    """None when safe to spend itself cannot be worked out."""
    if figures.safe_to_spend is None:
        return None
    left = figures.safe_to_spend.remaining - cents
    gap = None
    if cash := figures.projection:
        # The projection already expects the day-to-day budget to be spent.
        beyond = max(0, cents - cash.flexible)
        gap = max(0, cash.buffer - (cash.balance - beyond))
    return Verdict(fits=left >= 0, left=left, gap=gap)
