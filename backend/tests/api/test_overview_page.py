"""The Overview page. Expected figures are worked out by hand from the synthetic files."""

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from budgie import categorise, ledger, money, recurring, synth
from budgie.cycles.calendar import Rhythm

MONDAY = date(2026, 3, 2)
CONFIRMED = date(2026, 11, 16)
TODAY = date(2026, 11, 25)
PAY = "Salary Sample Studio"
SHOP = "Sample Shop"


@pytest.fixture(autouse=True)
def invented_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDGIE_OWNER_NAME", "Robin Example")
    monkeypatch.setenv("BUDGIE_OWNER_ADDRESS", "12 Sample Parade")


def persona(session: Session, account: int, name: Rhythm) -> None:
    for day in (CONFIRMED, TODAY):
        files = synth.generate(7, day, profile="synthetic", persona=name)
        ledger.import_file(session, account, files.export, received_on=day)
        session.commit()
        if day == CONFIRMED:
            synth.setup(session, account, name, day)
            session.commit()
    categorise.run(session, account)
    session.commit()


def get(client: TestClient, path: str) -> dict[str, Any]:
    response = client.get(f"/api/panel/overview/{path}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def lines(body: dict[str, Any]) -> dict[str, tuple[int, int, int]]:
    return {r["slug"]: (r["budget"], r["actual"], r["difference"]) for r in body["lines"]}


# The same hand-worked figures as `tests/synth/test_setup.py`.
EXPECTED: dict[Rhythm, dict[str, Any]] = {
    "weekly": {
        "dates": ("2026-11-23", "2026-11-30"),
        "lines": {
            "rent_or_mortgage": (40000, 40000, 0),
            "groceries": (14000, 0, 14000),
            "eating_out": (9000, 522, 8478),
            "utilities": (4000, 0, 4000),
            "other": (0, 0, 0),
        },
        "saved": (35000, 35000),
        "safe": 22478,
        "cash": (1283837, 0),
    },
    "fortnightly": {
        "dates": ("2026-11-20", "2026-12-04"),
        "lines": {
            "rent_or_mortgage": (78000, 78000, 0),
            "fitness": (2990, 1495, 1495),
            "groceries": (25000, 6322, 18678),
            "eating_out": (30000, 12648, 17352),
            "subscriptions": (4000, 0, 4000),
            "other": (0, 0, 0),
        },
        "saved": (115000, 100000),
        "safe": 41600,
        "cash": (35619, 0),
    },
    "monthly": {
        "dates": ("2026-10-31", "2026-11-30"),
        "lines": {
            "rent_or_mortgage": (150000, 150000, 0),
            "rideshare_and_taxi": (18000, 10290, 7710),
            "car_insurance_and_registration": (4500, 54000, -49500),
            "shopping": (10000, -9000, 19000),
            "other": (0, 0, 0),
        },
        "saved": (151773, 130000),
        "safe": 34210,
        "cash": (-10000, 20000),
    },
}


@pytest.mark.parametrize("name", ["weekly", "fortnightly", "monthly"])
def test_the_current_cycle_shows_the_domains_own_figures(
    session: Session, account_id: int, client: Any, name: Rhythm
) -> None:
    persona(session, account_id, name)
    body = get(client(TODAY), "current")
    expected = EXPECTED[name]
    assert (body["kind"], body["status"]) == ("budget", "current")
    assert (body["start"], body["end"]) == expected["dates"]
    assert lines(body) == expected["lines"]
    assert (body["saved"], body["target"]) == expected["saved"]
    assert body["safe_to_spend"]["remaining"] == expected["safe"]
    assert (body["cash"]["balance"], body["cash"]["gap"]) == expected["cash"]
    assert (body["as_of"], body["withheld"]) == ("2026-11-25", [])
    domain = money.overview(session, account_id, TODAY)
    assert domain.safe_to_spend and domain.projection
    assert body["safe_to_spend"]["remaining"] == domain.safe_to_spend.remaining
    assert body["cash"] == domain.projection.model_dump(mode="json")


CHOICES = money.Choices(income=180000, amounts={"uncategorised": 30000})


def confirm(session: Session, account: int, day: date) -> None:
    for item in recurring.detect(session, account, day).items:
        recurring.confirm(session, account, item)
    draft = money.propose(session, account, day, CHOICES)
    selection = money.Selection(target=10000, buffer=10000)
    money.confirm(session, account, money.review(draft, selection))
    session.commit()


# Pay every second Monday, and one shop a week.
FORTNIGHTLY = [(d, PAY, 180000) for d in range(-56, 15, 14)]
SHOPPING = [(d, SHOP, -10000 - d) for d in range(-54, 14, 7)]


def test_a_finished_cycle_keeps_its_table_and_never_says_what_is_left(
    session: Session, account_id: int, client: Any, upload: Any
) -> None:
    upload(FORTNIGHTLY + SHOPPING, received=MONDAY + timedelta(days=15))
    confirm(session, account_id, MONDAY)
    finished = get(client(MONDAY + timedelta(days=15)), "2026-03-02")
    assert (finished["status"], finished["through"]) == ("finished", "2026-03-15")
    # Two shops fell in the cycle: 2 Mar + 2 days and + 9 days.
    assert lines(finished)["uncategorised"] == (30000, 20011, 9989)
    assert (finished["safe_to_spend"], finished["cash"], finished["withheld"]) == (None, None, [])
    assert finished["next"] == "2026-03-16"
    assert get(client(MONDAY + timedelta(days=15)), "2026-03-16")["next"] is None


def test_a_cycle_newer_than_the_data_says_so_instead_of_showing_zero(
    session: Session, account_id: int, client: Any, upload: Any
) -> None:
    upload(FORTNIGHTLY + SHOPPING, received=MONDAY + timedelta(days=15))
    confirm(session, account_id, MONDAY)
    body = get(client(MONDAY + timedelta(days=30)), "current")
    assert (body["kind"], body["start"]) == ("no_data", "2026-03-30")
    assert (body["as_of"], body["newest"], body["through"]) == ("2026-03-17", "2026-03-16", None)
    assert "lines" not in body


def test_the_as_of_date_is_the_day_a_newer_export_arrived(client: Any, upload: Any) -> None:
    empty = get(client(MONDAY), "current")
    assert (empty["kind"], empty["as_of"], empty["newest"]) == ("no_data", None, None)
    # Three quiet days before the upload are not three days of missing data.
    upload([(0, SHOP, -500), (1, SHOP, -600)], received=MONDAY + timedelta(days=4))
    body = get(client(MONDAY + timedelta(days=9)), "current")
    assert (body["as_of"], body["newest"], body["through"]) == (
        "2026-03-06",
        "2026-03-03",
        "2026-03-06",
    )
    # An older file uploaded later does not make the figures look fresher.
    upload([(0, SHOP, -500)], received=MONDAY + timedelta(days=8), closing=200600)
    assert get(client(MONDAY + timedelta(days=9)), "current")["as_of"] == "2026-03-06"


def test_a_later_export_with_no_newer_rows_still_moves_the_as_of_date(
    client: Any, upload: Any
) -> None:
    upload([(0, SHOP, -500)], received=MONDAY)
    # The bank added an earlier purchase, and the days since have been quiet.
    upload([(-1, SHOP, -700), (0, SHOP, -500)], received=MONDAY + timedelta(days=6))
    body = get(client(MONDAY + timedelta(days=9)), "current")
    assert (body["as_of"], body["newest"]) == ("2026-03-08", "2026-03-02")


def test_a_reserve_line_names_dates_missing_before_this_cycle(
    session: Session, account_id: int, client: Any
) -> None:
    today = date(2026, 11, 30)
    for day in (CONFIRMED, today):
        export = synth.generate(7, day, profile="synthetic", persona="monthly").export
        rows = export.decode().splitlines(keepends=True)
        kept = [row for row in rows if not row.startswith('"22/11/2026"')]
        assert len(rows) - len(kept) == (day == today)
        ledger.import_file(session, account_id, "".join(kept).encode(), received_on=day)
        session.commit()
        if day == CONFIRMED:
            synth.setup(session, account_id, "monthly", day)
            session.commit()
    categorise.run(session, account_id)
    session.commit()
    body = get(client(today), "current")
    assert (body["start"], body["gaps"]) == ("2026-11-30", [])
    (reserve,) = [row for row in body["lines"] if row["kind"] == "reserve"]
    assert reserve["actual"] == 0
    assert reserve["gaps"] == [{"after": "2026-11-18", "before": "2026-11-24"}]


def test_missing_dates_withhold_what_is_left_and_are_named(
    session: Session, account_id: int, client: Any, upload: Any
) -> None:
    upload(FORTNIGHTLY[:-1] + [r for r in SHOPPING if r[0] < 5], received=MONDAY)
    confirm(session, account_id, MONDAY)
    # The next export starts after a purchase that neither file holds.
    upload([(10, SHOP, -700)], received=MONDAY + timedelta(days=11), closing=150000)
    body = get(client(MONDAY + timedelta(days=11)), "current")
    assert body["gaps"] == [{"after": "2026-03-04", "before": "2026-03-12"}]
    assert body["safe_to_spend"] is None and body["cash"] is None
    assert body["withheld"] == ["gap"]


@pytest.mark.parametrize(
    ("rhythm", "first", "earlier"),
    [
        # Weeks run Monday to Sunday, and the budget starts on Monday 2 March.
        ("weekly", "2026-03-02", ["2026-02-23", "2026-02-16"]),
        ("fortnightly", "2026-03-02", ["2026-02-16", "2026-02-02"]),
    ],
)
def test_cycles_before_the_first_budget_are_counted_back_from_payday(
    session: Session,
    account_id: int,
    client: Any,
    upload: Any,
    rhythm: Rhythm,
    first: str,
    earlier: list[str],
) -> None:
    step = 7 if rhythm == "weekly" else 14
    upload([(d, PAY, 180000) for d in range(-56, 1, step)] + SHOPPING[:8], received=MONDAY)
    confirm(session, account_id, MONDAY)
    app = client(MONDAY)
    assert get(app, "current")["start"] == first
    found = []
    body = get(app, "current")
    for _ in earlier:
        body = get(app, body["previous"])
        found.append(body["start"])
        assert (body["kind"], body["basis"]) == ("spending", "budget")
        assert "safe_to_spend" not in body and "target" not in body
    assert found == earlier


def test_month_end_pay_counts_back_through_short_months(
    session: Session, account_id: int, client: Any
) -> None:
    persona(session, account_id, "monthly")
    app = client(TODAY)
    starts = ["current"]
    for _ in range(9):
        starts.append(get(app, starts[-1])["previous"])
    # The payday is the 31st, or the last day of a shorter month.
    assert starts[1:] == [
        "2026-09-30",
        "2026-08-31",
        "2026-07-31",
        "2026-06-30",
        "2026-05-31",
        "2026-04-30",
        "2026-03-31",
        "2026-02-28",
        "2026-01-31",
    ]


def test_spending_before_a_budget_leaves_out_pay_and_savings(client: Any, upload: Any) -> None:
    upload([*FORTNIGHTLY[:5], (-10, SHOP, -4000), (-9, f"Refund {SHOP}", 1500)], received=MONDAY)
    body = get(client(MONDAY), "2026-02-16")
    assert body["basis"] == "payday"
    # The refund's purpose is unknown, so only the purchase is counted.
    assert body["lines"] == [{"slug": "uncategorised", "name": "Uncategorised", "spent": 4000}]
    assert body["total"] == 4000


def test_no_known_payday_falls_back_to_calendar_months(client: Any, upload: Any) -> None:
    upload([(-40, SHOP, -2000), (-3, SHOP, -3000), (0, SHOP, -4000)], received=MONDAY)
    app = client(MONDAY)
    body = get(app, "current")
    assert (body["basis"], body["start"], body["end"]) == ("calendar", "2026-03-01", "2026-04-01")
    assert (body["total"], body["previous"]) == (4000, "2026-02-01")
    january = get(app, "2026-01-01")
    assert (january["total"], january["previous"]) == (2000, None)
    # The history starts partway through January, and there is none before it.
    assert (january["data_from"], body["data_from"]) == ("2026-01-21", None)
    assert app.get("/api/panel/overview/2025-12-01").status_code == 404


def test_earlier_cycles_follow_the_largest_pay_even_when_a_smaller_one_is_confirmed(
    session: Session, account_id: int, client: Any, upload: Any
) -> None:
    side = [(d, "Salary Example Cafe", 20000) for d in range(-53, 1, 7)]
    upload(FORTNIGHTLY[:5] + side, received=MONDAY)
    for item in recurring.detect(session, account_id, MONDAY).items:
        if item.amount == 20000:
            recurring.confirm(session, account_id, item)
    session.commit()
    body = get(client(MONDAY), "current")
    assert (body["basis"], body["start"], body["end"]) == ("payday", "2026-03-02", "2026-03-16")


@pytest.mark.parametrize("path", ["2026-03-03", "2027-01-01", "soon"])
def test_a_date_that_starts_no_cycle_is_not_found(client: Any, upload: Any, path: str) -> None:
    upload(FORTNIGHTLY[:5], received=MONDAY)
    assert client(MONDAY).get(f"/api/panel/overview/{path}").status_code == 404
