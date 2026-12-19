"""The approved schedule and its original evidence. Live evidence is derived."""

from datetime import date

from sqlalchemy import BigInteger, ForeignKeyConstraint, Text
from sqlalchemy.orm import Mapped, mapped_column

from budgie.db import Base


class Recurring(Base):
    __tablename__ = "recurring"
    __table_args__ = (
        ForeignKeyConstraint(
            ["account_id", "merchant_id"], ["merchants.account_id", "merchants.id"]
        ),
    )
    account_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    merchant_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    incoming: Mapped[bool] = mapped_column(primary_key=True)
    confirmed_on: Mapped[date]
    evidence: Mapped[str] = mapped_column(Text)
