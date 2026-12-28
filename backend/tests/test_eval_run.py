from itertools import batched

import pytest
from sqlalchemy.orm import Session

from budgie import llm
from evals.dataset import build
from evals.runner import observe


@pytest.fixture(autouse=True)
def invented_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDGIE_OWNER_NAME", "Robin Example")
    monkeypatch.setenv("BUDGIE_OWNER_ADDRESS", "12 Sample Parade")


class Independent:
    def __init__(self) -> None:
        self.requests: list[llm.Request] = []

    def tag(self, request: llm.Request) -> llm.Batch:
        self.requests.append(request)
        return llm.Batch(
            answers=[
                llm.Answer(id=c.id, category="shopping", merchant_type="fast_food", confidence=1.0)
                for c in reversed(request.cases)
            ]
        )


def test_development_batches_start_fresh_and_persist_through_the_app(session: Session) -> None:
    data = build()
    fake = Independent()
    for batch in (data.development[:10], *batched(data.development, 10, strict=True)):
        outcomes = observe(session, batch, fake)
        assert len(outcomes) == 10
        for e, outcome in zip(batch, outcomes, strict=True):
            assert outcome.sent and outcome.answer and outcome.failure is None
            case = fake.requests[-1].cases[outcome.answer.id - 1]
            assert (case.merchant or case.payee or "").casefold() == e.event.brand.casefold()
            assert case.memo == (e.event.pair[1] if e.event.pair else None)
            assert outcome.saved_category == (None if e.event.amount_cents > 0 else "shopping")
    assert len(fake.requests) == 13
    assert fake.requests[0] == fake.requests[1]
    assert all(r.types == fake.requests[0].types for r in fake.requests)
    assert all(
        set(c.model_dump(exclude_none=True))
        <= {"id", "merchant", "location", "payee", "direction", "memo"}
        for r in fake.requests
        for c in r.cases
    )


def test_observe_keeps_unsent_rows_and_checked_answers_separate(session: Session) -> None:
    first, second = build().development[:2]
    held = first.model_copy(
        update={"event": first.event.model_copy(update={"description": "Robin Example"})}
    )
    model = llm.Scripted(
        [
            (
                [llm.Case(id=1, merchant="Cloud Boba")],
                llm.Batch(
                    answers=[
                        llm.Answer(
                            id=1, category="savings", merchant_type="tea_and_boba", confidence=0.9
                        )
                    ]
                ),
            )
        ]
    )
    skipped, answered = observe(session, (held, second), model)
    assert not skipped.sent and skipped.answer is None and skipped.failure is None
    assert answered.answer and answered.answer.category == "savings"
    assert answered.saved_category == "uncategorised"
    model.assert_done()


def test_noisy_merchant_cases_reach_the_tagger_with_only_their_name_and_location(
    session: Session,
) -> None:
    examples = [e for e in build().development if e.difficulty == "noisy"]
    expected = {
        "Direct Debit 006701  Ember Power (Eastport)": ("Ember Power", "Eastport"),
        "URBAN  PET SUPPLIES, CO (North Cove) Card xx7812": (
            "URBAN PET SUPPLIES, CO",
            "North Cove",
        ),
        "UBER *EATS Card ****4412": ("UBER *EATS", None),
        "OAK BISTRO (via Sq) Card xx4201": ("OAK BISTRO", None),
    }
    for description, (name, location) in expected.items():
        (example,) = [e for e in examples if e.event.description == description]
        fake = Independent()
        observe(session, (example,), fake)
        assert fake.requests[0].cases == [llm.Case(id=1, merchant=name, location=location)]


@pytest.mark.parametrize("failure", ["timeout", "provider", "refusal", "truncated", "invalid"])
def test_only_transport_errors_retry_once(session: Session, failure: llm.Failure) -> None:
    example = build().development[:1]
    cases = [llm.Case(id=1, merchant="Sample Diner")]
    reply = llm.Batch(
        answers=[llm.Answer(id=1, category="eating_out", merchant_type="fast_food", confidence=1)]
    )
    retry = failure in ("timeout", "provider")
    model = llm.Scripted([(cases, llm.BatchFailure(failure)), *([(cases, reply)] if retry else [])])
    (result,) = observe(session, example, model)
    model.assert_done()
    if retry:
        assert result.retried == failure and result.failure is None
        assert result.answer == reply.answers[0] and result.saved_category == "eating_out"
    else:
        assert result.retried is None and result.failure == failure and result.answer is None


def test_second_transport_failure_keeps_both_kinds(session: Session) -> None:
    cases = [llm.Case(id=1, merchant="Sample Diner")]
    model = llm.Scripted([(cases, TimeoutError()), (cases, llm.BatchFailure("provider"))])
    (result,) = observe(session, build().development[:1], model)
    model.assert_done()
    assert result.retried == "timeout" and result.failure == "provider"


def test_answer_key_and_ten_planted_mistakes_through_the_app(session: Session) -> None:
    from evals.harness import check

    assert check(session, build()) == (120, 110)
