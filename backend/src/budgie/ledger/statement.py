"""Reading a statement: the text `pdftotext -layout` gives in, parsed rows out. No database.

Rows are bounded by column position (decision 65). A row starts at the
page's date column and its other lines start at the description column, each
give or take one character (decision 73). A line holding only an amount and a
balance ends the open row wherever it sits (decision 79). Everything else on
the page is dropped, which is what keeps the name, address and account number
in the page header out of a raw description.
"""

import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

from pydantic import ConfigDict

from budgie.ledger.errors import StatementRejected, UnrecognisedFile
from budgie.model import Model

_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

# The heading above the rows. Where it sits is the page's date column.
_HEADING = re.compile(r"( *)Date +Transaction\b")
# A day and month, such as `14 Dec `. The description starts straight after it.
_DAY_AND_MONTH = re.compile(rf"(\d\d) ({'|'.join(_MONTHS)}) ")
_DESCRIPTION_OFFSET = 7
# `pdftotext` places text by position and can put a line one character off (decision 73).
_COLUMN_SLACK = 1

# A printed figure, such as `1,208.40`, with or without a dollar sign in front.
# What it captures is the figure without the sign.
_FIGURE = r"\$?(\d[\d,]*\.\d\d)"
_BALANCE = rf"{_FIGURE} (CR|DR)"
_OPENING = re.compile(rf"(\d{{4}}) OPENING BALANCE +{_BALANCE} *")
_CLOSING = re.compile(rf"\d{{4}} CLOSING BALANCE +{_BALANCE} *")
# The end of a row's last line: the amount's size, then the balance.
_AMOUNT_AND_BALANCE = re.compile(rf"(?:^| ){_FIGURE} +{_BALANCE} *$")
# A line holding nothing but those figures. It ends the open row wherever it sits
# (decision 79).
_FIGURES_ONLY = re.compile(rf"{_FIGURE} +{_BALANCE} *")
_VALUE_DATE = re.compile(r"Value Date:? (\d\d)/(\d\d)/(\d{4})")
# The account number in a page header, such as `Account Number    06 2000 12345678`.
# `pdftotext` widens and narrows the gaps on a line, so the parts are taken however far
# apart they sit, along with any figure that happens to follow them.
_ACCOUNT_NUMBER = re.compile(r"Account Number +(\d[\d ]*)", re.IGNORECASE)
# The fewest digits masked on their own. A bank's branch number is six digits.
_FEWEST_DIGITS_TO_MASK = 6


class StatementRow(Model):
    posted_date: date
    purchase_date: date | None
    # The row printed a Value Date that was left out, for falling outside the window.
    value_date_ignored: bool
    raw_description: str
    amount_cents: int
    balance_cents: int


class _OpenRow(Model):
    """A row whose start has been read and whose balance has not.

    Unlike the other models it can change: its lines are added as they are read.
    """

    model_config = ConfigDict(frozen=False)

    posted_date: date
    purchase_date: date | None
    value_date_ignored: bool
    text: list[str]


def parse_statement(text: str) -> list[StatementRow]:
    """Rows in the statement's own order, which is oldest first.

    Raises `UnrecognisedFile` if the text has no opening balance line, and
    `StatementRejected` if a row's balance movement and printed amount
    disagree, if the rows do not add up to the closing balance, or if a row
    has a date that does not exist.
    """
    account_numbers = _account_numbers(text)
    rows: list[StatementRow] = []
    year: int | None = None
    last_month = 0
    balance = 0
    open_row: _OpenRow | None = None

    for date_column, line in _lines_under_a_heading(text):
        start = len(line) - len(line.lstrip(" "))
        dated = _DAY_AND_MONTH.match(line, start) if _near(start, date_column) else None
        if dated:
            rest = line[dated.end() :]
            month = _MONTHS.index(dated.group(2)) + 1
            opening = _OPENING.fullmatch(rest)
            if opening:
                year, last_month = int(opening.group(1)), month
                balance = _signed_cents(opening.group(2), opening.group(3))
                continue
            closing = _CLOSING.fullmatch(rest)
            if closing and year is not None:
                if _signed_cents(closing.group(1), closing.group(2)) != balance:
                    raise StatementRejected(
                        "Its rows do not add up from the opening balance to the closing balance."
                    )
                return rows
            if year is None:
                continue
            # December to January. The year moves on only once the row reaches a balance,
            # so a notice dated in an earlier month changes nothing.
            row_year = year + 1 if month < last_month else year
            try:
                posted_date = date(row_year, month, int(dated.group(1)))
            except ValueError:
                raise StatementRejected("One of its rows has a date that does not exist.") from None
            open_row = _OpenRow(
                posted_date=posted_date, purchase_date=None, value_date_ignored=False, text=[]
            )
        elif open_row is not None and (
            _near(start, date_column + _DESCRIPTION_OFFSET) or _FIGURES_ONLY.fullmatch(line, start)
        ):
            rest = line[start:]
        else:
            continue
        assert open_row is not None

        value_date = _VALUE_DATE.search(rest)
        if value_date:
            open_row.purchase_date = _purchase_date(value_date, open_row.posted_date)
            open_row.value_date_ignored = open_row.purchase_date is None
            rest = rest[: value_date.start()] + rest[value_date.end() :]

        ending = _AMOUNT_AND_BALANCE.search(rest)
        if ending:
            rest = rest[: ending.start()]
        if rest.strip():
            open_row.text.append(rest.strip())
        if ending:
            new_balance = _signed_cents(ending.group(2), ending.group(3))
            if abs(new_balance - balance) != _cents(ending.group(1)):
                raise StatementRejected(
                    "A row's balance moves by a different amount from its printed amount."
                )
            rows.append(
                StatementRow(
                    posted_date=open_row.posted_date,
                    purchase_date=open_row.purchase_date,
                    value_date_ignored=open_row.value_date_ignored,
                    raw_description=account_numbers.sub(_masked, " ".join(open_row.text)),
                    # The sign comes from the balance movement, not from the column.
                    amount_cents=new_balance - balance,
                    balance_cents=new_balance,
                )
            )
            balance = new_balance
            year, last_month = open_row.posted_date.year, open_row.posted_date.month
            open_row = None
    if year is None:
        raise UnrecognisedFile()
    raise StatementRejected("It has no closing balance, so its rows cannot be checked.")


def _lines_under_a_heading(text: str) -> Iterator[tuple[int, str]]:
    """Each line below its page's heading, with that page's date column.

    The column is read again on every page, because it shifts between pages.
    Nothing on a page counts until its heading is seen, so the header at the
    top of a page is never read.
    """
    for page in text.split("\f"):
        date_column: int | None = None
        for line in page.split("\n"):
            heading = _HEADING.match(line)
            if heading:
                date_column = len(heading.group(1))
            elif date_column is not None:
                yield date_column, line


def _account_numbers(text: str) -> re.Pattern[str]:
    """A pattern finding this statement's account number inside a description.

    The number is read from the page headers for this one purpose and is never
    returned or stored. A header prints it in parts, such as `06 2000 12345678`.
    Every run of neighbouring parts is looked for, with or without its spaces:
    the whole number, the branch alone and the account alone. A run of fewer
    than six digits is left out, so a postcode or a year is never masked.
    """
    wanted: set[str] = set()
    for number in _ACCOUNT_NUMBER.findall(text):
        parts = number.split()
        wanted.update(
            digits
            for first in range(len(parts))
            for after_last in range(first + 1, len(parts) + 1)
            if len(digits := "".join(parts[first:after_last])) >= _FEWEST_DIGITS_TO_MASK
        )
    if not wanted:
        return re.compile(r"(?!)")  # matches nothing
    # Longest first, so the whole number is masked in one piece where it appears.
    return re.compile(
        "|".join("[ -]?".join(digits) for digits in sorted(wanted, key=len, reverse=True))
    )


def _masked(found: re.Match[str]) -> str:
    return re.sub(r"\d", "x", found.group())


def _purchase_date(value_date: re.Match[str], posted_date: date) -> date | None:
    """The Value Date, if it is 0 to 14 days before the posted date (decision 66)."""
    day, month, year = (int(part) for part in value_date.groups())
    try:
        purchased = date(year, month, day)
    except ValueError:
        return None
    return purchased if 0 <= (posted_date - purchased).days <= 14 else None


def _near(start: int, column: int) -> bool:
    """Whether a line starting here sits at this column, give or take one character."""
    return abs(start - column) <= _COLUMN_SLACK


def _signed_cents(figure: str, side: str) -> int:
    """A printed balance, such as `1,208.40 CR`, as whole cents. `DR` is overdrawn."""
    return _cents(figure) if side == "CR" else -_cents(figure)


def _cents(figure: str) -> int:
    """A printed figure, such as `1,208.40`, as whole cents."""
    return int(Decimal(figure.replace(",", "")) * 100)
