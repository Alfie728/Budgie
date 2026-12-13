"""Writing a NetBank export in the bank's exact dialect.

The header, every field quoted, line-feed endings, dates as `DD/MM/YYYY`,
newest first, and amounts with trailing zeros dropped: `-20`, `-7.5`, `31.45`.
"""

from collections.abc import Sequence

from budgie.synth.history import HistoryRow

HEADER = '"Transaction Date","Description","Amount","Balance"'


def export_csv(rows: Sequence[HistoryRow]) -> bytes:
    """The export of these rows, which are in posting order, oldest first."""
    lines = [HEADER]
    for row in reversed(rows):
        fields = (
            f"{row.event.posted_date:%d/%m/%Y}",
            row.event.description,
            _dollars(row.event.amount_cents),
            _dollars(row.balance_cents),
        )
        lines.append(",".join(f'"{field}"' for field in fields))
    return ("\n".join(lines) + "\n").encode()


def _dollars(cents: int) -> str:
    """Whole cents as the bank writes dollars: `-750` is `-7.5`, `-2000` is `-20`."""
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    return f"{sign}{whole}" + (f".{part:02d}".rstrip("0") if part else "")
