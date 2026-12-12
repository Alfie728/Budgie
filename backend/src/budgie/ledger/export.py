"""Reading a NetBank export: the file's bytes in, parsed rows out. No database."""

import csv
import io
import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from budgie.ledger.errors import InvalidFile, UnrecognisedFile

HEADER = '"Transaction Date","Description","Amount","Balance"'

_BYTE_ORDER_MARK = b"\xef\xbb\xbf"

# Dollars with at most two decimals, as the bank writes them: -20, -7.5, 31.45.
# Thirteen digits of dollars is far beyond any balance and still fits the database column.
_MONEY = re.compile(r"-?\d{1,13}(\.\d{1,2})?")


@dataclass(frozen=True)
class ExportRow:
    posted_date: date
    description: str
    amount_cents: int
    balance_cents: int


def parse_csv(data: bytes) -> list[ExportRow]:
    """Rows in the file's own order, which is newest first.

    Raises `UnrecognisedFile` if the file does not start with the export's
    exact header, and `InvalidFile` at the first row that cannot be read.
    """
    data = data.removeprefix(_BYTE_ORDER_MARK)
    if data.split(b"\n", 1)[0].rstrip(b"\r") != HEADER.encode():
        raise UnrecognisedFile()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise InvalidFile(line=data.count(b"\n", 0, error.start) + 1) from None

    reader = csv.reader(io.StringIO(text, newline=""))
    rows: list[ExportRow] = []
    while True:
        try:
            fields = next(reader)
        except StopIteration:
            return rows
        except csv.Error:
            raise InvalidFile(line=reader.line_num) from None
        if reader.line_num == 1 or not fields:
            continue  # the header line, or a blank line
        try:
            rows.append(_row(fields))
        except ValueError:
            raise InvalidFile(line=reader.line_num) from None


def _row(fields: list[str]) -> ExportRow:
    posted, description, amount, balance = fields
    if "\x00" in description:
        raise ValueError
    return ExportRow(
        posted_date=datetime.strptime(posted, "%d/%m/%Y").date(),
        description=description,
        amount_cents=_cents(amount),
        balance_cents=_cents(balance),
    )


def _cents(text: str) -> int:
    """Dollars as text to whole cents, through a decimal type and never a float."""
    if not _MONEY.fullmatch(text):
        raise ValueError
    return int(Decimal(text) * 100)
