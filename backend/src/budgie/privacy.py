"""Hide account, BSB and card numbers before anything leaves Budgie (decision 155).

One rule for chat and tagging. It runs before a text is saved, sent or traced,
so Claude, the chat's memory and LangSmith all hold the same hidden version.
"""

import re
from collections.abc import Mapping

from pydantic import JsonValue

HIDDEN = "[number hidden]"

_SPACE = r"[ \t\u00a0\u2000-\u200b\u202f\u205f\u3000]"
_GAP = rf"(?:{_SPACE}{{0,2}}[-\u2010-\u2015]?{_SPACE}{{0,2}}|\.)"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_MONTH = r"(?:0?[1-9]|1[0-2])"
_YEAR = r"(?:19|20)\d\d"
_KEEP = rf"""
        \$\s?(?!0\d|\d{{10}})\d[\d,]*(?:\.\d+)?                    # an amount: $250000
      | (?<!\d)(?!\d{{10}})\d+\.\d\d(?![\d.])                       # an amount: 100000.00
      | (?<![\d-]){_YEAR}-[01]\d-[0-3]\d(?!-?\d)                    # a date: 2026-11-25
      | (?<!\d)(?<!\d[-./ ]){_DAY}(?:-{_MONTH}-|\.{_MONTH}\.|/{_MONTH}/|[ ]{_MONTH}[ ]){_YEAR}
        (?![-./]?\d)                                              # a date: 25-11-2026
      | (?<!\d)(?<!\d[-./ ]){_DAY}(?:-{_MONTH}-|\.{_MONTH}\.|/{_MONTH}/)\d\d
        (?!{_GAP}\d|/)                                             # a date: 25-11-26
      | (?<!\d){_YEAR}\s?[-\u2010-\u2015]\s?{_YEAR}(?!{_GAP}\d)     # years: 2025-2026
"""
_NUMBER = re.compile(
    rf"""
    (?P<keep>{_KEEP})
    # Six digits or more, however they are spaced: a BSB, an account or a card.
    | (?<!\d)\d(?:{_GAP}\d){{5,}}
    # A card with its groups split by slashes.
    | (?<!\d)\d{{4}}(?:/\d{{3,4}}){{2,}}
    # The last digits of a card, as banks print them: xx1234.
    | (?:x{{2,}}|\*{{2,}}|\u2022+)[ ]?\d{{3,}}
    # A shorter number that says what it is: account no. 4321.
    | (?P<label>\b(?:accounts?|accts?|acc|a/c|bsb|cards?)\b
        (?:[\s:.\#()-]*\b(?:no|num|numbers?|ending|ending[ ]in|is|are)\b)*[\s:.\#()-]*)
      (?!{_KEEP})\d(?:{_GAP}\d){{2,}}
    """,
    re.VERBOSE | re.IGNORECASE,
)


def mask(text: str) -> str:
    """The text with each such number replaced. Dates and dollar amounts stay."""

    def hide(found: re.Match[str]) -> str:
        return found["keep"] or (found["label"] or "") + HIDDEN

    return _NUMBER.sub(hide, text)


def mask_inputs(inputs: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    """The same for what a lookup was given."""
    return {key: mask_all(each) for key, each in inputs.items()}


def mask_all(value: JsonValue) -> JsonValue:
    """The same for every text inside a result."""
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, list):
        return [mask_all(each) for each in value]
    if isinstance(value, dict):
        return {key: mask_all(each) for key, each in value.items()}
    return value
