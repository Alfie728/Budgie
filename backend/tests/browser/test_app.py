"""A few whole-app checks in a real browser, on the built web app (decision 92)."""

import os
import re
import socket
import threading
import time
from collections.abc import Iterator
from datetime import date

import pytest
import uvicorn
from playwright.sync_api import Browser, Page, expect, sync_playwright
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import accounts, api, config, threads
from budgie.synth import demo

TODAY = date(2026, 11, 25)


@pytest.fixture(scope="module")
def linked_item(engine: Engine) -> str:
    """The demo person, with enough messages that the linked one starts off the screen."""
    settings = config.load(
        {"BUDGIE_OWNER_NAME": "Robin Example", "BUDGIE_OWNER_ADDRESS": "12 Sample Parade"}
    )
    with Session(engine) as session:
        with session.begin():
            account = accounts.the_account(session)
        demo.load(session, account, "fortnightly", TODAY, settings)
        start = date(2026, 11, 6)
        saved = [
            threads.append(
                session, account, start, threads.Question(text=f"Question {n}?"), today=TODAY
            )
            for n in range(40)
        ]
        session.commit()
    return saved[30].id


@pytest.fixture(scope="module")
def address(engine: Engine, linked_item: str) -> Iterator[str]:
    if not (api.WEB_DIST / "index.html").is_file():
        pytest.fail("Build the web app first: `make web`, or run `make test-browser`.")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    app = api.create_app(engine, lambda: TODAY)
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "The server did not start"
        time.sleep(0.01)
    yield f"http://localhost:{port}"
    server.should_exit = True
    thread.join()


@pytest.fixture(scope="module")
def browser() -> Iterator[Browser]:
    with sync_playwright() as playwright:
        # BUDGIE_TEST_BROWSER=chrome uses the Chrome already on a laptop.
        opened = playwright.chromium.launch(channel=os.environ.get("BUDGIE_TEST_BROWSER") or None)
        yield opened
        opened.close()


@pytest.fixture
def wide(browser: Browser) -> Iterator[Page]:
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    yield page
    page.close()


@pytest.fixture
def phone(browser: Browser) -> Iterator[Page]:
    page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True)
    yield page
    page.close()


def test_a_link_opens_cold_and_survives_a_refresh(
    wide: Page, address: str, linked_item: str
) -> None:
    link = f"{address}/t/2026-11-06?item={linked_item}&panel=transactions%3A2026-10-23"
    panel = wide.get_by_role("complementary", name="Your money")
    wide.goto(link)
    for _ in range(2):
        expect(wide.locator(f"#{linked_item}")).to_be_in_viewport()
        expect(wide.get_by_role("button", name="Transactions")).to_have_attribute(
            "aria-pressed", "true"
        )
        expect(panel.get_by_role("heading", name="23 Oct – 5 Nov 2026")).to_be_visible()
        wide.reload()
    # Three columns, side by side.
    boxes = [wide.get_by_role("navigation"), wide.get_by_role("main"), panel]
    lefts = [box.bounding_box() for box in boxes]
    assert [round(b["x"]) for b in lefts if b] == sorted({round(b["x"]) for b in lefts if b})


def test_a_category_fix_moves_the_money_on_the_overview(wide: Page, address: str) -> None:
    wide.goto(f"{address}/t/current")
    groceries = wide.get_by_role("row", name=re.compile("^Groceries"))
    expect(groceries).to_contain_text("$94.64")
    wide.get_by_role("button", name="Transactions").click()
    wide.get_by_role("button", name=re.compile("now Groceries, for Example Grocer")).click()
    wide.get_by_role("radio", name="Just this one").check()
    wide.get_by_role("dialog").get_by_role("button", name="Eating out").click()
    expect(wide.get_by_role("dialog")).to_have_count(0)
    wide.get_by_role("button", name="Overview").click()
    expect(groceries).to_contain_text("$0.00")
    # $84.73 of eating out, and the $94.64 that moved.
    expect(wide.get_by_role("row", name=re.compile("^Eating out"))).to_contain_text("$179.37")


def test_a_phone_gets_a_drawer_and_a_sheet(phone: Page, address: str) -> None:
    phone.goto(f"{address}/t/current")
    expect(phone.get_by_role("navigation")).to_have_count(0)
    phone.get_by_role("button", name="Show threads").tap()
    phone.get_by_role("dialog", name="Threads").get_by_role("link", name="6 Nov").tap()
    expect(phone.get_by_role("heading", name="6 Nov – 19 Nov 2026")).to_be_visible()
    phone.get_by_role("button", name="Overview").tap()
    sheet = phone.get_by_role("dialog", name="Your money")
    expect(sheet.get_by_role("table")).to_be_visible()
    assert "panel=overview" in phone.url
    # Nothing is wider than the screen.
    assert phone.evaluate("document.documentElement.scrollWidth") == 390
    sheet.get_by_role("button", name="Close").tap()
    expect(sheet).to_have_count(0)
    assert "panel" not in phone.url
