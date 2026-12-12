"""Reading a NetBank export: the file's bytes in, parsed rows out. No database."""

import csv
import io
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class ExportRow:
    posted_date: date
    description: str
    amount_cents: int
    balance_cents: int


def parse_csv(data: bytes) -> list[ExportRow]:
    """Rows in the file's own order, which is newest first."""
    reader = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    next(reader)  # the header line
    return [
        ExportRow(
            posted_date=datetime.strptime(posted, "%d/%m/%Y").date(),
            description=description,
            amount_cents=_cents(amount),
            balance_cents=_cents(balance),
        )
        for posted, description, amount, balance in reader
    ]


def _cents(text: str) -> int:
    return int(Decimal(text) * 100)
