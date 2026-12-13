"""Writing a statement PDF laid out like the bank's.

Each page starts with the persona's made-up name, address and account number,
then the `Date Transaction` heading, then rows. A row's text lines start at
the description column, its Value Date is printed only when it differs from
the posted date, and its last line ends with the amount and the balance. Rows
flow from page to page, so a row can cross a page break, and a margin code is
printed at the foot of every page. The importer reads all of this back through
`pdftotext`, exactly as it reads a statement from the bank.
"""

from collections.abc import Sequence
from datetime import date

from budgie.synth.history import HistoryRow
from budgie.synth.pdf import write_pdf

NAME = "MX ROBIN EXAMPLE"
ADDRESS = ("12 SAMPLE PARADE", "MOCKFORD NSW 2999")
ACCOUNT_NUMBER = "06 2999 40112233"
MARGIN_CODE = "0000.00000.0.0 ZZ000X0 0000 SYN.EXAMPLE.MARGIN V01.00.00"

HEADING = "     Date Transaction                                   Debit     Credit       Balance"
_DATE_COLUMN = 5
_DESCRIPTION_COLUMN = 12
# Where each figure ends: the debit, the credit and the balance.
_DEBIT_END, _CREDIT_END, _BALANCE_END = 60, 70, 87
_DESCRIPTION_WIDTH = _DEBIT_END - 10 - _DESCRIPTION_COLUMN

# A page holds 75 lines: four of header, the heading, the rows, then a blank line
# and the margin code.
_LINES_PER_PAGE = 75
_ROWS_PER_PAGE = _LINES_PER_PAGE - 5 - 2


def statement_pdf(
    number: int, start: date, end: date, opening_cents: int, rows: Sequence[HistoryRow]
) -> bytes:
    """The statement for rows posted from `start` to `end`, oldest first."""
    body = [_balance_line(start, "OPENING", opening_cents)]
    for row in rows:
        body.extend(_row_lines(row))
    closing_cents = rows[-1].balance_cents if rows else opening_cents
    body.append(_balance_line(end, "CLOSING", closing_cents))

    chunks = [body[at : at + _ROWS_PER_PAGE] for at in range(0, len(body), _ROWS_PER_PAGE)]
    pages = [
        [
            *_page_header(number, page, len(chunks), start, end),
            HEADING,
            *chunk,
            "",
            MARGIN_CODE,
        ]
        for page, chunk in enumerate(chunks, start=1)
    ]
    return write_pdf(pages)


def _page_header(number: int, page: int, pages: int, start: date, end: date) -> list[str]:
    left = " " * _DATE_COLUMN
    return [
        f"{left}{NAME:<35}{f'Statement {number}':<21}(Page {page} of {pages})",
        f"{left}{ADDRESS[0]:<35}Account Number    {ACCOUNT_NUMBER}",
        f"{left}{ADDRESS[1]:<35}Period    {_long_date(start)} - {_long_date(end)}",
        "",
    ]


def _row_lines(row: HistoryRow) -> list[str]:
    event = row.event
    text = list(row.statement_text)
    if event.purchase_date != event.posted_date:
        text.append(f"Value Date {event.purchase_date:%d/%m/%Y}")
    assert all(len(line) <= _DESCRIPTION_WIDTH for line in text), text

    lines = [f"{' ' * _DATE_COLUMN}{event.posted_date:%d %b} {text[0]}"]
    lines.extend(f"{' ' * _DESCRIPTION_COLUMN}{line}" for line in text[1:])
    figure = _figure(abs(event.amount_cents))
    debit, credit = (figure, "") if event.amount_cents < 0 else ("", figure)
    lines[-1] = (
        f"{lines[-1]:<{_DEBIT_END - 10}}{debit:>10}{credit:>{_CREDIT_END - _DEBIT_END}}"
        f"{_balance(row.balance_cents):>{_BALANCE_END - _CREDIT_END}}"
    )
    return lines


def _balance_line(day: date, label: str, balance_cents: int) -> str:
    text = f"{' ' * _DATE_COLUMN}{day:%d %b %Y} {label} BALANCE"
    return f"{text:<{_DEBIT_END}}{_balance(balance_cents):>{_BALANCE_END - _DEBIT_END}}"


def _balance(cents: int) -> str:
    """A balance as printed, such as `1,208.40 CR`. An overdrawn balance is `DR`."""
    return f"{_figure(abs(cents))} {'CR' if cents >= 0 else 'DR'}"


def _figure(cents: int) -> str:
    return f"{cents // 100:,}.{cents % 100:02d}"


def _long_date(day: date) -> str:
    return f"{day.day} {day:%b %Y}"
