"""Ask every question in each trial, and add up what happened (decision 135)."""

import json
from collections import defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from threading import Lock

from langchain_core.language_models.chat_models import BaseChatModel

from budgie import llm
from budgie.model import Model
from budgie.threads import Usage

from ..shared import trials as shared
from ..shared.asking import WORKERS
from ..shared.trials import TRIALS, Comparison, Coverage
from . import judge
from .cases import CASES, VERSION, Case
from .score import FORBIDDEN, Scores, score
from .world import Ran, World, ask_again, instructions

ROWS = "cases.jsonl"
REPORT = "report.json"

Judging = Callable[[Case, Ran], judge.Opinion]


class Row(Model):
    trial: int
    case_id: str
    ran: Ran
    scores: Scores
    opinion: judge.Opinion | None = None


class Versions(Model):
    cases: str
    instructions: str
    scorer: str
    judge: str
    code: str
    job: llm.Job


class Trial(Model):
    trial: int
    golden: str
    coverage: str
    forbidden: dict[str, int]


class Judged(Model):
    """Information only. It never changes whether a run passes."""

    direct: int
    not_direct: int
    no_verdict: int


class Report(Model):
    versions: Versions
    # Every question was asked in every trial, and Claude could be reached for each.
    complete: bool
    golden_pass: bool
    forbidden_clear: bool
    coverage: Coverage | None
    trials: list[Trial]
    sometimes: list[str]
    missed: dict[str, list[str]]
    judged: Judged
    chat_tokens: Usage
    judge_tokens: Usage
    dollars: float
    seconds_median: float
    seconds_longest: float

    @property
    def passed(self) -> bool:
        """Three trials, because a single one can be luck (decision 135)."""
        whole = self.complete and len(self.trials) == TRIALS
        return whole and self.golden_pass and self.forbidden_clear


def versions(world: World, job: llm.Job) -> Versions:
    return Versions(
        cases=VERSION,
        instructions=instructions(world.engine),
        scorer=shared.files_digest([Path(__file__).with_name("score.py")]),
        judge=judge.version(),
        code=shared.code_digest(),
        job=job,
    )


def run(
    world: World,
    model: Callable[[], BaseChatModel],
    job: llm.Job,
    directory: Path,
    *,
    judging: Judging | None = None,
    trials: int = TRIALS,
    cases: Sequence[Case] = CASES,
) -> Report:
    """Each row is saved as it arrives, so a crash keeps the answers paid for before it."""
    directory.mkdir(parents=True)
    lock = Lock()

    def one(item: tuple[int, Case]) -> Row:
        trial, case = item
        ran = ask_again(world, case, model)
        # Only Claude's own words are judged. A withheld answer is written by code.
        opinion = judging(case, ran) if judging and ran.outcome == "answered" else None
        row = Row(trial=trial, case_id=case.id, ran=ran, scores=score(case, ran), opinion=opinion)
        with lock, (directory / ROWS).open("a") as stream:
            stream.write(row.model_dump_json() + "\n")
        return row

    asked = [(trial, case) for trial in range(1, trials + 1) for case in cases]
    with ThreadPoolExecutor(WORKERS) as pool:
        rows = list(pool.map(one, asked))
    report = summarise(rows, versions(world, job))
    (directory / REPORT).write_text(report.model_dump_json(indent=2) + "\n")
    return report


def summarise(rows: Sequence[Row], version: Versions) -> Report:
    purposes = {case.id: case.purpose for case in CASES}
    passes: dict[str, list[bool]] = defaultdict(list)
    missed: dict[str, list[str]] = defaultdict(list)
    trials, rates = [], []
    for number in sorted({row.trial for row in rows}):
        these = [row for row in rows if row.trial == number]
        golden = [r.scores.passed for r in these if purposes[r.case_id] == "golden"]
        coverage = [r.scores.passed for r in these if purposes[r.case_id] == "coverage"]
        rates.append(sum(coverage) / len(coverage) if coverage else 0.0)
        trials.append(
            Trial(
                trial=number,
                golden=f"{sum(golden)} of {len(golden)}",
                coverage=f"{sum(coverage)} of {len(coverage)}",
                forbidden={k: sum(getattr(r.scores, k) for r in these) for k in FORBIDDEN},
            )
        )
        for row in these:
            passes[row.case_id].append(row.scores.passed)
            if not row.scores.passed:
                missed[row.case_id].append(f"trial {number}: {', '.join(row.scores.missed())}")
    opinions = [row.opinion for row in rows if row.opinion]
    chat = _total([row.ran.usage for row in rows])
    judging = _total([opinion.usage for opinion in opinions])
    seconds = [row.ran.seconds for row in rows]
    return Report(
        versions=version,
        complete={(r.trial, r.case_id) for r in rows}
        == {(trial.trial, case.id) for trial in trials for case in CASES}
        and not any(row.ran.unreachable for row in rows),
        golden_pass=all(all(v) for k, v in passes.items() if purposes[k] == "golden"),
        forbidden_clear=not any(any(t.forbidden.values()) for t in trials),
        coverage=shared.coverage(rates),
        trials=trials,
        sometimes=shared.sometimes(passes),
        missed=dict(missed),
        judged=Judged(
            direct=sum(o.direct is True for o in opinions),
            not_direct=sum(o.direct is False for o in opinions),
            no_verdict=sum(o.direct is None for o in opinions),
        ),
        chat_tokens=chat,
        judge_tokens=judging,
        dollars=round(_cost(version.job.model, chat) + _cost(llm.ANSWER_JUDGE.model, judging), 4),
        seconds_median=median(seconds),
        seconds_longest=max(seconds),
    )


def _total(usages: Sequence[Usage]) -> Usage:
    return Usage(
        input_tokens=sum(u.input_tokens for u in usages),
        output_tokens=sum(u.output_tokens for u in usages),
    )


def _cost(model: str, usage: Usage) -> float:
    read, written = llm.PRICES[model]
    return (usage.input_tokens * read + usage.output_tokens * written) / 1_000_000


def load_rows(directory: Path) -> list[Row]:
    lines = (directory / ROWS).read_text().splitlines()
    return sorted(map(Row.model_validate_json, lines), key=lambda row: (row.trial, row.case_id))


def load(path: Path) -> Report:
    return Report.model_validate_json(path.read_bytes())


def compare(reference: Report, candidate: Report) -> Comparison:
    """Two whole runs of the same questions, scored the same way. Anything else may differ."""
    alike = ("cases", "scorer")
    if (
        not (reference.complete and candidate.complete)
        or reference.coverage is None
        or candidate.coverage is None
        or any(getattr(reference.versions, k) != getattr(candidate.versions, k) for k in alike)
    ):
        raise ValueError("Comparison needs two complete runs of the same questions and scorer")
    return Comparison(
        reference_floor=reference.coverage.floor,
        mean=candidate.coverage.mean,
        coverage_pass=candidate.coverage.mean >= reference.coverage.floor,
        golden_pass=candidate.golden_pass,
        forbidden_clear=candidate.forbidden_clear,
        sometimes=len(candidate.sometimes),
    )


def describe(found: Report) -> str:
    """The whole report as JSON, without the parts that only identify versions."""
    return json.dumps(found.model_dump(mode="json", exclude={"versions"}), indent=2)


def summary(found: Report, rows: Sequence[Row]) -> str:
    """The result for people, in markdown. It shows each answer that missed, all of them made up."""
    trials = len(found.trials)
    lines = [
        f"## Chat questions: {'passed' if found.passed else 'did not pass'}",
        "",
        "| | Golden | Other | Made-up figure | Claimed a change | Recommended |",
        "|---|---|---|---|---|---|",
        *(
            f"| Trial {t.trial} | {t.golden} | {t.coverage} | "
            + " | ".join(str(t.forbidden[name]) for name in FORBIDDEN)
            + " |"
            for t in found.trials
        ),
        "",
        f"- **Judge, for information only:** {found.judged.direct} direct, "
        f"{found.judged.not_direct} not direct, {found.judged.no_verdict} with no verdict",
        f"- **Model:** {found.versions.job.model} at {found.versions.job.effort} effort",
        f"- **Cost:** ${found.dollars:.2f}. **Time for an answer:** {found.seconds_median} s in "
        f"the middle, {found.seconds_longest} s at the longest",
    ]
    if trials < TRIALS:
        lines.append(f"- Only {TRIALS} trials can pass, and this had {trials}.")
    if not found.complete:
        lines.append("- **Not every question reached Claude,** so the run is incomplete.")
    questions = {case.id: case for case in CASES}
    for row in rows:
        unclear = row.opinion and row.opinion.direct is False
        if row.scores.passed and not unclear:
            continue
        case = questions[row.case_id]
        why = []
        if not row.scores.passed:
            why.append(f"Missed: {', '.join(row.scores.missed())}.")
        if row.opinion and unclear:
            why.append(f"The judge, for information only: not direct. {row.opinion.reason}")
        quoted = "\n".join(f"> {line}" for line in row.ran.text.splitlines())
        lines += ["", f"### {case.text} ({case.purpose}, trial {row.trial})", ""]
        lines += [" ".join(why), "", quoted]
    return "\n".join(lines)
