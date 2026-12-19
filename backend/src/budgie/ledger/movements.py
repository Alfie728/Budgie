"""Posted movements, including the original evidence from both bank files."""

from datetime import date
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie.model import Model

from .tables import Transaction


class Resolution(Model):
    override: bool
    merchant_id: int | None
    merchant: str | None
    location: str | None
    memo: str | None
    category: str | None
    source: Literal["user", "rule", "merchant", "model"] | None


class Movement(Resolution):
    id: int
    posted_date: date
    amount_cents: int
    description: str
    raw_description: str | None


def movements(session: Session, account_id: int) -> list[Movement]:
    rows = session.scalars(
        select(Transaction)
        .where(Transaction.account_id == account_id)
        .order_by(Transaction.posted_date, Transaction.id.desc())
    )
    return [Movement.model_validate(row, from_attributes=True) for row in rows]


def apply_resolutions(session: Session, account_id: int, changes: dict[int, Resolution]) -> None:
    if not changes:
        return
    saved = session.scalars(
        select(Transaction).where(Transaction.account_id == account_id, Transaction.id.in_(changes))
    )
    rows = {row.id: row for row in saved}
    if rows.keys() != changes.keys():
        raise ValueError("Unknown transaction for this account")
    for key, change in changes.items():
        row = rows[key]
        row.merchant_id = change.merchant_id
        row.merchant = change.merchant
        row.override = change.override
        row.memo = change.memo
        row.location = change.location
        row.category = change.category
        row.source = change.source
