"""Offline histories and scripted setup (decision 120)."""

from datetime import date
from pathlib import Path

import pytest

from budgie import cli, synth
from budgie.cycles.calendar import Rhythm


def test_default_keeps_the_friday_history_and_plants_brand_type_pair_and_schedule() -> None:
    default = synth.generate(7, profile="synthetic")
    assert default == synth.generate(7, profile="synthetic", persona="fortnightly")
    tea = [e for e in default.answer_key if e.merchant_type == "tea_and_boba"]
    assert len({e.brand for e in tea}) > 10 and all(e.category == "eating_out" for e in tea)
    rent = next(e for e in default.answer_key if e.category == "rent_or_mortgage")
    assert rent.pair == ("Example Realty", "rent") and rent.schedule == "fortnightly"
    assert all(e.brand and e.category for e in default.answer_key)


def test_weekly_pay_two_cafe_branches_and_same_payee_with_two_purposes() -> None:
    files = synth.generate(7, profile="synthetic", persona="weekly")
    events = files.answer_key
    cafe = [e for e in events if e.merchant_type == "cafe"]
    assert len({e.brand for e in cafe}) == 1 and len({e.description for e in cafe}) == 2
    assert {e.pair for e in events if e.brand == "Jo Sample"} == {
        ("Jo Sample", "rent"),
        ("Jo Sample", "dinner"),
    }
    assert len([e for e in events if e.schedule == "quarterly"]) == 8
    assert len([e for e in events if e.label == "bonus"]) == 1
    assert len([e for e in events if e.category == "groceries"]) == 52
    assert len([e for e in events if e.label == "meal"]) == 52
    assert len(files.statements) == 24


def test_month_end_pay_changes_and_a_refund_posts_in_the_next_budget() -> None:
    events = synth.generate(7, profile="synthetic", persona="monthly").answer_key
    pay = [e for e in events if e.schedule == "monthly" and e.category == "income"]
    assert len(pay) == 24 and len({e.amount_cents for e in pay}) == 2
    assert [e.posted_date.day for e in pay[:4]] == [31, 31, 28, 31]
    assert {e.merchant_type for e in events} >= {"rideshare", "registration"}
    purchase, refund = [e for e in events if e.category == "shopping"]
    assert purchase.amount_cents == -refund.amount_cents < 0
    assert purchase.posted_date.month != refund.posted_date.month


@pytest.mark.parametrize("persona", ["weekly", "monthly"])
def test_persona_command_uses_the_same_seed_and_as_of_cut(
    persona: Rhythm, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    day = date(2026, 3, 2)
    full = synth.generate(7, profile="synthetic", persona=persona)
    cut = synth.generate(7, day, profile="synthetic", persona=persona)
    assert cut.answer_key == [e for e in full.answer_key if e.posted_date <= day]
    assert cut.statements == full.statements[:15]
    args = [
        "synth",
        "--out",
        str(tmp_path),
        "--seed",
        "7",
        "--persona",
        persona,
        "--as-of",
        day.isoformat(),
    ]
    assert cli.main(args) == 0
    assert {f.name: f.read_bytes() for f in tmp_path.iterdir()} == cut.files()
    monkeypatch.setenv("BUDGIE_PROFILE", "real")
    monkeypatch.setenv("BUDGIE_DATABASE_URL_REAL", "unused")
    assert cli.main(args) == 2
    with pytest.raises(synth.RealProfileRefused):
        synth.generate(7, profile="real", persona=persona)
