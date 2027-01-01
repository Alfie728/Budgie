"""The web API, and the built web app served beside it (decisions 86, 88 and 89)."""

from collections.abc import Callable, Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.sse import EventSourceResponse
from pydantic import TypeAdapter
from sqlalchemy import Engine
from sqlalchemy.orm import Session
from starlette.middleware.trustedhost import TrustedHostMiddleware

from budgie import accounts, categorise, cycles, ledger, money, threads
from budgie.agents import Chat

from . import messages, panel, shapes
from .events import StreamEvent

WEB_DIST = Path(__file__).resolve().parents[4] / "web" / "dist"


def _session(request: Request) -> Iterator[Session]:
    """One transaction for each request, saved before the reply is sent.

    A page that refetches after a change must see it, so the commit cannot wait
    until the reply has gone. An error undoes everything the request did.
    """
    with Session(request.app.state.engine) as session, session.begin():
        yield session


def _today(request: Request) -> date:
    today: date = request.app.state.today()
    return today


Db = Annotated[Session, Depends(_session, scope="function")]
Today = Annotated[date, Depends(_today)]


def current_account(session: Db) -> int:
    return accounts.the_account(session)


Account = Annotated[int, Depends(current_account, scope="function")]

router = APIRouter(prefix="/api")


def _date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise HTTPException(404, "There is no cycle with that address.") from None


@router.get("/threads")
def list_threads(session: Db, account: Account, today: Today) -> shapes.Sidebar:
    found = cycles.since_first(session, account, today)
    return shapes.Sidebar(
        as_of=ledger.as_of(session, account, today),
        cycles=tuple(
            shapes.CycleThread(
                key=c.start.isoformat(),
                start=c.start,
                end=c.end,
                status=shapes.status(c.end, today),
            )
            for c in reversed(found)
        ),
    )


def _thread_start(found: Iterable[date], key: str) -> date | None:
    """The thread meant by `setup`, `current` or a date. None is the Setup thread."""
    if key == "setup":
        return None
    return max(found, default=None) if key == "current" else _date(key)


@router.get("/threads/{key}")
def get_thread(
    key: str, session: Db, account: Account, today: Today, request: Request
) -> shapes.ThreadView:
    """`key` is `setup`, `current` or a cycle's start date. `current` is Setup before a budget."""
    found = {c.start: c for c in cycles.since_first(session, account, today)}
    start = _thread_start(found, key)
    try:
        items = threads.open_thread(session, account, start, today)
    except threads.UnknownThread:
        raise HTTPException(404, "There is no thread for that date.") from None
    cycle = found[start] if start else None
    return shapes.ThreadView(
        key=start.isoformat() if start else "setup",
        cycle=shapes.Period(
            start=cycle.start,
            end=cycle.end,
            status=shapes.status(cycle.end, today),
        )
        if cycle
        else None,
        items=items,
        can_ask=request.app.state.chat is not None,
    )


def _held() -> Iterator[list[messages.Asking]]:
    """Frees a question's thread once the browser has the answer, or has gone."""
    held: list[messages.Asking] = []
    try:
        yield held
    finally:
        for asking in held:
            asking.end()


def _accepted(
    key: str,
    message: shapes.Message,
    session: Db,
    account: Account,
    today: Today,
    request: Request,
    held: Annotated[list[messages.Asking], Depends(_held, scope="request")],
) -> messages.Asking:
    """Everything that can refuse a question, before anything is streamed."""
    if request.app.state.chat is None:
        raise HTTPException(503, "Chat needs an Anthropic key in .env. Everything else works.")
    start = _thread_start([c.start for c in cycles.since_first(session, account, today)], key)
    try:
        asking = messages.accept(
            request.app.state.running, session, account, start, message.text, today
        )
    except threads.UnknownThread:
        raise HTTPException(404, "There is no thread for that date.") from None
    except messages.Refused as error:
        raise HTTPException(error.status, str(error)) from None
    held.append(asking)
    return asking


@router.post("/threads/{key}/messages", response_class=EventSourceResponse)
def send_message(
    asking: Annotated[messages.Asking, Depends(_accepted, scope="function")], request: Request
) -> Iterator[StreamEvent]:
    """Ask a question and stream its answer. The question is saved first, the answer last."""
    asking.answer = messages.answer(request.app.state.chat, request.app.state.engine, asking)
    yield from asking.answer


def _start(cycle: str) -> date | None:
    return None if cycle == "current" else _date(cycle)


@router.get("/panel/overview/{cycle}")
def get_overview(cycle: str, session: Db, account: Account, today: Today) -> shapes.Overview:
    try:
        return panel.overview(session, account, _start(cycle), today)
    except money.UnknownPeriod:
        raise HTTPException(404, "There is no cycle with that address.") from None


@router.get("/panel/transactions/{cycle}")
def get_transactions(
    cycle: str, session: Db, account: Account, today: Today
) -> shapes.Transactions:
    try:
        return panel.transactions(session, account, _start(cycle), today)
    except money.UnknownPeriod:
        raise HTTPException(404, "There is no cycle with that address.") from None


def _correct(
    session: Session, account: int, row: ledger.Movement, category: str, scope: categorise.Scope
) -> None:
    if all(c.slug != category for c in categorise.categories(session, account)):
        raise HTTPException(422, "That is not one of Budgie's categories.")
    categorise.correct(session, account, row.id, category, scope=scope)


@router.patch("/transactions/{transaction_id}/category", status_code=204)
def change_transaction(
    transaction_id: int, change: shapes.CategoryChange, session: Db, account: Account
) -> None:
    """Change one purchase and leave the merchant's others alone."""
    row = next((r for r in ledger.movements(session, account) if r.id == transaction_id), None)
    if row is None:
        raise HTTPException(404, "That transaction no longer exists.")
    _correct(session, account, row, change.category, "transaction")


@router.patch("/merchants/{merchant_id}/category", status_code=204)
def change_merchant(
    merchant_id: int, change: shapes.CategoryChange, session: Db, account: Account
) -> None:
    """Change a merchant's purchases, past and future, except those changed one by one."""

    def rows() -> list[ledger.Movement]:
        found = ledger.movements(session, account)
        return [r for r in found if r.merchant_id == merchant_id and r.merchant]

    before = rows()
    if not before:
        raise HTTPException(404, "That merchant no longer exists.")
    _correct(session, account, before[0], change.category, "merchant")
    # Confirmed pay stays pay, unless Excluded is chosen, which stops it counting as pay.
    shared = [r for r in rows() if not r.override]
    if shared and all(r.category != change.category for r in shared):
        raise HTTPException(
            409, "This is confirmed as your pay. You can still change a single payment."
        )


@router.api_route(
    "/{rest:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    include_in_schema=False,
)
def unknown(rest: str) -> None:
    raise HTTPException(404, "Not found")


def create_app(
    engine: Engine,
    today: Callable[[], date],
    web: Path = WEB_DIST,
    *,
    chat: Chat | None = None,
) -> FastAPI:
    """`today` is called on each request, so an app left open moves on to the next day.

    Without a `chat`, everything but asking questions works.
    """
    app = FastAPI(title="Budgie", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.engine = engine
    app.state.today = today
    app.state.chat = chat
    app.state.running = messages.Running()
    # Only this machine's own names, so another site cannot point its address here.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])
    app.include_router(router)
    root = web.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> Response:
        """A built file, or the app's one page for any other address (decision 86)."""
        if path == "api":
            raise HTTPException(404, "Not found")
        file = (root / path).resolve()
        if path and file.is_relative_to(root) and file.is_file():
            return FileResponse(file)
        if not (root / "index.html").is_file():
            return PlainTextResponse("The web app is not built yet. Run `make web`.", 503)
        # The page names its files by their contents, so it must not be cached itself.
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})

    return app


def description() -> dict[str, Any]:
    """The API description the web types are generated from, with the stream events added."""
    app = FastAPI(title="Budgie")
    app.include_router(router)
    document = app.openapi()
    events = TypeAdapter(StreamEvent).json_schema(ref_template="#/components/schemas/{model}")
    shared = document["components"]["schemas"]
    shared.update(events.pop("$defs"))
    shared["StreamEvent"] = events
    return document
