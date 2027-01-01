"""The lines about each lookup, written by code: one while it runs, one for afterwards."""

from collections.abc import Mapping
from datetime import date
from typing import Any

from pydantic import JsonValue

from .periods import day, days

# Each lookup: the progress line while it runs, and what it is about afterwards.
_WORDS = {
    "get_cycle_overview": ("Checking your budget", "your budget"),
    "get_spending": ("Adding up your spending", "your spending"),
    "find_transactions": ("Looking through your transactions", "your transactions"),
    "get_safe_to_spend": ("Checking what is safe to spend", "what is safe to spend"),
    "check_affordability": ("Checking whether it fits", "whether you can afford it"),
    "get_goal_status": ("Checking your savings", "your savings"),
    "project_balance": ("Working out your balance before payday", "your balance before payday"),
    "list_recurring": ("Looking at your regular payments", "your regular payments"),
}


def doing(tool: str) -> str:
    """The progress line while a lookup runs."""
    return _WORDS.get(tool, ("Looking something up", ""))[0]


def about(tool: str, inputs: Mapping[str, Any]) -> str:
    """What a lookup was about, in a few words: your spending on Eating out."""
    named = _WORDS.get(tool, ("", "something Budgie has no lookup for"))[1]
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
    payday = found.get("until_payday")
    if "expected_balance" in found and isinstance(payday, str):
        return day(date.fromisoformat(payday))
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
    if tool == "check_affordability" and found.get("affordable"):
        if found["affordable"] == "no":
            if over := found.get("already_overspent_by"):
                return f"{found['amount']} does not fit, already overspent by {over}"
            return f"{found['amount']} is {found['short_by']} too much"
        warned = ", but the bank balance may fall short" if found.get("warning") else ""
        return f"{found['amount']} fits, with {found['left_after']} left{warned}"
    if tool == "get_goal_status" and found.get("savings_target"):
        target = f"{found['savings_target']} target"
        saved = f"{found['saved']} saved of a {target}" if found.get("saved") else target
        paces = found.get("how_long")
        for pace in paces if isinstance(paces, list) else []:
            if isinstance(pace, dict):
                saved += (
                    f". {found['amount_to_save']} at {pace['saved_each_cycle']} a cycle, the "
                    f"{pace['rate']}: {pace['takes']}"
                )
        return saved
    if tool == "project_balance" and found.get("expected_balance"):
        short = found.get("falls_short_by")
        under = f", {short} under your {found['buffer']} buffer" if short else ""
        return f"{found['expected_balance']} expected{under}"
    if tool == "list_recurring":
        total = found.get("total_a_month")
        regular = found.get("regular")
        listed = f"{regular['count'] if isinstance(regular, dict) else 0} found"
        return f"{listed}, about {total} a month" if total else listed
    return ""
