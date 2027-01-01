"""Show the judge's verdicts to the owner, and keep the answers as labels (decision 158)."""

import json
import random
from collections.abc import Callable
from pathlib import Path

from pydantic import TypeAdapter

from budgie.model import Model

from .cases import by_id
from .report import Row
from .world import Exchange

PATH = Path(__file__).with_name("judge_labels.json")
PASSES = 5


class Label(Model):
    """What the judge saw and said, and whether the owner agrees."""

    case_id: str
    note: str
    earlier: tuple[Exchange, ...]
    question: str
    answer: str
    reason: str
    direct: bool
    agree: bool


_LABELS = TypeAdapter(list[Label])


def labels(path: Path = PATH) -> list[Label]:
    return _LABELS.validate_json(path.read_bytes()) if path.exists() else []


def _save(found: list[Label], path: Path) -> None:
    rows = [label.model_dump(mode="json") for label in found]
    path.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n")


def chosen(rows: list[Row], seed: str) -> list[Row]:
    """Every fail, and five random passes, which show what the judge let through."""
    judged = [row for row in rows if row.opinion and row.opinion.direct is not None]
    fails = [row for row in judged if row.opinion and not row.opinion.direct]
    passes = [row for row in judged if row.opinion and row.opinion.direct]
    return fails + random.Random(seed).sample(passes, min(PASSES, len(passes)))


def review(
    rows: list[Row],
    seed: str,
    path: Path = PATH,
    *,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
) -> int:
    """Ask about each one not answered yet. Each label is saved at once, so stopping is safe."""
    found = labels(path)
    done = {(label.case_id, label.answer) for label in found}
    # The same words in two trials are one answer to look at.
    waiting = list({(r.case_id, r.ran.text): r for r in chosen(rows, seed)}.items())
    waiting = [(key, row) for key, row in waiting if key not in done]
    added = 0
    for number, (_, row) in enumerate(waiting, 1):
        opinion = row.opinion
        assert opinion and opinion.direct is not None
        question = by_id(row.case_id).text
        say(f"\n{number} of {len(waiting)}")
        for before in row.ran.earlier:
            say(f"Earlier:  {before.question}\n          {before.answer}")
        say(f"Question: {question}\nAnswer:   {row.ran.text}")
        say(f"Judge:    {'direct' if opinion.direct else 'NOT direct'}. {opinion.reason}")
        while (reply := ask("Do you agree? y, n, or q to stop: ").strip().lower()) not in (
            "y",
            "n",
            "q",
        ):
            pass
        if reply == "q":
            break
        found.append(
            Label(
                case_id=row.case_id,
                note=row.ran.note,
                earlier=row.ran.earlier,
                question=question,
                answer=row.ran.text,
                reason=opinion.reason or "",
                direct=opinion.direct,
                agree=reply == "y",
            )
        )
        _save(found, path)
        added += 1
    return added
