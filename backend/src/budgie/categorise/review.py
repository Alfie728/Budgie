"""Distinct review cases. Resolving one never frees a slot in the same week."""

from datetime import date, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie import accounts, ledger, llm
from budgie.model import Model

from .service import correct
from .tables import Direction, Merchant, TypeRow


class ReviewCase(Model):
    transaction_id: int
    merchant: str | None
    memo: str | None
    category: str | None
    confidence: Literal["low", "medium", "high"] | None
    proposed_category: str | None
    direction: Direction | None
    reason: Literal["unresolved", "low"]


def review(session: Session, account_id: int, as_of: date) -> list[ReviewCase]:
    monday = as_of - timedelta(days=as_of.weekday())
    with session.begin_nested() if session.in_transaction() else session.begin():
        accounts.lock(session, account_id)
        merchants = {
            m.id: m
            for m in session.scalars(select(Merchant).where(Merchant.account_id == account_id))
        }
        remaining = 5 - sum(m.shown_week == monday for m in merchants.values())
        cases: dict[int, ReviewCase] = {}
        for row in ledger.movements(session, account_id):
            if row.merchant_id is None or row.override:
                continue
            m = merchants[row.merchant_id]
            if m.review == "unresolved" and row.source is not None:
                continue
            if m.review == "low" and row.source not in ("merchant", "model"):
                continue
            if m.review:
                cases.setdefault(
                    m.id,
                    ReviewCase(
                        transaction_id=row.id,
                        merchant=row.merchant,
                        memo=row.memo,
                        category=row.category,
                        confidence=m.confidence,
                        proposed_category=m.category,
                        direction=m.direction,
                        reason=m.review,
                    ),
                )
        shown = []
        for key in sorted(cases, key=lambda k: cases[k].reason == "low"):
            m = merchants[key]
            if m.shown_week != monday:
                if remaining <= 0:
                    continue
                remaining -= 1
                m.shown_week = monday
            shown.append(cases[key])
        return shown


def accept(session: Session, account_id: int, transaction_id: int) -> None:
    with session.begin_nested() if session.in_transaction() else session.begin():
        accounts.lock(session, account_id)
        for row in ledger.movements(session, account_id):
            if row.id == transaction_id and row.category and row.source in ("model", "merchant"):
                correct(session, account_id, transaction_id, row.category)
                return
        raise ValueError("No category to accept")


def proposals(session: Session, account_id: int) -> list[llm.MerchantType]:
    rows = session.scalars(
        select(TypeRow)
        .where(TypeRow.account_id == account_id, TypeRow.status == "provisional")
        .order_by(TypeRow.slug)
    )
    return [llm.MerchantType.model_validate(t, from_attributes=True) for t in rows]


def decide_type(session: Session, account_id: int, slug: str, *, accept: bool) -> None:
    with session.begin_nested() if session.in_transaction() else session.begin():
        accounts.lock(session, account_id)
        row = session.get(TypeRow, (account_id, slug))
        if not row or row.status != "provisional":
            raise ValueError("Unknown proposal")
        row.status = "accepted" if accept else "dismissed"
