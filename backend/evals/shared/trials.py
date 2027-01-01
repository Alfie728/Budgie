"""Three trials, and how a later run is compared with an earlier one (decision 135)."""

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from statistics import mean

from budgie.model import Model

# These two stay in the category report. The published baseline is tied to that
# file's exact contents, and a change there would end every comparison with it.
from ..report import TRIALS as TRIALS
from ..report import Coverage as Coverage

ROOT = Path(__file__).resolve().parents[2]


def code_digest() -> str:
    """Everything that could change a result, other than the model."""
    digest = hashlib.sha256()
    for folder in ("evals", "src/budgie", "migrations"):
        for path in sorted((ROOT / folder).rglob("*.py")):
            digest.update(path.relative_to(ROOT).as_posix().encode())
            digest.update(path.read_bytes())
    digest.update((ROOT / "uv.lock").read_bytes())
    return digest.hexdigest()


def files_digest(paths: Iterable[Path]) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.read_bytes())
    return digest.hexdigest()


def cases_digest(cases: Iterable[Model]) -> str:
    return hashlib.sha256("\n".join(c.model_dump_json() for c in cases).encode()).hexdigest()


def sometimes(passes: Mapping[str, Sequence[bool]]) -> list[str]:
    """The cases that passed in some trials and failed in others."""
    return [k for k, v in passes.items() if len(v) == TRIALS and any(v) and not all(v)]


def coverage(rates: Sequence[float]) -> Coverage | None:
    """The mean of three rates from 0 to 1, and how low a later mean may go."""
    if len(rates) != TRIALS:
        return None
    average, spread = mean(rates), max(rates) - min(rates)
    return Coverage(mean=average, spread=spread, floor=max(0, average - max(0.02, spread)))


class Comparison(Model):
    """A later run beside an earlier one. The floor always comes from the earlier run."""

    reference_floor: float
    mean: float
    coverage_pass: bool
    golden_pass: bool | None
    forbidden_clear: bool
    sometimes: int
