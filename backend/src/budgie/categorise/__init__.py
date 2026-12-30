"""Account categories, corrections and review (decisions 106–110)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie.model import Model

from .review import ReviewCase, accept, decide_type, proposals, review
from .service import Result, SavedRow, Scope, correct, run
from .tables import CategoryRow, Merchant, TypeRow
from .taxonomy_v1 import Category

__all__ = [
    "Category",
    "ReviewCase",
    "Result",
    "SavedRow",
    "MerchantType",
    "Scope",
    "categories",
    "accept",
    "correct",
    "decide_type",
    "proposals",
    "review",
    "run",
    "merchant_types",
]


def categories(session: Session, account_id: int) -> list[Category]:
    rows = session.scalars(
        select(CategoryRow).where(CategoryRow.account_id == account_id).order_by(CategoryRow.slug)
    )
    return [Category.model_validate(row, from_attributes=True) for row in rows]


class MerchantType(Model):
    """A merchant type and the merchants that have it, such as tea and boba shops."""

    slug: str
    name: str
    definition: str
    merchants: frozenset[int]


def merchant_types(session: Session, account_id: int) -> list[MerchantType]:
    """Every merchant type in use, except the ones the user turned down."""
    rows = session.execute(
        select(TypeRow, Merchant.id)
        .join(
            Merchant,
            (Merchant.account_id == TypeRow.account_id) & (Merchant.type_slug == TypeRow.slug),
        )
        .where(TypeRow.account_id == account_id, TypeRow.status != "dismissed")
        .order_by(TypeRow.slug)
    )
    merchants: dict[str, set[int]] = {}
    found: dict[str, TypeRow] = {}
    for kind, merchant in rows:
        found[kind.slug] = kind
        merchants.setdefault(kind.slug, set()).add(merchant)
    return [
        MerchantType(
            slug=slug,
            name=kind.name,
            definition=kind.definition,
            merchants=frozenset(merchants[slug]),
        )
        for slug, kind in found.items()
    ]
