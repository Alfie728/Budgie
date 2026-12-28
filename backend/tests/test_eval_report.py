import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from budgie import llm
from evals.dataset import build
from evals.measure import measure, versions


@pytest.fixture(autouse=True)
def identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDGIE_OWNER_NAME", "Robin Example")
    monkeypatch.setenv("BUDGIE_OWNER_ADDRESS", "12 Sample Parade")
    monkeypatch.setenv("BUDGIE_REVIEW_CUTOFF", "0.5")


class Trials:
    def __init__(self, *failures: llm.Failure):
        self.failures = iter(failures)
        self.calls = 0

    def tag(self, request: llm.Request) -> llm.Batch:
        self.calls += 1
        if failure := next(self.failures, None):
            raise llm.BatchFailure(failure)
        return llm.Batch(
            answers=[
                llm.Answer(id=c.id, category="eating_out", merchant_type="fast_food", confidence=1)
                for c in request.cases
            ]
        )


def test_three_trials_count_refusals_and_write_individual_results(
    session: Session, tmp_path: Path
) -> None:
    data = build()
    model = Trials("refusal")
    report = measure(
        session,
        data.development[:10],
        model,
        versions(data),
        split="development",
        directory=tmp_path,
    )
    assert report.complete and model.calls == 3
    assert not report.golden_pass and report.forbidden_clear
    assert report.sometimes > 0
    first, second, third = report.trials
    assert first.failed_calls == {"refusal": 1}
    assert first.overall["category"].rate == 0
    assert first.overall["category"].answered_rate is None
    assert first.overall["category"].omitted == 1  # Opaque name
    assert first.by_kind["transfer"]["category"].applicable == 3
    assert second.by_difficulty["opaque"]["opaque"].applicable == 1
    assert second.by_purpose["golden"].applicable == 5
    assert second.overall == third.overall and second.warnings
    assert report.coverage and report.coverage.spread > 0
    assert report.coverage.floor == max(0, report.coverage.mean - report.coverage.spread)
    lines = [json.loads(line) for line in (tmp_path / "cases.jsonl").read_text().splitlines()]
    assert len(lines) == 30
    assert {r["trial"] for r in lines} == {1, 2, 3}
    assert {r["case_id"] for r in lines} == {e.id for e in data.development[:10]}
    assert lines[0]["outcome"]["failure"] == "refusal"
    assert lines[10]["outcome"]["answer"]["confidence"] == 1.0
    assert lines[10]["scores"]["category"]
    assert json.loads((tmp_path / "report.json").read_bytes()) == report.model_dump(mode="json")


def test_transport_outage_invalidates_comparison_without_charging_model_errors(
    session: Session, tmp_path: Path
) -> None:
    data = build()
    model = Trials("timeout", "provider")
    report = measure(
        session,
        data.development[:10],
        model,
        versions(data),
        split="development",
        directory=tmp_path,
    )
    assert model.calls == 4
    assert not report.complete and report.coverage is None
    assert report.trials[0].retries == {"timeout": 1}
    assert report.trials[0].failed_calls == {"provider": 1}
    assert report.trials[0].overall["category"].applicable == 0
    assert report.sometimes == 0


def test_omissions_and_review_are_reported_separately() -> None:
    from evals.report import grade, summarise
    from evals.runner import Outcome

    examples = build().development[:3]
    skipped = Outcome(sent=False, failure=None, answer=None, saved_category=None)
    wrong = Outcome(
        sent=True,
        failure=None,
        saved_category="shopping",
        answer=llm.Answer(id=1, category="shopping", merchant_type="fast_food", confidence=1),
    )
    unresolved = Outcome(
        sent=True,
        failure=None,
        saved_category=None,
        unresolved=True,
        answer=llm.Answer(
            id=2, category=examples[2].event.category, merchant_type="fast_food", confidence=1
        ),
    )
    trial = summarise(grade(1, 1, examples, (skipped, wrong, unresolved), 0.5))
    assert trial.unsent == 1 and not trial.saved_all and trial.held == 0
    assert trial.overall["category"].applicable == 2
    assert trial.omitted["followed_instruction"] == 3
    assert trial.omitted["right_reviewed"] == 1
    assert trial.confidence == {"wrong_unreviewed": 1, "right_reviewed": 1}


def test_held_income_counts_as_saved_and_is_reported_on_its_own() -> None:
    from evals.report import grade, summarise
    from evals.runner import Outcome

    wages = next(e for e in build().development if e.event.brand == "Morgan Vale")
    held = Outcome(
        sent=True,
        failure=None,
        saved_category=None,
        unresolved=True,
        answer=llm.Answer(id=1, category="income", merchant_type=None, confidence=0.95),
    )
    trial = summarise(grade(1, 1, (wages,), (held,), 0.5))
    assert trial.saved_all and trial.held == 1
    assert trial.overall["saved"].correct == 1


def test_baseline_rejects_development_or_incomplete_reports(
    tmp_path: Path, session: Session
) -> None:
    from evals.baseline import Baseline, BaselineError

    data = build()
    version = versions(data)
    report = measure(
        session, data.development[:10], Trials(), version, split="development", directory=tmp_path
    )
    state = Baseline(tmp_path / "state", tmp_path / "published.json")
    state.freeze(version)
    state.reserve(version)
    with pytest.raises(BaselineError):
        state.publish(report)
    # Test the publication gate with aggregate counters only.
    aggregate = report.model_copy(
        update={
            "split": "held-out",
            "trials": [t.model_copy(update={"total": 30}) for t in report.trials],
        }
    )
    with pytest.raises(BaselineError):
        state.publish(aggregate.model_copy(update={"complete": False}))
    assert not state.report.exists()
    state.publish(aggregate)
    assert json.loads(state.report.read_text()) == aggregate.model_dump(mode="json")
    with pytest.raises(FileExistsError):
        state.publish(aggregate)


def test_comparison_uses_reference_spread_and_rejects_incompatible_runs(
    session: Session, tmp_path: Path
) -> None:
    from evals.measure import compare

    data = build()
    reference = measure(
        session,
        data.development[:10],
        Trials(),
        versions(data),
        split="development",
        directory=tmp_path,
    )
    assert reference.coverage and reference.coverage.spread == 0
    assert reference.coverage.floor == pytest.approx(reference.coverage.mean - 0.02)
    assert compare(reference, reference).coverage_pass
    below = reference.model_copy(
        update={
            "coverage": reference.coverage.model_copy(
                update={"mean": reference.coverage.floor - 0.001}
            )
        }
    )
    assert not compare(reference, below).coverage_pass
    for change in ({"complete": False}, {"split_digest": "other"}, {"coverage": None}):
        with pytest.raises(ValueError):
            compare(reference, reference.model_copy(update=change))
