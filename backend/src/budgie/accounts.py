"""Account creation seeds the taxonomy for the installation (decision 106)."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Identity, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from budgie.db import Base


class _Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


def the_account(session: Session) -> int:
    """The installation's one account, created the first time it is needed."""
    account_id = session.scalar(select(_Account.id).order_by(_Account.id).limit(1))
    return create(session) if account_id is None else account_id


def create(session: Session) -> int:
    from budgie.categorise.taxonomy_v1 import seed

    account = _Account(name="Everyday account")
    session.add(account)
    session.flush()
    seed(session.connection(), account.id)
    return account.id


def lock(session: Session, account_id: int) -> None:
    """Serialize imports, categorisation and plans for one account, never across model calls."""
    if session.get(_Account, account_id, with_for_update=True) is None:
        raise ValueError("Unknown account")
