"""Account categories, corrections and review (decisions 106–110)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from .review import ReviewCase, accept, decide_type, proposals, review
from .service import Result, SavedRow, Scope, correct, run
from .tables import CategoryRow
from .taxonomy_v1 import Category

__all__ = [
    "Category",
    "ReviewCase",
    "Result",
    "SavedRow",
    "Scope",
    "categories",
    "accept",
    "correct",
    "decide_type",
    "proposals",
    "review",
    "run",
]


def categories(session: Session, account_id: int) -> list[Category]:
    rows = session.scalars(
        select(CategoryRow).where(CategoryRow.account_id == account_id).order_by(CategoryRow.slug)
    )
    return [Category.model_validate(row, from_attributes=True) for row in rows]
