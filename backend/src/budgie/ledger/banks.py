"""The CommBank account that files are imported into."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from budgie.ledger.tables import BankAccount


def commbank_id(session: Session, account_id: int) -> int | None:
    """The id of the holder's one CommBank account, or None before their first file."""
    return session.scalar(
        select(BankAccount.id).where(
            BankAccount.account_id == account_id, BankAccount.bank == "commbank"
        )
    )


def ensure_commbank(session: Session, account_id: int) -> int:
    """Its id, making it for the first file. The caller holds the account's lock."""
    found = commbank_id(session, account_id)
    if found is not None:
        return found
    made = BankAccount(account_id=account_id, bank="commbank")
    session.add(made)
    session.flush()
    return made.id
