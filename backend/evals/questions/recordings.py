"""Replay a paid run's answers on every push, with no key (decision 121).

Claude's replies are recorded and everything else runs for real: the lookups,
the rules, the figure check and the scorer. It fails when a recorded answer would
no longer be right. Whether each lookup is right is for its own tests.
"""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Literal

from budgie import llm
from budgie.model import Model
from budgie.testing import ScriptedChat

from ..shared.archive import ReplayError, load, save
from ..shared.asking import WORKERS
from . import report
from .cases import CASES, Case
from .report import Row
from .score import score
from .world import Said, World, ask, instructions

PATH = Path(__file__).parent / "recordings" / "questions.json"


class Kept(Model):
    case_id: str
    asked: tuple[str, ...]
    passed: bool
    replies: tuple[Said, ...]


class Archive(Model):
    version: Literal[1]
    source: Literal["live-development"]
    job: llm.Job
    instructions: str
    cases: tuple[Kept, ...]


def _asked(case: Case) -> tuple[str, ...]:
    return (*case.earlier, case.text)


def _best(rows: Sequence[Row]) -> Row:
    """The first that passed. Otherwise the first answer, so that a known miss is replayed too."""
    answered = [row for row in rows if row.ran.outcome == "answered"]
    if not answered:
        raise ReplayError("A question has no answer to keep")
    return next((row for row in answered if row.scores.passed), answered[0])


def keep(directory: Path, path: Path = PATH) -> Archive:
    """Turn a finished run into the recording, so that nothing is paid for twice."""
    found = report.load(directory / report.REPORT)
    if not found.complete:
        raise ReplayError("Only a complete run can be kept")
    rows = report.load_rows(directory)
    kept = []
    for case in CASES:
        best = _best([row for row in rows if row.case_id == case.id])
        kept.append(
            Kept(
                case_id=case.id,
                asked=_asked(case),
                passed=best.scores.passed,
                replies=best.ran.replies,
            )
        )
    archive = Archive(
        version=1,
        source="live-development",
        job=found.versions.job,
        instructions=found.versions.instructions,
        cases=tuple(kept),
    )
    save(path, archive)
    return archive


def replay(world: World, path: Path = PATH) -> bool:
    """Whether the recording was made with today's instructions. A failure raises.

    An older one still tests the lookups and the rules. Only a live run can test
    new instructions, so a change to them does not fail here (decision 173).
    """
    archive = load(path, Archive)
    if [(k.case_id, k.asked) for k in archive.cases] != [(c.id, _asked(c)) for c in CASES]:
        raise ReplayError("The questions changed since the recording")

    def one(item: tuple[Case, Kept]) -> None:
        case, kept = item
        model = ScriptedChat(script=[said.reply() for said in kept.replies])
        try:
            ran = ask(world, case, model)
            model.assert_done()
        except AssertionError:
            raise ReplayError(f"{case.id} asked for more or fewer replies than it has") from None
        scores = score(case, ran)
        if scores.passed != kept.passed:
            missed = ", ".join(scores.missed()) or "nothing"
            raise ReplayError(f"{case.id} no longer replays the same. It misses {missed}")

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(one, zip(CASES, archive.cases, strict=True)))
    return archive.instructions == instructions(world.engine)
