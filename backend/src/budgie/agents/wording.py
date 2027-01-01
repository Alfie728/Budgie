"""The lines about each lookup, written by code: one while it runs, one for afterwards."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from pydantic import JsonValue

from .periods import days

_DOING = {
    "get_cycle_overview": "Checking your budget",
    "get_spending": "Adding up your spending",
    "find_transactions": "Looking through your transactions",
    "get_safe_to_spend": "Checking what is safe to spend",
}
_NAMED = {
    "get_cycle_overview": "your budget",
    "get_spending": "your spending",
    "find_transactions": "your transactions",
    "get_safe_to_spend": "what is safe to spend",
}


def doing(tool: str) -> str:
    """The progress line while a lookup runs."""
    return _DOING.get(tool, "Looking something up")


def about(tool: str, inputs: Mapping[str, Any]) -> str:
    """What a lookup was about, in a few words: your spending on Eating out."""
    named = _NAMED.get(tool, "something Budgie has no lookup for")
    filters = [
        str(inputs[key])
        for key in ("text", "merchant", "merchant_type", "category")
        if inputs.get(key)
    ]
    return f"{named} for {' and '.join(filters)}" if filters else named


def failed(tool: str, inputs: Mapping[str, Any]) -> str:
    return f"Could not check {about(tool, inputs)}."


def over_limit(tool: str, inputs: Mapping[str, Any], limit: int) -> str:
    return (
        f"Did not check {about(tool, inputs)}. The {limit} lookups for one question were used up."
    )


def done(tool: str, inputs: Mapping[str, Any], result: JsonValue) -> str:
    """What a lookup found, with its dates."""
    found = result if isinstance(result, dict) else {}
    subject = about(tool, inputs)
    subject = subject[0].upper() + subject[1:]
    parts = [_when(found), _figure(tool, found)]
    line = subject + "".join(f", {p}" if i == 0 else f": {p}" for i, p in enumerate(parts) if p)
    missing = found.get("missing")
    notes = " ".join(str(each) for each in missing) if isinstance(missing, list) else ""
    return f"{line}. {notes}".strip()


def repeated(words: str) -> str:
    return f"Used an earlier lookup again. {words}".strip()


def _when(found: dict[str, JsonValue]) -> str:
    first = found.get("first_day")
    last = found.get("figures_through") or found.get("last_day")
    if isinstance(first, str) and isinstance(last, str):
        return days(date.fromisoformat(first), date.fromisoformat(last))
    today = found.get("today")
    return "today" if today else ""


def _figure(tool: str, found: dict[str, JsonValue]) -> str:
    if tool == "get_cycle_overview" and found.get("total_spent"):
        target = found.get("savings_target")
        saved = f", {found.get('saved')} saved of a {target} target" if target else ""
        return f"{found['total_spent']} spent{saved}"
    if tool == "get_spending" and found.get("total"):
        before = found.get("compared_with")
        against = ""
        if isinstance(before, dict):
            dates = _when(before)
            against = f", against {before.get('total')} over {dates}"
        return f"{found['total']}{against}"
    if tool == "find_transactions" and "found" in found:
        number = found["found"]
        shown = found.get("rows")
        some = len(shown) if isinstance(shown, list) else 0
        listed = f", {some} looked at" if some != number else ""
        return f"{number} found{listed}"
    if tool == "get_safe_to_spend":
        if found.get("overspent_by"):
            return f"overspent by {found['overspent_by']}"
        if found.get("left_in_budget"):
            return f"{found['left_in_budget']} left in your day-to-day budget"
        if found.get("safe_to_spend"):
            return f"{found['safe_to_spend']} safe to spend"
    return ""
