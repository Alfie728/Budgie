"""The installation's bank account. Every table carries an account column.

One account today. The interface takes no account choice, and nothing more is
built on the column yet.
"""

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
    if account_id is None:
        account = _Account(name="Everyday account")
        session.add(account)
        session.flush()
        account_id = account.id
    return account_id
