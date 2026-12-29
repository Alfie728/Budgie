"""`budgie demo` and the date it uses, through the command line."""

import json
from collections.abc import Iterator
from datetime import date

import pytest
from sqlalchemy import Engine, make_url
from sqlalchemy.orm import Session

from budgie import accounts, categorise, cli, config, cycles, db, ledger, money


@pytest.fixture(autouse=True)
def synthetic(monkeypatch: pytest.MonkeyPatch, empty_database_url: str) -> None:
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    monkeypatch.setenv("BUDGIE_DATABASE_URL_SYNTHETIC", empty_database_url)
    monkeypatch.setenv("BUDGIE_AS_OF", "2026-11-25")
    # A fresh clone has no keys, and no name or address.
    for name in ("ANTHROPIC_API_KEY", "BUDGIE_OWNER_NAME", "BUDGIE_OWNER_ADDRESS"):
        monkeypatch.setenv(name, "")


@pytest.fixture
def demo_engine(empty_database_url: str) -> Iterator[Engine]:
    engine = db.engine(empty_database_url)
    db.migrate(engine)
    yield engine
    engine.dispose()


@pytest.mark.parametrize(("persona", "count"), [("weekly", 7), ("fortnightly", 4), ("monthly", 1)])
def test_a_fresh_database_gets_a_person_with_a_confirmed_budget(
    demo_engine: Engine, persona: str, count: int
) -> None:
    today = date(2026, 11, 25)
    assert cli.main(["demo", "--persona", persona]) == 0
    with Session(demo_engine) as session:
        account = accounts.the_account(session)
        assert len(cycles.since_first(session, account, today)) == count
        assert not money.overview(session, account, today).missing
        assert ledger.as_of(session, account, today) == today
        assert all(row.category for row in ledger.movements(session, account))


def test_a_second_run_keeps_changes_and_a_reset_starts_again(
    demo_engine: Engine, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["demo"]) == 0
    with Session(demo_engine) as session:
        account = accounts.the_account(session)
        assert len(categorise.review(session, account, date(2026, 11, 25))) == 2
        row = ledger.movements(session, account)[-1]
        categorise.correct(session, account, row.id, "travel")
        session.commit()
        assert cli.main(["demo", "--persona", "weekly"]) == 0
        assert "RESET=1" in capsys.readouterr().out
        assert ledger.movements(session, account)[-1].category == "travel"
        session.commit()
    assert cli.main(["demo", "--persona", "weekly", "--reset"]) == 0
    with Session(demo_engine) as session:
        plan = money.plan(session, accounts.the_account(session), date(2026, 11, 25))
        assert plan and plan.cycle.settings.rhythm == "weekly"


def test_the_demo_never_touches_the_real_database(
    demo_engine: Engine, empty_database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Both addresses naming one database, spelled the same and differently, then the real profile.
    same = make_url(empty_database_url)
    for real in (same, same.set(host="another-name", username="someone", port=None)):
        monkeypatch.setenv("BUDGIE_DATABASE_URL_REAL", real.render_as_string(hide_password=False))
        assert cli.main(["demo", "--reset"]) == 2
    monkeypatch.setenv("BUDGIE_AS_OF", "")
    monkeypatch.setenv("BUDGIE_PROFILE", "real")
    assert cli.main(["demo", "--reset"]) == 2
    with Session(demo_engine) as session:
        assert not ledger.movements(session, accounts.the_account(session))


def test_a_date_outside_the_persons_history_is_refused(
    demo_engine: Engine, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BUDGIE_AS_OF", "2026-12-25")
    assert cli.main(["demo"]) == 2
    assert "2026-11-30" in capsys.readouterr().err


def test_the_api_description_needs_no_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BUDGIE_PROFILE", "neither")
    with pytest.raises(config.ConfigError):
        config.load()
    assert cli.main(["api-description"]) == 0
    assert "StreamEvent" in json.loads(capsys.readouterr().out)["components"]["schemas"]
