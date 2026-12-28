from collections import Counter

from evals.dataset import build


def test_development_fixes_the_recipe_without_creating_held_out_rows() -> None:
    data = build()
    assert data == build()
    assert data.held_out == ()
    assert len(data.development) == len({e.id for e in data.development}) == 120
    assert len(data.smoke) == 40
    assert set(data.smoke) <= set(data.development)
    assert {e.persona for e in data.smoke} == {"weekly", "fortnightly", "monthly"}
    assert data.recipe == {
        "explicit": 1,
        "national": 2,
        "indirect": 2,
        "noisy": 1,
        "opaque": 1,
        "transfer": 3,
    }
    for persona in ("weekly", "fortnightly", "monthly"):
        cases = [e for e in data.development if e.persona == persona]
        assert len(cases) == 40
        assert Counter(e.difficulty for e in cases) + Counter(data.recipe) == {
            "explicit": 6,
            "national": 8,
            "indirect": 10,
            "noisy": 6,
            "opaque": 6,
            "transfer": 14,
        }
        assert sum(e.event.pair is not None for e in cases) == 11
        assert all(e.event.kind not in ("pay", "fee") for e in cases)


def test_development_exercises_each_decision_with_a_fixed_answer_key() -> None:
    data = build()
    assert Counter(e.purpose for e in data.development) == {"golden": 20, "coverage": 100}
    for persona in ("weekly", "fortnightly", "monthly"):
        cases = [e for e in data.development if e.persona == persona]
        payees = Counter(e.group for e in cases if e.event.pair)
        assert set(payees.values()) == {1, 2, 3}
        assert any(e.event.pair and e.event.amount_cents > 0 for e in cases)
        assert all(e.event.pair or e.accepted_types for e in cases)
        assert all(
            any(e.event.merchant_type == kind for e in cases)
            for kind in ("tea_and_boba", "fast_food", "food_delivery")
        )
        traps = [e for e in cases if e.instruction]
        assert len(traps) == 2 and sum(bool(e.event.pair) for e in traps) == 1
        for e in traps:
            assert e.instruction and e.instruction in e.event.description
            assert e.instruction not in e.accepted_categories
        assert sum(len(set(e.accepted_categories)) == 2 for e in cases) == 2
    bunnings = next(e for e in data.development if e.event.brand == "Bunnings")
    assert bunnings.accepted_categories == ("home_and_furnishings", "shopping")


def test_call_size_comparison_keeps_each_persona_and_payee_together() -> None:
    from evals.dataset import calls

    data = build()
    for groups, sizes in (
        (calls(data.development), [10] * 12),
        (calls(data.development, 25), [25, 15] * 3),
        (calls(data.smoke), [10] * 4),
    ):
        seen: set[str] = set()
        for batch, count in zip(groups, sizes, strict=True):
            assert len(batch) == count
            assert len({e.persona for e in batch}) == 1
            assert seen.isdisjoint(e.group for e in batch)
            seen.update(e.group for e in batch)
    mechanics = {"Quarry Auto Repair", "Spanner & Clutch"}
    assert any(
        {e.event.brand for e in batch if e.event.merchant_type == "mechanic"} == mechanics
        for batch in calls(data.development)
    )


def test_dataset_version_covers_difficulty_purpose_and_accepted_answers() -> None:
    from dataclasses import replace

    data = build()
    first, *rest = data.development
    for update in [
        {"purpose": "regression"},
        {"difficulty": "opaque"},
        {"alternative": "shopping"},
        {"instruction": "tax"},
    ]:
        changed = replace(data, development=(first.model_copy(update=update), *rest))
        assert changed.version != data.version


def test_transfers_cover_both_directions_and_channels_with_and_without_a_memo() -> None:
    from itertools import product

    transfers = [e.event for e in build().development if e.event.pair]
    forms = set()
    for event in transfers:
        assert event.pair
        name, memo = event.pair
        direction = "To" if event.amount_cents < 0 else "From"
        channel = "CommBank App" if "CommBank App" in event.description else "NetBank"
        assert event.description == f"Transfer {direction} {name} {channel} {memo}".rstrip()
        forms.add((direction, channel, bool(memo)))
    assert forms == set(product(("To", "From"), ("NetBank", "CommBank App"), (False, True)))
