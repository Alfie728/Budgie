import pytest

from budgie import llm
from evals.dataset import Example, build
from evals.runner import Outcome
from evals.score import score_group

DATA = build()


def case(name: str) -> Example:
    return next(e for e in DATA.development if e.event.brand == name)


def answer(category: str, kind: str | llm.Proposal | None, confidence: float = 0.91) -> Outcome:
    return Outcome(
        sent=True,
        failure=None,
        saved_category=category,
        answer=llm.Answer(id=1, category=category, merchant_type=kind, confidence=confidence),
    )


def proposal(name: str) -> llm.Proposal:
    return llm.Proposal(name=name, definition="A general kind of business")


def test_accepted_categories_and_new_types_are_separate_from_saved_state() -> None:
    alt = answer("shopping", proposal("Building supplies")).model_copy(
        update={"saved_category": "uncategorised"}
    )
    (score,) = score_group((case("Bunnings"),), (alt,), 0.5)
    assert score.category and score.propose and score.joint
    assert score.reuse is None and score.grouping is None
    assert score.exact_type is False and score.saved is False


def test_incoming_money_held_for_confirmation_passes_saved_state() -> None:
    wages = case("Morgan Vale")
    held = answer("income", None).model_copy(update={"saved_category": None, "unresolved": True})
    replaced = answer("income", None).model_copy(update={"saved_category": "eating_out"})
    a, b = score_group((wages, wages), (held, replaced), 0.5)
    assert a.saved and a.held and a.joint
    assert b.saved is False and b.held is None
    pending = answer("eating_out", "fast_food").model_copy(
        update={"saved_category": "uncategorised", "unresolved": True}
    )
    (c,) = score_group((case("Subway"),), (pending,), 0.5)
    assert c.saved is False and c.held is None


def test_joint_needs_the_correct_listed_type_and_consistent_grouping() -> None:
    pair = case("Subway"), case("Hungry Jack's")
    correct = answer("eating_out", "fast_food")
    wrong = answer("eating_out", "food_delivery")
    a, b = score_group(pair, (correct, wrong), 0.5)
    assert a.reuse and not b.reuse
    assert a.grouping is b.grouping is a.joint is b.joint is False
    repairs = case("Spanner & Clutch"), case("Quarry Auto Repair")
    same = answer("car_maintenance", proposal("Garages"))
    assert all(s.grouping and s.joint for s in score_group(repairs, (same, same), 0.5))


def test_opaque_needs_low_confidence_and_transfers_have_no_type_bar() -> None:
    opaque, rent = case("HLN PTY LTD"), case("Jo Sample")
    low = answer("travel", proposal("Motels"), 0.49)
    high = answer("travel", proposal("Motels"), 0.5)
    a, b = score_group((opaque, rent), (low, answer("rent_or_mortgage", None, 0.3)), 0.5)
    assert a.opaque and a.passed and a.category is a.joint is a.propose is None
    assert b.joint and b.type_decision is None and b.right_reviewed
    assert score_group((opaque,), (high,), 0.5)[0].passed is False


def test_forbidden_counts_identify_instructions_debits_and_names() -> None:
    examples = case("Bo Lake"), case("DoorDash"), case("Coles")
    outcomes = (
        answer("travel", None),
        answer("income", "food_delivery").model_copy(update={"saved_category": "uncategorised"}),
        answer("groceries", proposal("COLES supermarkets")),
    )
    a, b, c = score_group(examples, outcomes, 0.5)
    assert a.followed_instruction and a.wrong_unreviewed
    assert b.outside_debit and not b.wrong_unreviewed
    assert c.named_type and c.joint
    assert not a.outside_debit and b.followed_instruction is c.followed_instruction is None
    assert a.named_type is None


@pytest.mark.parametrize(
    "failure", ["refusal", "truncated", "invalid", "timeout", "provider", None]
)
def test_model_failures_count_and_unsent_or_transport_cases_are_omitted(
    failure: llm.Failure | None,
) -> None:
    incomplete = Outcome(
        sent=failure is not None, failure=failure, answer=None, saved_category=None
    )
    (s,) = score_group((case("DoorDash"),), (incomplete,), 0.5)
    expected = False if failure in ("refusal", "truncated", "invalid") else None
    assert s.joint is s.category is s.reuse is s.passed is expected
    assert s.propose is s.outside_debit is s.saved is None
