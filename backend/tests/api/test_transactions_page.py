"""The Transactions page and its category fixes, through the API."""

from datetime import date, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

MONDAY = date(2026, 3, 2)
PAY = "Salary Sample Studio"


def page(client: TestClient, cycle: str = "current") -> dict[str, Any]:
    response = client.get(f"/api/panel/transactions/{cycle}")
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def categories(client: TestClient) -> list[tuple[str, str | None]]:
    return [(r["name"], r["category"]) for r in page(client)["rows"]]


def spent(client: TestClient) -> dict[str, int]:
    body = client.get("/api/panel/overview/current").json()
    return {row["name"]: row["spent"] for row in body["lines"]}


CAFE, SHOP = "Sample Cafe", "Sample Shop"


@pytest.fixture
def app(client: Any, upload: Any) -> TestClient:
    upload([(0, CAFE, -500), (1, CAFE, -700), (2, SHOP, -2000)], received=MONDAY + timedelta(3))
    opened: TestClient = client(MONDAY + timedelta(days=3))
    return opened


def test_rows_are_newest_first_and_stay_inside_the_cycle(client: Any, upload: Any) -> None:
    upload([(-3, SHOP, -900), (0, CAFE, -500), (2, f"{SHOP} (Eastport)", -2000)], received=MONDAY)
    today = client(MONDAY + timedelta(days=5))
    body = page(today)
    # The file arrived on Monday, so a row dated after it is not in the figures yet.
    assert [(r["date"], r["name"], r["amount"]) for r in body["rows"]] == [
        ("2026-03-02", CAFE, -500)
    ]
    assert (body["as_of"], body["start"]) == ("2026-03-02", "2026-03-01")
    assert body["basis"] == "calendar"
    assert [r["amount"] for r in page(today, "2026-02-01")["rows"]] == [-900]
    assert {"slug": "groceries", "name": "Groceries", "group": "Food"} in body["categories"]


def test_one_purchase_can_change_alone(app: TestClient) -> None:
    newest_cafe = page(app)["rows"][1]
    changed = app.patch(
        f"/api/transactions/{newest_cafe['id']}/category", json={"category": "groceries"}
    )
    assert changed.status_code == 204
    assert categories(app) == [
        (SHOP, "uncategorised"),
        (CAFE, "groceries"),
        (CAFE, "uncategorised"),
    ]
    assert [r["single"] for r in page(app)["rows"]] == [False, True, False]
    assert spent(app) == {"Uncategorised": 2500, "Groceries": 700}


def test_a_merchant_change_reaches_past_and_future_and_the_overview(
    app: TestClient, client: Any, upload: Any
) -> None:
    merchant = page(app)["rows"][1]["merchant_id"]
    response = app.patch(f"/api/merchants/{merchant}/category", json={"category": "eating_out"})
    assert response.status_code == 204
    assert categories(app) == [
        (SHOP, "uncategorised"),
        (CAFE, "eating_out"),
        (CAFE, "eating_out"),
    ]
    assert spent(app) == {"Eating out": 1200, "Uncategorised": 2000}
    upload([(4, CAFE, -900)], received=MONDAY + timedelta(days=4), closing=199100)
    assert spent(client(MONDAY + timedelta(days=4)))["Eating out"] == 2100


def test_a_merchant_change_keeps_a_purchase_changed_by_itself(app: TestClient) -> None:
    rows = page(app)["rows"]
    app.patch(f"/api/transactions/{rows[1]['id']}/category", json={"category": "groceries"})
    app.patch(f"/api/merchants/{rows[1]['merchant_id']}/category", json={"category": "eating_out"})
    assert [c for n, c in categories(app) if n == CAFE] == ["groceries", "eating_out"]


def test_a_refused_change_saves_nothing(app: TestClient) -> None:
    row = page(app)["rows"][0]
    before = categories(app)
    for path, category, status in [
        (f"/api/transactions/{row['id']}/category", "snacks", 422),
        (f"/api/merchants/{row['merchant_id']}/category", "snacks", 422),
        ("/api/transactions/999999999/category", "groceries", 404),
        ("/api/merchants/999999999/category", "groceries", 404),
    ]:
        response = app.patch(path, json={"category": category})
        assert (response.status_code, type(response.json()["detail"])) == (status, str)
    assert categories(app) == before


def test_confirmed_pay_is_not_changed_for_the_whole_payer(
    session: Any, account_id: int, client: Any, upload: Any
) -> None:
    from budgie import recurring

    upload([(d, PAY, 180000) for d in range(-56, 1, 14)], received=MONDAY)
    (pay,) = recurring.detect(session, account_id, MONDAY).items
    recurring.confirm(session, account_id, pay)
    session.commit()
    app = client(MONDAY)
    row = page(app)["rows"][0]
    refused = app.patch(
        f"/api/merchants/{row['merchant_id']}/category", json={"category": "savings"}
    )
    assert refused.status_code == 409 and "pay" in refused.json()["detail"]
    assert page(app)["rows"][0]["category"] == "income"
    single = app.patch(f"/api/transactions/{row['id']}/category", json={"category": "excluded"})
    assert single.status_code == 204
    assert page(app)["rows"][0]["category"] == "excluded"
    # Excluding the whole payer is allowed. It stops this counting as pay.
    whole = app.patch(
        f"/api/merchants/{row['merchant_id']}/category", json={"category": "excluded"}
    )
    assert whole.status_code == 204
    assert {r["category"] for r in page(app)["rows"]} == {"excluded"}


def test_the_review_list_shows_five_a_week_and_fixing_one_does_not_add_another(
    client: Any, upload: Any
) -> None:
    upload([(0, f"Sample Shop {name}", -100) for name in "ABCDEFG"], received=MONDAY)
    app = client(MONDAY + timedelta(days=2))
    first = page(app)["review"]
    assert len(first) == 5 and {case["reason"] for case in first} == {"unresolved"}
    assert page(app)["review"] == first
    fixed = first[0]["transaction"]
    app.patch(f"/api/merchants/{fixed['merchant_id']}/category", json={"category": "groceries"})
    assert page(app)["review"] == first[1:]
    # The next Monday brings the rest.
    assert len(page(client(MONDAY + timedelta(days=7)))["review"]) == 5
