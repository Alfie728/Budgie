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
from playwright.sync_api import Browser, Locator, Page, expect, sync_playwright
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import accounts, api, config, db, threads
from budgie.agents import Chat
from budgie.synth import demo
from budgie.testing import Reply, ScriptedChat

TODAY = date(2026, 11, 25)


@pytest.fixture(scope="module")
def linked_item(engine: Engine) -> str:
    """The demo person, with enough messages that the linked one starts off the screen."""
    with Session(engine) as session:
        with session.begin():
            account = accounts.the_account(session)
        demo.load(session, account, "fortnightly", TODAY, config.load({}))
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
def model() -> ScriptedChat:
    """Stands in for Claude. A test adds the replies it needs."""
    return ScriptedChat(script=[])


@pytest.fixture(scope="module")
def address(
    engine: Engine, database_url: str, linked_item: str, model: ScriptedChat
) -> Iterator[str]:
    if not (api.WEB_DIST / "index.html").is_file():
        pytest.fail("Build the web app first: `make web`, or run `make test-browser`.")
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    memory = db.checkpoints(database_url)
    app = api.create_app(engine, lambda: TODAY, chat=Chat(engine, memory, model))
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "The server did not start"
        time.sleep(0.01)
    yield f"http://localhost:{port}"
    server.should_exit = True
    thread.join()
    db.close(memory)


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
    money = wide.get_by_role("main")
    chat = wide.get_by_role("complementary", name="Chat")
    wide.goto(link)
    for _ in range(2):
        expect(wide.locator(f"#{linked_item}")).to_be_in_viewport()
        expect(wide.get_by_role("link", name="Transactions")).to_have_attribute(
            "aria-current", "page"
        )
        expect(money.get_by_text("Finished cycle, 23 Oct – 5 Nov 2026")).to_be_visible()
        # The chat names its own dates, since a link can pair it with another cycle's money.
        expect(chat.get_by_text("6 Nov – 19 Nov 2026")).to_be_visible()
        wide.reload()
    # The threads, the money and the chat, side by side.
    threads = wide.get_by_role("navigation", name="Threads")
    lefts = [box.bounding_box() for box in (threads, money, chat)]
    assert [b["x"] for b in lefts if b] == sorted({b["x"] for b in lefts if b})
    assert len([b for b in lefts if b]) == 3
    # Hiding both gives their room to the money, and a refresh keeps them hidden.
    wide.get_by_role("button", name="Hide threads").click()
    wide.get_by_role("button", name="Hide chat").click()
    for _ in range(2):
        expect(wide.get_by_role("heading", name="Transactions")).to_be_visible()
        expect(threads).to_have_count(0)
        expect(chat).to_have_count(0)
        box = money.bounding_box()
        assert box and box["width"] == 1440
        wide.reload()


def test_the_columns_keep_the_widths_they_are_dragged_to(wide: Page, address: str) -> None:
    wide.goto(f"{address}/t/current")
    threads = wide.get_by_role("navigation", name="Threads")
    chat = wide.get_by_role("complementary", name="Chat")

    def expect_widths(threads_width: int, chat_width: int) -> None:
        expect(threads).to_have_js_property("offsetWidth", threads_width)
        expect(chat).to_have_js_property("offsetWidth", chat_width)

    def drag(start: int, end: int) -> None:
        wide.mouse.move(start, 500)
        wide.mouse.down()
        wide.mouse.move(end, 500, steps=5)
        wide.mouse.up()

    expect_widths(200, 384)
    drag(200, 260)
    drag(1056, 820)
    # The left arrow moves the chat's edge left, by one rem.
    wide.get_by_role("separator", name="Resize chat").press("ArrowLeft")
    expect_widths(260, 636)
    wide.reload()
    expect_widths(260, 636)
    # Escape puts an edge back.
    wide.mouse.move(260, 500)
    wide.mouse.down()
    wide.mouse.move(300, 500, steps=5)
    expect_widths(300, 636)
    wide.keyboard.press("Escape")
    wide.mouse.up()
    expect_widths(260, 636)
    # A narrower window takes room from the chat, and a wider one gives it back.
    wide.set_viewport_size({"width": 1280, "height": 900})
    expect_widths(260, 540)
    wide.set_viewport_size({"width": 1440, "height": 900})
    expect_widths(260, 636)
    # A double-click puts a column back to its usual width.
    wide.mouse.dblclick(1440 - 636, 500)
    expect_widths(260, 384)
    # Dragged nearly shut, a column hides. Its button brings it back as wide as it was.
    drag(260, 40)
    expect(threads).to_have_count(0)
    wide.get_by_role("button", name="Show threads").click()
    expect_widths(260, 384)


@pytest.mark.parametrize("side", ["threads", "chat"])
def test_a_column_slides_and_can_be_turned_round(wide: Page, address: str, side: str) -> None:
    wide.goto(f"{address}/t/current")
    column = wide.locator(f"#{side}-column")
    hide = wide.get_by_role("button", name=f"Hide {side}")
    show = wide.get_by_role("button", name=f"Show {side}")
    expect(column).to_be_visible()
    full = column.evaluate("el => el.offsetWidth")
    part = f"el => el.offsetWidth > 0 && el.offsetWidth < {full}"
    # Slow enough to look part way.
    wide.evaluate("document.documentElement.style.setProperty('--slide-ms', 1500)")
    hide.click()
    wide.wait_for_timeout(150)
    assert column.evaluate(part)
    # The column's edge carries its button along, from just inside it to just outside.
    box, button = column.bounding_box(), show.bounding_box()
    assert box and button
    edge = box["x"] + box["width"] if side == "threads" else box["x"]
    assert abs(button["x"] + button["width"] / 2 - edge) < 50
    show.click()
    expect(column).to_have_js_property("offsetWidth", full)
    # Nothing sticks out of the window on the way, which would flash its scrollbars.
    wide.evaluate(
        """() => {
          const page = document.documentElement;
          window.widest = 0;
          const look = () => {
            window.widest = Math.max(window.widest, page.scrollWidth - page.clientWidth);
            requestAnimationFrame(look);
          };
          look();
        }"""
    )
    hide.click()
    expect(column).to_have_count(0)
    assert wide.evaluate("window.widest") == 0
    show.click()
    wide.wait_for_timeout(100)
    assert column.evaluate(part)
    # Someone who asks for less motion sees it open at once.
    wide.emulate_media(reduced_motion="reduce")
    hide.click()
    expect(column).to_have_count(0, timeout=500)


def line(page: Page, name: str) -> Locator:
    return page.get_by_role("listitem").filter(has=page.get_by_text(name, exact=True))


def test_a_category_fix_moves_the_money_on_the_overview(wide: Page, address: str) -> None:
    wide.goto(f"{address}/t/current")
    expect(line(wide, "Groceries")).to_contain_text("$94.64 of $250.00")
    # The daily line shows only when its last day equals safe to spend.
    chart = wide.get_by_role("img", name="$426.33 at the end of 25 Nov")
    expect(chart).to_be_visible()
    wide.get_by_role("link", name="Transactions").click()
    grocer = wide.get_by_role("button", name=re.compile("now Groceries, for Example Grocer"))
    grocer.click()
    wide.keyboard.press("Escape")
    expect(wide.get_by_role("dialog")).to_have_count(0)
    expect(grocer).to_be_focused()
    grocer.click()
    wide.get_by_role("radio", name="Just this one").click()
    wide.get_by_role("dialog").get_by_role("button", name="Eating out").click()
    expect(wide.get_by_role("dialog")).to_have_count(0)
    wide.get_by_role("link", name="Overview").click()
    expect(line(wide, "Groceries")).to_contain_text("$0.00 of $250.00")
    # $84.73 of eating out, and the $94.64 that moved.
    expect(line(wide, "Eating out")).to_contain_text("$179.37 of $300.00")
    expect(chart).to_be_visible()


def test_the_dates_work_from_the_keyboard(wide: Page, address: str) -> None:
    wide.goto(f"{address}/t/current")
    wide.get_by_role("button", name="Hide threads").press("Enter")
    expect(wide.get_by_role("button", name="Show threads")).to_be_focused()
    # Too narrow for the threads, so the dates open a list of them.
    wide.set_viewport_size({"width": 800, "height": 900})
    dates = wide.get_by_role("button", name="20 Nov – 3 Dec")
    dates.focus()
    wide.keyboard.press("Enter")
    expect(wide.get_by_role("menuitem", name="20 Nov – 3 Dec")).to_be_focused()
    wide.keyboard.press("ArrowDown")
    wide.keyboard.press("Enter")
    expect(wide.get_by_text("Under your day-to-day budget")).to_be_visible()
    expect(wide).to_have_url(re.compile("/t/2026-11-06$"))
    wide.go_back()
    expect(wide.get_by_role("heading", name="Safe to spend")).to_be_visible()


def test_a_phone_puts_the_money_first_and_the_chat_over_it(phone: Page, address: str) -> None:
    phone.goto(f"{address}/t/current")
    expect(phone.get_by_role("heading", name="Safe to spend")).to_be_in_viewport()
    # Nothing is wider than the screen.
    assert phone.evaluate("document.documentElement.scrollWidth") == 390
    phone.get_by_role("button", name="20 Nov – 3 Dec").tap()
    phone.get_by_role("menuitem", name="6 Nov – 19 Nov").tap()
    expect(phone.get_by_text("Finished cycle, 6 Nov – 19 Nov")).to_be_visible()
    phone.evaluate("window.scrollTo(0, 100)")
    phone.get_by_role("button", name="Open the chat").tap()
    chat = phone.get_by_role("dialog", name="Chat")
    expect(chat.get_by_text("Question 39?")).to_be_in_viewport()
    chat.get_by_role("button", name="Close").tap()
    expect(chat).to_have_count(0)
    assert phone.evaluate("window.scrollY") == 100
    phone.get_by_role("button", name="Open the chat").tap()
    phone.go_back()
    expect(chat).to_have_count(0)
    phone.get_by_role("link", name="Transactions").tap()
    expect(phone.get_by_role("heading", name="Transactions")).to_be_in_viewport()
    assert phone.evaluate("document.documentElement.scrollWidth") == 390


def test_an_answer_streams_in_and_is_still_there_after_a_refresh(
    wide: Page, address: str, model: ScriptedChat
) -> None:
    model.script += [
        Reply(calls=(("get_safe_to_spend", {}),)),
        Reply(text="You can spend **$426.33** from today until payday on 4 December."),
    ]
    wide.goto(f"{address}/t/current")
    chat = wide.get_by_role("complementary", name="Chat")
    chat.get_by_role("button", name="How much is safe to spend?").click()
    for _ in range(2):
        expect(chat.get_by_text("How much is safe to spend?")).to_have_count(1)
        expect(chat.get_by_text("You can spend $426.33 from today")).to_be_in_viewport()
        chat.get_by_role("button", name="How I worked this out").click()
        expect(chat.get_by_text("What is safe to spend, today: $426.33")).to_be_visible()
        wide.reload()
    model.assert_done()


def test_a_question_can_be_asked_and_tried_again_on_a_phone(
    phone: Page, address: str, model: ScriptedChat
) -> None:
    model.script += [
        Reply(stop="refusal"),
        Reply(calls=(("get_spending", {"category": "Groceries"}),)),
        Reply(text="I could not look that up."),
    ]
    phone.goto(f"{address}/t/2026-11-06")
    phone.get_by_role("button", name="Open the chat").tap()
    chat = phone.get_by_role("dialog", name="Chat")
    chat.get_by_role("textbox", name="Ask about your money").fill("What about groceries?")
    chat.get_by_role("button", name="Send").tap()
    again = chat.get_by_role("button", name="Try again")
    expect(again).to_be_in_viewport()
    expect(chat.get_by_text("Claude would not answer that one.")).to_be_visible()
    again.tap()
    expect(chat.get_by_text("I could not look that up.")).to_be_in_viewport()
    expect(chat.get_by_text("Claude would not answer that one.")).to_have_count(0)
    expect(chat.get_by_text("What about groceries?")).to_have_count(1)
    assert phone.evaluate("document.documentElement.scrollWidth") == 390
    model.assert_done()
