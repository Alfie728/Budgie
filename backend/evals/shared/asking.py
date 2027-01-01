"""Ask a judge about many cases at once, and save each paid answer as it arrives."""

import json
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from budgie import llm
from budgie.model import Model

from ..runner import TRANSPORT

WORKERS = 8


def attempt[T, R](call: Callable[[T], R], item: T) -> R | llm.Failure:
    """Run a transport failure again once, as decision 133 does for the tagger."""
    failure: llm.Failure = "provider"
    for _ in range(2):
        try:
            return call(item)
        except llm.BatchFailure as error:
            failure = error.kind
            if failure not in TRANSPORT:
                break
    return failure


def ask_all[T: Model, R: Model](
    call: Callable[[T], R], items: Sequence[T], path: Path, **tags: object
) -> list[R]:
    """One answer for each item, in order. `call` turns a failure into an answer of its own."""
    answers = []
    path.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(WORKERS) as pool, path.open("a") as stream:
        for item, answer in zip(items, pool.map(call, items), strict=True):
            row = {**tags, "case": item.model_dump(), "opinion": answer.model_dump()}
            stream.write(json.dumps(row) + "\n")
            stream.flush()
            answers.append(answer)
    return answers
