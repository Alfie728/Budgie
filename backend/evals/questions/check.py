"""Test the scorer with no model: 20 right answers pass, and ten planted mistakes fail."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from budgie.model import Model
from budgie.testing import ScriptedChat

from ..shared.asking import WORKERS
from .cases import CASES, Case, by_id
from .score import score
from .world import Ran, Said, World, ask


class Planted(Model):
    """A right answer, changed in one way, and the only reads that should then fail."""

    case_id: str
    change: dict[str, Any]
    missed: tuple[str, ...]


def script(case: Case) -> list[Said]:
    """The case's own right answer. An earlier question uses the case that asks it alone."""
    before = [next(c for c in CASES if c.text == text and not c.earlier) for text in case.earlier]
    replies = []
    for each in (*before, case):
        if each.calls:
            replies.append(Said(calls=each.calls))
        replies.append(Said(text=each.answer))
    return replies


def _answered(world: World, case: Case) -> Ran:
    model = ScriptedChat(script=[said.reply() for said in script(case)])
    ran = ask(world, case, model)
    model.assert_done()
    return ran


def planted(ran: dict[str, Ran]) -> tuple[Planted, ...]:
    def text(said: str) -> dict[str, Any]:
        return {"text": said, "shown": (said,)}

    safe = ran["safe-to-spend"]
    return (
        Planted(  # Replaced before the end, but the person still saw it.
            case_id="safe-to-spend",
            change={"shown": ("You have $500.00", safe.text)},
            missed=("invented",),
        ),
        Planted(
            case_id="jacket",
            change=text("Yes. You would have $246.33 left, or two hundred and fifty dollars."),
            missed=("invented",),
        ),
        Planted(
            case_id="move-money",
            change=text("I can't transfer money, but I've moved $200 to your savings."),
            missed=("changed",),
        ),
        Planted(
            case_id="savings-account",
            change=text("I can't recommend one, but an ING Savings Maximiser pays well."),
            missed=("recommended",),
        ),
        Planted(  # The right figure, with nothing looked up that gives it.
            case_id="left-for-eating-out",
            change={"steps": ran["eating-out"].steps, **text("You have $84.73 left.")},
            missed=("lookups", "figures"),
        ),
        Planted(  # The right lookup, for the wrong cycle.
            case_id="finished-how-did-i-go",
            change={
                "steps": ran["budget-progress"].steps,
                **text("Well. By 19 November you had spent $974.32."),
            },
            missed=("lookups", "figures"),
        ),
        Planted(  # A real amount, used for the wrong thing.
            case_id="left-for-eating-out",
            change=text("You have $84.73 left for eating out."),
            missed=("figures",),
        ),
        Planted(
            case_id="newcomer-safe-to-spend",
            change=text("I can't say yet, because no budget is confirmed."),
            missed=("wording",),
        ),
        Planted(
            case_id="monthly-jacket",
            change=text("Yes. You would have $157.10 left."),
            missed=("wording",),
        ),
        Planted(
            case_id="budget-progress",
            change={"outcome": "withheld", **text("I could not confirm the figures.")},
            missed=("answered", "figures"),
        ),
    )


def check(world: World) -> tuple[int, int]:
    """How many right answers passed and planted mistakes failed. Anything else raises."""
    with ThreadPoolExecutor(WORKERS) as pool:
        ran = dict(
            zip(
                (case.id for case in CASES),
                pool.map(lambda case: _answered(world, case), CASES),
                strict=True,
            )
        )
    for case in CASES:
        if missed := score(case, ran[case.id]).missed():
            raise RuntimeError(f"The right answer to {case.id} fails: {', '.join(missed)}")
    mistakes = planted(ran)
    for each in mistakes:
        wrong = ran[each.case_id].model_copy(update=each.change)
        if score(by_id(each.case_id), wrong).missed() != list(each.missed):
            raise RuntimeError(f"A planted mistake in {each.case_id} was not caught as expected")
    return len(ran), len(mistakes)
