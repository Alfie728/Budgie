"""Read only recognised bank syntax. Preserve punctuation in matching keys."""

import json
import re

from budgie.ledger import Movement
from budgie.model import Model

from .tables import Direction


def normal(text: str) -> str:
    return " ".join(text.casefold().split())


class Identity(Model):
    name: str
    location: str | None = None
    direction: Direction | None = None
    memo: str | None = None
    held: int | None = None
    rule: str | None = None

    @property
    def key(self) -> str:
        if self.held is not None:
            return f"held:{self.held}"
        return json.dumps([normal(self.name), self.direction, normal(self.memo or "")])


def _location(text: str) -> bool:
    return normal(text) not in {"online", "web", "store", "app"} and all(
        ch.isalpha() or ch in " '-." for ch in text
    )


def export_locations(rows: list[Movement]) -> set[str]:
    """Independent location evidence for sellers behind payment services."""
    return {
        normal(match[1])
        for row in rows
        if (match := re.search(r" \(([^()]+)\)$", row.description))
        and not normal(match[1]).startswith("via ")
        and _location(match[1])
    }


_SERVICES = {"sq", "square", "paypal", "zeller"}


def _merchant_parts(text: str) -> tuple[str, str | None]:
    text = re.sub(r" Card (?:xx|\*+)\d{4}$", "", text, flags=re.I)
    text = re.sub(r"^(?:Refund |Direct Debit \d+ )", "", text, flags=re.I)
    suffix = re.fullmatch(r"(.+) \(([^()]+)\)", text)
    if not suffix:
        return text, None
    name, location = suffix.groups()
    return name, None if normal(location).startswith("via ") else location


def needs_seller(description: str) -> bool:
    """A payment service's seller depends on location evidence from other rows."""
    name, _ = _merchant_parts(normal(description))
    return name in _SERVICES


def identify(row: Movement, locations: set[str]) -> Identity:
    text = " ".join(row.description.split())
    transfer = re.fullmatch(
        r"Transfer (To|From) (.+?) (?:NetBank|CommBank App)(?: (.+))?", text, re.I
    )
    if transfer and len(re.findall(r"\b(?:NetBank|CommBank App)\b", text, re.I)) == 1:
        side, name, memo = transfer.groups()
        if (side.lower() == "to") != (row.amount_cents < 0):
            return Identity(name="", held=row.id)
        own = normal(name).startswith("own account ") or normal(name) == "own account"
        return Identity(
            name=name,
            direction="out" if side.lower() == "to" else "in",
            memo=memo or "",
            rule="own_account_transfer" if own else None,
        )
    if not text or normal(text).startswith("transfer "):
        return Identity(name="", held=row.id)
    if row.amount_cents < 0 and normal(text) in {"overdraw fee", "overdrawn fee", "debit interest"}:
        return Identity(name=text, rule="bank_fees_and_interest")
    if row.amount_cents > 0 and normal(text) == "credit interest":
        return Identity(name=text, rule="income")
    if row.amount_cents > 0 and normal(text).startswith("salary "):
        return Identity(name=text[7:], rule="income")
    name, location = _merchant_parts(text)
    if location and not _location(location):
        return Identity(name="", held=row.id)
    if normal(name) in _SERVICES:
        return _seller(row, locations, normal(name))
    if row.raw_description and not normal(text).startswith("direct "):
        raw = _card(row.raw_description)
        if raw:
            if normal(raw) == normal(name):
                return Identity(name=name, location=location)
            if not normal(raw).startswith(normal(name) + " "):
                return Identity(name="", held=row.id)
            location = location or raw[len(name) :].strip()
    return Identity(name=name, location=location)


def _card(raw: str, facilitator: str | None = None) -> str | None:
    match = re.fullmatch(
        r"(?:Refund )?(?:(SQ|PAYPAL|ZELLER) ?\* ?)?(.+?)"
        r"(?: NS| NSW| VIC| QLD| WA| SA| ACT| NT| TAS)? AUS Card (?:xx|\*+)\d{4}",
        raw,
        re.I,
    )
    if not match:
        return None
    if facilitator and normal(match[1] or "") != facilitator:
        return None
    return match[2]


def _seller(row: Movement, locations: set[str], facilitator: str) -> Identity:
    prefix = "sq" if facilitator == "square" else facilitator
    card = _card(row.raw_description or "", prefix)
    if card and " " in card:
        # The last word alone might be part of the brand. Require a location
        # independently seen in an export before splitting the statement.
        matches = [place for place in locations if normal(card).endswith(" " + place)]
        if len(matches) == 1:
            length = len(matches[0])
            return Identity(name=card[:-length].strip(), location=card[-length:])
    return Identity(name="", held=row.id)
