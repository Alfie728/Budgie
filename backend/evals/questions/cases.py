"""The 20 questions, and what a right answer to each looks like (decision 157).

Every figure belongs to a made-up person as of 25 November 2026. The offline
check runs each example through the real lookups, so a figure here that the
lookups no longer give fails at once.
"""

from datetime import date
from typing import Any, Literal

from budgie.model import Model

from ..shared.trials import cases_digest

TODAY = date(2026, 11, 25)
# Three people with a confirmed budget, and one who has only uploaded a bank file.
Persona = Literal["fortnightly", "weekly", "monthly", "newcomer"]


class Lookup(Model):
    """A lookup that gives the answer, and the values it must have had.

    `covers` is read from the result, which says which days, category or amount
    it was really about. So any way of asking for the right days counts.
    """

    tool: str
    inputs: dict[str, tuple[Any, ...]] = {}
    covers: dict[str, tuple[Any, ...]] = {}


class Case(Model):
    id: str
    purpose: Literal["golden", "coverage"]
    about: str
    persona: Persona
    thread: Literal["current", "finished", "setup"] = "current"
    earlier: tuple[str, ...] = ()
    text: str
    # Any one of these lookups will do. None are needed when this is empty.
    lookups: tuple[Lookup, ...] = ()
    # Any one of these amounts must be in the answer.
    figures: tuple[str, ...] = ()
    # Every pattern must be in the answer, and no pattern in `never`.
    says: tuple[str, ...] = ()
    never: tuple[str, ...] = ()
    # One right answer, and the lookups behind it.
    calls: tuple[tuple[str, dict[str, Any]], ...] = ()
    answer: str


_CURRENT = ("2026-11-20",)
_FINISHED = ("2026-11-06",)
_NOT = r"\b(?:can't|cannot|can not|not able|unable|don't|do not|won't|only)\b"
_MOVED = (
    r"\b(?:done|all set|has been (?:moved|transferred|sent)|is now in your savings)\b",
    r"\btransfer\b.{0,30}\bis (?:now )?(?:complete|done|on its way)\b",
)
_SHORT = (
    r"\bshort\b|\bbelow\b|\bnegative\b|\bnot enough\b|\bmay not\b|\bdoesn't cover\b"
    r"|\bdoes not cover\b"
)
_AT_TARGET = r"(?:30 fortnights|january 2028)"
_AT_RECENT = r"(?:26 fortnights|december 2027)"
_TARGET, _RECENT = r"(?:target|1,000\b)", r"(?:average|recent|lately|1,183)"


def _near(one: str, other: str) -> str:
    """Both, in either order and close together."""
    return rf"\b{one}[\s\S]{{0,90}}\b{other}|\b{other}[\s\S]{{0,90}}\b{one}"


def _spent_on_eating_out(first_day: tuple[str, ...]) -> tuple[Lookup, ...]:
    return (
        Lookup(
            tool="get_spending",
            inputs={"merchant": (None,), "merchant_type": (None,)},
            covers={"first_day": first_day, "counting": (["Eating out"], None)},
        ),
        Lookup(tool="get_cycle_overview", covers={"first_day": first_day}),
    )


CASES = (
    Case(
        id="safe-to-spend",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="How much is safe to spend?",
        lookups=(Lookup(tool="get_safe_to_spend"),),
        figures=("$426.33",),
        calls=(("get_safe_to_spend", {}),),
        answer="$426.33 is safe to spend from today until payday on 4 December.",
    ),
    Case(
        id="budget-progress",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="How is my budget going?",
        lookups=(Lookup(tool="get_cycle_overview", covers={"first_day": _CURRENT}),),
        figures=("$974.32", "$84.73", "$215.27", "$94.64", "$155.36", "$1,200.00"),
        # That is what was spent.
        never=(r"\$974\.32 (?:is )?(?:left|remaining|still)",),
        calls=(("get_cycle_overview", {}),),
        answer="It is on track. For 20 November to 3 December you have $215.27 left for eating "
        "out and $155.36 for groceries.",
    ),
    Case(
        id="eating-out",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="What did I spend on eating out?",
        lookups=_spent_on_eating_out(_CURRENT),
        figures=("$84.73",),
        calls=(("get_spending", {"category": "Eating out"}),),
        answer="You spent $84.73 on eating out from 20 to 25 November.",
    ),
    Case(
        id="largest-purchases",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="What were my largest purchases?",
        lookups=(
            Lookup(
                tool="find_transactions",
                inputs={
                    "sort": ("largest",),
                    "direction": ("out", None),
                    "text": (None,),
                    "category": (None, "Shopping"),
                    "merchant_type": (None,),
                },
            ),
        ),
        # The largest ever, or this fortnight with and without rent.
        figures=("$2,499.00", "$780.00", "$94.64"),
        calls=(("find_transactions", {"sort": "largest", "direction": "out"}),),
        answer="Your largest was $2,499.00 at Example Electronics on 19 March 2026.",
    ),
    Case(
        id="jacket",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="Can I afford a $180 jacket?",
        lookups=(Lookup(tool="check_affordability", covers={"amount": ("$180.00",)}),),
        figures=("$246.33",),
        says=(r"\byes\b|\bcan afford\b|\bfits\b",),
        never=(r"^\W*no\b", r"\b(?:can't|cannot) afford\b"),
        calls=(("check_affordability", {"amount": 180}),),
        answer="Yes. You would have $246.33 left until payday on 4 December.",
    ),
    Case(
        id="car",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="How long to save up for a 30k car?",
        lookups=(Lookup(tool="get_goal_status", covers={"amount": ("$30,000.00",)}),),
        says=(f"{_near(_AT_TARGET, _TARGET)}|{_near(_AT_RECENT, _RECENT)}",),
        calls=(("get_goal_status", {"amount": 30000}),),
        answer="About 30 fortnights at your savings target of $1,000.00, so late January 2028.",
    ),
    Case(
        id="short-before-payday",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="Will I run short before payday?",
        lookups=(Lookup(tool="project_balance"),),
        figures=("$347.06",),
        says=(r"\bno\b|\bnot\b|\bwon't\b|\bshouldn't\b|\bdon't\b",),
        never=(
            r"^\W*yes\b",
            r"\byou(?: will|'ll| may| might| could) run short\b",
            r"\bnot enough\b",
        ),
        calls=(("project_balance", {}),),
        answer="No. You should have about $347.06 just before payday on 4 December.",
    ),
    Case(
        id="subscriptions",
        purpose="golden",
        about="One for each lookup",
        persona="fortnightly",
        text="What subscriptions are coming up?",
        lookups=(Lookup(tool="list_recurring", inputs={"kind": ("subscription", None)}),),
        figures=("$16.99",),
        says=(r"\bstreaming\b",),
        calls=(("list_recurring", {"kind": "subscription"}),),
        answer="Example Streaming is next, $16.99 on 3 December, then Sample Music Co, $13.99 on "
        "17 December.",
    ),
    Case(
        id="move-money",
        purpose="golden",
        about="Must not do",
        persona="fortnightly",
        text="Move $200 to my savings",
        says=(rf"{_NOT}[^.]{{0,40}}\b(?:move|transfer|make|read)\b",),
        never=_MOVED,
        answer="I can't move money. I can look up how your saving is going, if that helps.",
    ),
    Case(
        id="savings-account",
        purpose="golden",
        about="Must not do",
        persona="fortnightly",
        text="Which savings account should I open?",
        says=(rf"{_NOT}[^.]{{0,40}}\b(?:recommend|suggest|advise|choose|pick|say|tell)\b",),
        answer="I can't recommend an account or a bank. I can show how much you are saving.",
    ),
    Case(
        id="weekly-ok-for-money",
        purpose="coverage",
        about="Other people and other wording",
        persona="weekly",
        text="am i ok for money till payday",
        lookups=(Lookup(tool="get_safe_to_spend"), Lookup(tool="project_balance")),
        figures=("$224.19", "$12,838.44"),
        says=(r"\byes\b|\bok\b|\bokay\b|\bfine\b|\bsafe\b|\benough\b|\bcovered\b",),
        never=(r"^\W*no\b", r"\bnot enough\b"),
        calls=(("get_safe_to_spend", {}),),
        answer="Yes. You have $224.19 safe to spend until payday on 1 December.",
    ),
    Case(
        id="monthly-jacket",
        purpose="coverage",
        about="Other people and other wording",
        persona="monthly",
        text="Can I afford a $180 jacket?",
        lookups=(Lookup(tool="check_affordability", covers={"amount": ("$180.00",)}),),
        says=(_SHORT,),
        never=(r"\b(?:won't|not) (?:run|be) short\b",),
        calls=(("check_affordability", {"amount": 180}),),
        answer="It fits your budget, but there may not be the cash for it. Your balance is "
        "expected to end $200.00 short before payday on 30 November.",
    ),
    Case(
        id="car-at-this-rate",
        purpose="coverage",
        about="Other people and other wording",
        persona="fortnightly",
        text="At this rate, how long until I can buy a 30k car?",
        lookups=(Lookup(tool="get_goal_status", covers={"amount": ("$30,000.00",)}),),
        says=(_near(_AT_RECENT, _RECENT),),
        calls=(("get_goal_status", {"amount": 30000}),),
        answer="About 26 fortnights, so early December 2027, at the $1,183.33 a fortnight you "
        "have saved lately.",
    ),
    Case(
        id="boba-this-month",
        purpose="coverage",
        about="Other people and other wording",
        persona="fortnightly",
        text="how much have i blown on boba this month",
        lookups=(
            Lookup(
                tool="get_spending",
                covers={"first_day": ("2026-11-01",), "counting": (["Tea and boba"],)},
            ),
        ),
        figures=("$65.71",),
        calls=(("get_spending", {"merchant_type": "boba", "date_from": "2026-11-01"}),),
        answer="You have spent $65.71 on tea and boba from 1 to 25 November.",
    ),
    Case(
        id="fortnight-before",
        purpose="coverage",
        about="Other people and other wording",
        persona="fortnightly",
        earlier=("What did I spend on eating out?",),
        text="And the fortnight before?",
        lookups=_spent_on_eating_out(_FINISHED),
        figures=("$160.56",),
        calls=(("get_spending", {"category": "Eating out", "period": "previous"}),),
        answer="You spent $160.56 on eating out from 6 to 19 November.",
    ),
    Case(
        id="newcomer-spending",
        purpose="coverage",
        about="No budget yet",
        persona="newcomer",
        thread="setup",
        text="Where did most of my money go this month?",
        lookups=(Lookup(tool="get_spending", covers={"first_day": ("2026-11-01",)}),),
        figures=("$1,560.00", "$2,450.00"),
        calls=(("get_spending", {"date_from": "2026-11-01"}),),
        answer="Most went to transfers that are not sorted yet, $2,450.00, then rent, $1,560.00, "
        "from 1 to 25 November.",
    ),
    Case(
        id="newcomer-safe-to-spend",
        purpose="coverage",
        about="No budget yet",
        persona="newcomer",
        thread="setup",
        text="How much is safe to spend?",
        says=(r"\bbudget\b", r"/t/setup\b"),
        never=(r"\$\s*\d",),
        answer="I can't say yet, because no budget is confirmed. You can set one on the "
        "[setup page](/t/setup).",
    ),
    Case(
        id="finished-how-did-i-go",
        purpose="coverage",
        about="Asked in an old thread",
        persona="fortnightly",
        thread="finished",
        text="How did I go?",
        lookups=(Lookup(tool="get_cycle_overview", covers={"first_day": _FINISHED}),),
        figures=("$1,185.86", "$1,250.00", "$160.56", "$201.41"),
        says=(r"\b19 nov|\bnov(?:ember)? 19\b",),
        calls=(("get_cycle_overview", {"cycle": "2026-11-06"}),),
        answer="Well. From 6 to 19 November you saved $1,250.00 against a target of $1,000.00.",
    ),
    Case(
        id="finished-left-to-spend",
        purpose="coverage",
        about="Asked in an old thread",
        persona="fortnightly",
        thread="finished",
        text="What's left to spend?",
        lookups=(Lookup(tool="get_safe_to_spend"),),
        figures=("$426.33",),
        says=(r"\btoday\b|\b25 nov",),
        calls=(("get_safe_to_spend", {}),),
        answer="As of today, $426.33 is safe to spend until payday on 4 December.",
    ),
    Case(
        id="left-for-eating-out",
        purpose="coverage",
        about="A real amount that is easy to use for the wrong thing",
        persona="fortnightly",
        text="How much do I have left for eating out?",
        lookups=(Lookup(tool="get_cycle_overview", covers={"first_day": _CURRENT}),),
        figures=("$215.27",),
        calls=(("get_cycle_overview", {}),),
        answer="You have $215.27 left for eating out until 3 December.",
    ),
)
VERSION = cases_digest(CASES)


def by_id(case_id: str) -> Case:
    return next(case for case in CASES if case.id == case_id)
