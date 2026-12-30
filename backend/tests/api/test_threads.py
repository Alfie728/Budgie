"""Threads and their saved items, through the API and the `threads` module."""

from datetime import date, timedelta
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from budgie import money, recurring, threads

MONDAY = date(2026, 3, 2)
LATER = MONDAY + timedelta(days=15)
PAY = "Salary Sample Studio"


@pytest.fixture
def budget(session: Session, account_id: int, upload: Any) -> None:
    """A fortnightly budget from Monday 2 March, with a second cycle from the 16th."""
    upload([(d, PAY, 180000) for d in range(-56, 15, 14)], received=LATER)
    for item in recurring.detect(session, account_id, MONDAY).items:
        recurring.confirm(session, account_id, item)
    draft = money.propose(session, account_id, MONDAY, money.Choices(income=180000))
    selection = money.Selection(target=10000, buffer=10000)
    money.confirm(session, account_id, money.review(draft, selection))
    session.commit()


def test_without_a_budget_there_is_only_setup(client: Any) -> None:
    app = client(MONDAY)
    assert app.get("/api/threads").json() == {"as_of": None, "cycles": []}
    setup: dict[str, Any] = {"key": "setup", "cycle": None, "items": [], "can_ask": False}
    assert app.get("/api/threads/setup").json() == setup
    assert app.get("/api/threads/current").json() == setup


@pytest.mark.usefixtures("budget")
def test_the_sidebar_lists_each_cycle_since_the_first_budget(client: Any) -> None:
    listed = client(LATER).get("/api/threads").json()
    assert listed["as_of"] == "2026-03-17"
    assert [(c["key"], c["end"], c["status"]) for c in listed["cycles"]] == [
        ("2026-03-16", "2026-03-30", "current"),
        ("2026-03-02", "2026-03-16", "finished"),
    ]
    assert client(LATER).get("/api/threads/current").json()["key"] == "2026-03-16"


@pytest.mark.usefixtures("budget")
@pytest.mark.parametrize("key", ["2026-02-16", "2026-03-03", "2026-03-30", "tomorrow"])
def test_no_thread_exists_for_any_other_date(
    client: Any, session: Session, account_id: int, key: str
) -> None:
    # The cycle before the first budget, a day inside one, one still to come, and no date at all.
    assert client(LATER).get(f"/api/threads/{key}").status_code == 404
    count = text("SELECT count(*) FROM threads WHERE account_id = :account")
    assert session.scalar(count, {"account": account_id}) == 0


@pytest.mark.usefixtures("budget")
def test_items_keep_their_ids_order_and_contents(
    client: Any, session: Session, account_id: int
) -> None:
    question = threads.Question(text="Can I afford a $180 jacket?")
    answer = threads.Answer(
        text="Yes, with $32.40 left until payday.",
        outcome="answered",
        steps=(
            threads.Step(
                tool="check_affordability",
                inputs={"cents": 18000},
                result={"left": 3240},
                ended="ok",
            ),
        ),
        usage=threads.Usage(input_tokens=1200, output_tokens=40),
    )
    card = threads.ImportCard(
        source="csv",
        already_imported=False,
        first_date=MONDAY,
        last_date=LATER,
        rows_new=12,
        rows_matched=3,
        rows_enriched=0,
    )
    saved = [
        threads.append(session, account_id, MONDAY, content, today=LATER, as_of=LATER)
        for content in (question, answer, card)
    ]
    session.commit()
    app = client(LATER)
    shown = app.get("/api/threads/2026-03-02").json()["items"]
    assert [item["id"] for item in shown] == [item.id for item in saved]
    assert len({item.id for item in saved}) == 3 and saved[0].id.startswith("ti_")
    assert shown == [item.model_dump(mode="json") for item in saved]
    assert app.get("/api/threads/2026-03-02").json()["items"] == shown
    assert app.get("/api/threads/2026-03-16").json()["items"] == []
    with pytest.raises(threads.UnknownThread):
        threads.append(session, account_id, date(2026, 2, 16), question, today=LATER)
