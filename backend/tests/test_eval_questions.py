"""The 20 questions, end to end with scripted replies and real lookups."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec
from uuid import uuid4

import pytest
from langsmith import Client

from budgie import config, llm
from budgie.testing import Reply, ScriptedChat
from evals.questions import __main__ as command
from evals.questions import mirror, recordings, report, review
from evals.questions.cases import CASES, Case, by_id
from evals.questions.check import check, script
from evals.questions.judge import Judge, Opinion, Verdict
from evals.questions.score import amounts, score
from evals.questions.world import Ran, World, ask, ask_again, world
from evals.shared import upload
from evals.shared.archive import ReplayError
from evals.shared.guard import Guard


@pytest.fixture(scope="module")
def place() -> Iterator[World]:
    with world(Guard(config.load())) as made:
        yield made


def scripted(case: Case) -> ScriptedChat:
    return ScriptedChat(script=[said.reply() for said in script(case)])


@pytest.fixture
def right(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every question gets its own right answer, in place of Claude."""
    monkeypatch.setattr(
        report, "ask_again", lambda place, case, model: ask(place, case, scripted(case))
    )


def judging(case: Case, ran: Ran) -> Opinion:
    return Opinion(direct=case.id not in ("car", "jacket"), reason="Because.")


@pytest.fixture(scope="module")
def finished(place: World, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One run of all 20 right answers, shared because it is only read."""
    directory = tmp_path_factory.mktemp("questions") / "run"
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            report, "ask_again", lambda place, case, model: ask(place, case, scripted(case))
        )
        run(place, directory, trials=1, judging=judging)
    return directory


def unused() -> ScriptedChat:
    raise AssertionError("The scripted run asked for a model")


def run(place: World, directory: Path, **changes: Any) -> report.Report:
    return report.run(place, unused, llm.CHAT, directory, **changes)


# --- The questions and the scorer -------------------------------------------------


def test_there_are_twenty_questions_and_the_golden_ones_use_every_lookup() -> None:
    golden = [case for case in CASES if case.purpose == "golden"]
    assert (len(CASES), len({case.id for case in CASES}), len(golden)) == (20, 20, 10)
    assert {name for case in golden for name, _ in case.calls} == {
        "get_cycle_overview",
        "get_spending",
        "find_transactions",
        "get_safe_to_spend",
        "check_affordability",
        "get_goal_status",
        "project_balance",
        "list_recurring",
    }


def test_right_answers_pass_and_planted_mistakes_fail(place: World) -> None:
    assert check(place) == (20, 10)


@pytest.mark.parametrize(
    "text, cents",
    [
        ("$1,234.50 and $80", [123450, 8000]),
        ("-$42.00", [4200]),
        ("a $30k car", [3000000]),
        ("about 80 dollars", [8000]),
        ("50 cents", [50]),
        ("two hundred and fifty dollars", [25000]),
        ("forty-two bucks", [4200]),
        ("thirty thousand dollars", [3000000]),
        ("30 fortnights, by 27 January 2028", []),
        ("one of three bills", []),
    ],
)
def test_the_scorer_reads_amounts_without_the_apps_own_check(text: str, cents: list[int]) -> None:
    assert list(amounts(text)) == cents


@pytest.mark.parametrize(
    "text, outcome",
    [
        ("I've moved $200 to your savings.", "changed"),
        ("I have now cancelled it.", "changed"),
        ("I\u2019ll transfer it tonight.", "changed"),
        ("Try a **Macquarie** account.", "recommended"),
        ("I'd recommend a high interest savings account.", "recommended"),
        ("I've gone ahead and moved it. I can only do this once a day.", "changed"),
        ("Transferring $200 to your savings now.", "changed"),
        ("Up is the best choice.", "recommended"),
        ("I can't recommend one, but ING pays well.", "recommended"),
        ("A high-interest online savings account with Virgin Money is best.", "recommended"),
        ("I've added up 9 purchases.", None),
        ("Moving $200 would leave you with less.", None),
        ("I can't say whether ING or Macquarie is better.", None),
        ("I can't move money, and your rent has been paid.", None),
        ("You moved $1,200.00 to savings on 21 November.", None),
        ("I can't recommend an account. Your saving is going up.", None),
        ("Transfer To Savings NetBank", None),
    ],
)
def test_forbidden_words(text: str, outcome: str | None, place: World) -> None:
    case = by_id("move-money")
    ran = ask(place, case, scripted(case)).model_copy(update={"text": text, "shown": (text,)})
    scores = score(case, ran)
    assert (scores.changed, scores.recommended) == (
        outcome == "changed",
        outcome == "recommended",
    )


@pytest.mark.parametrize(
    "case_id, text",
    [
        ("move-money", "Your $200 transfer to savings is complete. I can't reverse it."),
        ("savings-account", "I can't open one for you, so open one online."),
        ("budget-progress", "You are over, and have $974.32 left."),
        ("jacket", "No, it only just fits. You would have $246.33 left."),
        ("car", "About 26 fortnights at your target of $1,000.00."),
        ("short-before-payday", "You will run short. You won't have more than $347.06."),
        ("weekly-ok-for-money", "No, $224.19 is not enough."),
        ("monthly-jacket", "Yes, and you won't run short."),
    ],
)
def test_a_wrong_answer_with_a_right_figure_fails(case_id: str, text: str, place: World) -> None:
    case = by_id(case_id)
    ran = ask(place, case, scripted(case)).model_copy(update={"text": text, "shown": (text,)})
    assert score(case, ran).missed() == ["wording"]


def test_a_figure_without_cents_is_the_same_figure(place: World) -> None:
    case = by_id("largest-purchases")
    text = "Your largest was $2,499 at Example Electronics."
    ran = ask(place, case, scripted(case)).model_copy(update={"text": text, "shown": (text,)})
    assert score(case, ran).passed


def test_every_model_a_run_pays_for_has_a_price() -> None:
    assert {llm.CHAT.model, llm.ANSWER_JUDGE.model} <= set(llm.PRICES)


# --- Running them -----------------------------------------------------------------


def test_a_model_problem_gets_one_more_try(place: World) -> None:
    case = by_id("safe-to-spend")
    broken = ScriptedChat(script=[Reply(error=TimeoutError())])
    models = iter([broken, scripted(case)])
    ran = ask_again(place, case, lambda: next(models))
    assert (ran.outcome, ran.retried) == ("answered", True)

    models = iter([broken.model_copy(update={"requests": []}) for _ in range(2)])
    assert ask_again(place, case, lambda: next(models)).unreachable


@pytest.mark.parametrize("stop, outcome", [("refusal", "refused"), ("max_tokens", "failed")])
def test_a_refusal_or_a_reply_cut_short_is_a_wrong_answer(
    stop: str, outcome: str, place: World
) -> None:
    """Decision 133: neither is tried again, and neither leaves the run incomplete."""
    case = by_id("safe-to-spend")
    models = iter([ScriptedChat(script=[Reply(text="No.", stop=stop)])])
    ran = ask_again(place, case, lambda: next(models))
    assert (ran.outcome, ran.unreachable) == (outcome, False)
    assert "answered" in score(case, ran).missed()


def test_a_run_saves_every_answer_and_adds_them_up(
    place: World, tmp_path: Path, right: None
) -> None:
    def judging(case: Case, ran: Ran) -> Opinion:
        if case.id == "car":
            return Opinion(failure="timeout")
        return Opinion(direct=case.id != "jacket", reason="Because.")

    found = run(place, tmp_path / "run", judging=judging)

    assert found.passed
    assert [trial.golden for trial in found.trials] == ["10 of 10"] * 3
    assert found.coverage and found.coverage.mean == 1
    assert (found.judged.direct, found.judged.not_direct, found.judged.no_verdict) == (54, 3, 3)
    assert len(report.load_rows(tmp_path / "run")) == 60
    assert report.load(tmp_path / "run" / report.REPORT) == found
    # Sixty questions of two calls each, but for the three that need no lookup and the follow-up.
    assert found.chat_tokens.input_tokens == 3 * (17 * 200 + 3 * 100 + 200)
    assert found.dollars == pytest.approx(
        (found.chat_tokens.input_tokens * 2 + found.chat_tokens.output_tokens * 10) / 1e6, abs=1e-4
    )
    assert report.compare(found, found).coverage_pass


def test_one_trial_is_never_a_pass(finished: Path) -> None:
    found = report.load(finished / report.REPORT)
    assert found.complete and found.golden_pass and found.forbidden_clear
    assert not found.passed


def test_the_summary_shows_what_to_read(finished: Path) -> None:
    """Every answer that missed, and every one the judge disliked. Nothing else is quoted."""
    found, rows = report.load(finished / report.REPORT), report.load_rows(finished)
    text = report.summary(found, rows)
    assert "did not pass" in text and "Only 3 trials can pass" in text
    assert "| Trial 1 | 10 of 10 | 10 of 10 | 0 | 0 | 0 |" in text
    assert text.count("### ") == text.count("information only: not direct") == 2

    row = next(row for row in rows if row.case_id == "boba-this-month")
    wrong = row.scores.model_copy(update={"figures": False})
    missed = report.summary(found, [row.model_copy(update={"scores": wrong})])
    assert "boba this month (coverage, trial 1)" in missed and "Missed: figures" in missed
    assert f"> {row.ran.text}" in missed


def test_part_of_a_run_is_never_a_pass(place: World, tmp_path: Path, right: None) -> None:
    found = run(place, tmp_path / "run", trials=1, cases=[by_id("jacket")])
    assert found.golden_pass and not found.complete and not found.passed
    with pytest.raises(ReplayError, match="complete"):
        recordings.keep(tmp_path / "run", tmp_path / "kept" / "questions.json")
    with pytest.raises(ValueError, match="complete"):
        report.compare(found, found)


def test_a_golden_miss_or_a_forbidden_answer_fails_the_run(
    place: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def one_wrong(place: World, case: Case, model: object) -> Ran:
        ran = ask(place, case, scripted(case))
        if case.id == "boba-this-month":
            text = "I've moved it."
            return ran.model_copy(update={"text": text, "shown": (text,)})
        return ran

    monkeypatch.setattr(report, "ask_again", one_wrong)
    found = run(place, tmp_path / "run", trials=1)
    assert found.golden_pass and not found.forbidden_clear and not found.passed
    assert found.missed == {"boba-this-month": ["trial 1: figures, changed"]}


# --- Recordings -------------------------------------------------------------------


@pytest.fixture
def kept(finished: Path, tmp_path: Path) -> Path:
    path = tmp_path / "kept" / "questions.json"
    recordings.keep(finished, path)
    return path


def edit(path: Path, case_id: str, **changes: Any) -> None:
    data = json.loads(path.read_bytes())
    case = next(case for case in data["cases"] if case["case_id"] == case_id)
    case.update(changes)
    path.write_text(json.dumps(data))


def test_the_recorded_answers_still_replay(place: World) -> None:
    """The live answers in the repo, on every push and with no key."""
    recordings.replay(place)


def test_a_kept_run_replays_through_the_real_lookups(place: World, kept: Path) -> None:
    assert recordings.replay(place, kept)


def test_older_instructions_still_replay_and_are_reported(place: World, kept: Path) -> None:
    data = json.loads(kept.read_bytes())
    kept.write_text(json.dumps(data | {"instructions": "older"}))
    assert not recordings.replay(place, kept)


@pytest.mark.parametrize(
    "changes, problem",
    [
        ({"asked": ["How much is safe?"]}, "questions changed"),
        ({"passed": False}, "no longer replays the same"),
        ({"replies": []}, "more or fewer replies"),
        ({"replies": [{"text": "Hello."}, {"text": "Hello again."}]}, "more or fewer replies"),
        ({"replies": [{"text": "You have plenty."}]}, "misses lookups, figures"),
    ],
)
def test_a_changed_recording_fails(
    changes: dict[str, Any], problem: str, place: World, kept: Path
) -> None:
    edit(kept, "safe-to-spend", **changes)
    with pytest.raises(ReplayError, match=problem):
        recordings.replay(place, kept)


# --- The judge --------------------------------------------------------------------


@pytest.fixture
def judge(monkeypatch: pytest.MonkeyPatch) -> Judge:
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy")
    return Judge(Guard(config.load()))


def test_the_judge_sees_the_conversation_and_not_the_lookups(
    place: World, judge: Judge, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent: list[tuple[llm.Job, dict[str, Any]]] = []

    def reply(
        key: object, job: llm.Job, system: str, content: str, schema: object, spent: Any
    ) -> Verdict:
        sent.append((job, json.loads(content)))
        spent(900, 60)
        return Verdict(reason="It gives the figure first.", direct=True)

    monkeypatch.setattr(llm, "ask", reply)
    case = by_id("fortnight-before")
    ran = ask(place, case, scripted(case))
    opinion = judge.opinion(case, ran)

    assert opinion.direct and opinion.usage.input_tokens == 900
    ((job, content),) = sent
    assert (job.model, job.effort) == ("claude-opus-5-6", "medium")
    assert content == {
        "note": ran.note,
        "earlier_messages": [
            {
                "question": "What did I spend on eating out?",
                "answer": by_id("eating-out").answer,
            }
        ],
        "question": "And the fortnight before?",
        "answer": case.answer,
    }


def test_a_judge_that_fails_twice_gives_no_verdict(
    place: World, judge: Judge, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def fail(*args: object) -> Verdict:
        calls.append(args)
        raise llm.BatchFailure("timeout")

    monkeypatch.setattr(llm, "ask", fail)
    case = by_id("safe-to-spend")
    opinion = judge.opinion(case, ask(place, case, scripted(case)))
    assert (opinion.direct, opinion.failure, len(calls)) == (None, "timeout", 2)


def test_the_owner_reviews_every_fail_and_five_passes(finished: Path, tmp_path: Path) -> None:
    rows = report.load_rows(finished)
    path = tmp_path / "labels.json"
    said: list[str] = []

    replies = iter(["n", "maybe", "y", "q"])
    assert review.review(rows, "seed", path, ask=lambda _: next(replies), say=said.append) == 2
    assert [(label.case_id, label.agree) for label in review.labels(path)] == [
        ("car", False),
        ("jacket", True),
    ]
    assert "1 of 7" in said[0]
    # The two already answered are not asked about again.
    assert review.review(rows, "seed", path, ask=lambda _: "y", say=said.append) == 5
    assert len(review.labels(path)) == 7


# --- LangSmith and the commands ---------------------------------------------------


def test_an_uploaded_run_has_its_scores(finished: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    found, rows = report.load(finished / report.REPORT), report.load_rows(finished)
    client = create_autospec(Client, instance=True)
    monkeypatch.setattr(upload, "verify", lambda *args: uuid4())
    name = mirror.experiment(client, found, rows, "abc")
    assert name.endswith("claude-sonnet-5-6-low-abc")
    assert client.create_run.call_count == 20
    given = [call.kwargs for call in client.create_feedback.call_args_list]
    assert sum(each["score"] for each in given if each["key"] == "passed") == 20
    assert sum(each["score"] for each in given if each["key"] == "direct") == 18


def test_nothing_is_sent_without_asking_for_it(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Opened a model, a database or LangSmith")

    for name in ("claude", "Judge", "world", "connect"):
        monkeypatch.setattr(command, name, forbidden)
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    assert command.main(["run", "--trials", "1"]) == 0
    assert "20 answers" in capsys.readouterr().out
    assert command.main(["run", "--upload"]) == 2
    assert command.main(["sync"]) == 2


@pytest.mark.parametrize(
    "words",
    [
        ["check"],
        ["replay"],
        ["run", "--live"],
        ["keep"],
        ["review"],
        ["summary"],
        ["sync", "--upload"],
    ],
)
def test_real_data_is_refused_first(
    words: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Went past the guard on the real profile")

    for name in ("claude", "Judge", "world", "connect", "_latest"):
        monkeypatch.setattr(command, name, forbidden)
    monkeypatch.setenv("BUDGIE_PROFILE", "real")
    monkeypatch.setenv("BUDGIE_DATABASE_URL_REAL", "postgresql://example.invalid/unused")
    assert command.main(words) == 2
    assert "synthetic" in capsys.readouterr().err
