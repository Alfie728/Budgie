"""The figure check (decision 150). Every amount shown was looked up or typed.

`Gate` lets an answer through as it arrives, holding back the end of the text
while it could still be part of an amount. Amounts are compared in cents and
without their sign. An amount written in words, such as "eighty dollars", is
not caught.
"""

import re
from collections.abc import Iterable, Set
from decimal import Decimal

from pydantic import JsonValue

# What can sit between the parts of one amount: spaces, and markdown's marks.
_GAP = r"[\s*_`~\\\u200b]*"
_SIGN = r"[-\u2212\u2013]?"
_DIGITS = r"\d(?:[\d,]*\d)?(?:\.\d+)?"
_SCALE = r"(?:k|m|mil|bn|b|thousand|million|billion)\b"

_AMOUNT = re.compile(
    rf"""
    (?:\$|\bAUD\b){_GAP}{_SIGN}{_GAP}(?P<marked>{_DIGITS})(?:{_GAP}(?P<scale>{_SCALE}))?
    | (?<![\d.,])(?P<named>{_DIGITS}){_GAP}-?{_GAP}
      (?:(?P<named_scale>{_SCALE}){_GAP})?(?P<unit>dollars?|bucks?|aud|cents?|c)\b
    | (?<![\d.,])(?P<bare>\d[\d,]*\.\d\d)(?!\d|[.,]\d|{_GAP}(?:%|per\ ?cent))
    """,
    re.VERBOSE | re.IGNORECASE,
)
# The end of the text while the next character could still change an amount.
_OPEN = re.compile(
    rf"(?:\$|(?<!\w)A(?:UD?)?\b{_GAP}|\d)[\d,.$\-\u2212\u2013\s*_`~\\\u200b]*[a-z%]*$",
    re.IGNORECASE,
)
_WHOLE = re.compile(rf"{_SIGN}\$(?P<digits>{_DIGITS})")
_GROUPED = re.compile(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d\d)?")
_TYPED = re.compile(rf"(?<![\d.,/-])({_DIGITS})(?:{_GAP}({_SCALE}))?(?![/-]?\d)", re.IGNORECASE)
_THOUSANDS = {"k": 3, "thousand": 3, "m": 6, "mil": 6, "million": 6, "b": 9, "bn": 9, "billion": 9}


def _cents(digits: str) -> int | None:
    """None when it is not written as an amount, such as `1,23` or `4.567`."""
    if not _GROUPED.fullmatch(digits):
        return None
    return int(Decimal(digits.replace(",", "")) * 100)


def looked_up(results: Iterable[JsonValue]) -> set[int]:
    """The amounts in the lookups' results. Only a whole text such as "$42.00" counts."""
    found: set[int] = set()
    waiting = list(results)
    while waiting:
        value = waiting.pop()
        if isinstance(value, list):
            waiting += value
        elif isinstance(value, dict):
            waiting += value.values()
        elif isinstance(value, str) and (match := _WHOLE.fullmatch(value)):
            cents = _cents(match["digits"])
            if cents is not None:
                found.add(cents)
    return found


def typed(message: str) -> set[int]:
    """The numbers in the user's own message, with or without a dollar sign."""
    found = set()
    for digits, scale in _TYPED.findall(message):
        try:
            number = Decimal(digits.replace(",", "")).scaleb(_THOUSANDS.get(scale.lower(), 0))
        except ArithmeticError:
            continue
        found.add(int(number * 100))
        # "50 cents" is typed too.
        found.add(int(number))
    return found


def wrong(text: str, allowed: Set[int]) -> list[str]:
    """The amounts in the text that are not allowed, as written."""
    found = []
    for match in _AMOUNT.finditer(text):
        cents = _cents(match["marked"] or match["named"] or match["bare"])
        if cents is not None and (match["unit"] or "").lower() in ("c", "cent", "cents"):
            cents = cents // 100 if cents % 100 == 0 else None
        if match["scale"] or match["named_scale"] or cents not in allowed:
            found.append(" ".join(match[0].split()))
    return found


class Gate:
    """One try at an answer, let through as far as its amounts have been checked."""

    def __init__(self, allowed: Set[int]) -> None:
        self._allowed = allowed
        self._text = ""
        self._shown = 0
        self._shut = False

    def feed(self, piece: str) -> str:
        """Take the next piece and give back what can be shown now."""
        self._text += piece
        held = _OPEN.search(self._text)
        return self._release(held.start() if held else len(self._text))

    def finish(self) -> str:
        """The rest, once the answer is complete."""
        return self._release(len(self._text))

    def _release(self, end: int) -> str:
        # The whole text is read again each time, so a split cannot hide an amount.
        if self._shut or wrong(self._text[:end], self._allowed):
            self._shut = True
            return ""
        ready = self._text[self._shown : end]
        self._shown = max(self._shown, end)
        return ready
