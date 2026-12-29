"""The record of what each thread showed (decisions 46 and 144).

A thread is named by its cycle's start date, or by None for Setup. It is
created when first opened, and only for a cycle a budget covers.
"""

import json
import secrets
from datetime import date

from pydantic import TypeAdapter
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from budgie import cycles

from .items import (
    Answer,
    Card,
    Content,
    ImportCard,
    Outcome,
    Question,
    Step,
    ThreadItem,
    Usage,
)
from .tables import Item, Thread

__all__ = [
    "Answer",
    "Card",
    "Content",
    "ImportCard",
    "Outcome",
    "Question",
    "Step",
    "ThreadItem",
    "UnknownThread",
    "Usage",
    "append",
    "open_thread",
]

_CONTENT: TypeAdapter[Content] = TypeAdapter(Content)


class UnknownThread(ValueError):
    """No budget cycle starts on that date."""

    def __init__(self) -> None:
        super().__init__("No thread starts on that date")


def _thread(session: Session, account_id: int, start: date | None, today: date) -> Thread:
    if start and all(c.start != start for c in cycles.since_first(session, account_id, today)):
        raise UnknownThread
    # Two tabs can open a thread at once. Both get the same one, and an append waits its turn.
    session.execute(
        insert(Thread).values(account_id=account_id, start=start).on_conflict_do_nothing()
    )
    return session.scalars(
        select(Thread)
        .where(Thread.account_id == account_id, Thread.start.is_not_distinct_from(start))
        .with_for_update()
    ).one()


def open_thread(
    session: Session, account_id: int, start: date | None, today: date
) -> tuple[ThreadItem, ...]:
    """Everything the thread has shown, oldest first."""
    thread = _thread(session, account_id, start, today)
    rows = session.scalars(select(Item).filter_by(thread_id=thread.id).order_by(Item.position))
    return tuple(_item(row) for row in rows)


def append(
    session: Session,
    account_id: int,
    start: date | None,
    content: Content,
    *,
    today: date,
    as_of: date | None = None,
    trace_id: str | None = None,
) -> ThreadItem:
    """Save one message or card at the end of the thread. Saved items are never changed."""
    thread = _thread(session, account_id, start, today)
    last = session.scalar(select(func.max(Item.position)).filter_by(thread_id=thread.id))
    row = Item(
        id=f"ti_{secrets.token_hex(8)}",
        account_id=account_id,
        thread_id=thread.id,
        position=(last or 0) + 1,
        kind=content.kind,
        content=content.model_dump(mode="json"),
        as_of=as_of,
        trace_id=trace_id,
    )
    session.add(row)
    session.flush()
    return _item(row)


def _item(row: Item) -> ThreadItem:
    # Read as JSON, where a strict model accepts a date written as text.
    return ThreadItem(
        id=row.id, as_of=row.as_of, content=_CONTENT.validate_json(json.dumps(row.content))
    )
