"""`import_file`: the one function other modules call in `ledger`."""

import hashlib
from collections.abc import Sequence
from datetime import date
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.orm import Session

from budgie import accounts
from budgie.ledger.banks import ensure_commbank
from budgie.ledger.chain import Gap, Row, find_gaps
from budgie.ledger.errors import StatementRejected
from budgie.ledger.export import parse_csv
from budgie.ledger.pdf_text import pdf_text
from budgie.ledger.statement import StatementRow, parse_statement
from budgie.ledger.tables import Import, Source, Transaction
from budgie.model import Model

# The share of a statement's rows that must match stored rows. This is what shows the
# statement belongs to this account, with no account number stored (decision 33).
_PERCENT_TO_ACCEPT = 95


class ImportResult(Model):
    source: Source
    already_imported: bool
    first_date: date | None
    last_date: date | None
    rows_total: int
    rows_new: int
    rows_matched: int
    rows_enriched: int
    rows_unmatched: int
    rows_ignored: int
    # Statement rows whose Value Date fell outside the window and was left out (decision 66).
    value_dates_ignored: int
    gaps: list[Gap]


class _Stored(Model):
    id: int
    posted_date: date
    amount_cents: int
    balance_cents: int
    created_by_import: int
    enriched: bool


def import_file(
    db: Session, account_id: int, data: bytes, *, received_on: date | None = None
) -> ImportResult:
    """Take in one bank file. The whole file lands or none of it does.

    On a session with no transaction open, the file is committed when it lands.
    Inside the caller's transaction, it is a savepoint, and the caller commits.
    A refused file is rolled back either way.

    An export imported a second time changes nothing. A statement imported a
    second time enriches the rows stored since (decision 78).

    Two files at once are taken one after the other, so that the second sees the
    rows the first stored (decision 176).

    `received_on` is the day the file arrived, which becomes the as-of date
    (decision 145). Without it, the file is taken to be as old as its newest row.
    """
    sha256 = hashlib.sha256(data).hexdigest()
    # Read before the lock is taken, since a PDF can be slow.
    statement = parse_statement(pdf_text(data)) if data.startswith(b"%PDF") else None
    with db.begin_nested() if db.in_transaction() else db.begin():
        accounts.lock(db, account_id)
        bank_account_id = ensure_commbank(db, account_id)
        stored = _stored_rows(db, bank_account_id)
        earlier = _already_imported(db, account_id, sha256)
        if statement is not None:
            return _import_statement(
                db,
                account_id,
                bank_account_id,
                sha256,
                statement,
                stored,
                received_on,
                again=earlier is not None,
            )
        if earlier is not None:
            return earlier.model_copy(update={"gaps": find_gaps(stored)})
        return _import_export(db, account_id, bank_account_id, sha256, data, stored, received_on)


def _import_export(
    db: Session,
    account_id: int,
    bank_account_id: int,
    sha256: str,
    data: bytes,
    stored: list[_Stored],
    received_on: date | None,
) -> ImportResult:
    """An export creates transactions: every row that claims no stored row is new."""
    rows = parse_csv(data)
    claims = _claim(rows, stored, newest_first=True)
    new_rows = [row for row, claimed in zip(rows, claims, strict=True) if claimed is None]

    dates = [row.posted_date for row in rows]
    result = ImportResult(
        source="csv",
        already_imported=False,
        first_date=min(dates, default=None),
        last_date=max(dates, default=None),
        rows_total=len(rows),
        rows_new=len(new_rows),
        rows_matched=len(rows) - len(new_rows),
        rows_enriched=0,
        rows_unmatched=0,
        rows_ignored=0,
        value_dates_ignored=0,
        gaps=find_gaps([*stored, *new_rows]),
    )
    import_id = _record_import(db, account_id, bank_account_id, sha256, result, received_on)
    if new_rows:
        db.execute(
            insert(Transaction),
            [
                {
                    "account_id": account_id,
                    "bank_account_id": bank_account_id,
                    "posted_date": row.posted_date,
                    "amount_cents": row.amount_cents,
                    "balance_cents": row.balance_cents,
                    "description": row.description,
                    "created_by_import": import_id,
                }
                for row in new_rows
            ],
        )
    return result


def _import_statement(
    db: Session,
    account_id: int,
    bank_account_id: int,
    sha256: str,
    rows: list[StatementRow],
    stored: list[_Stored],
    received_on: date | None,
    *,
    again: bool,
) -> ImportResult:
    """A statement enriches the stored rows its rows claim. It never creates one.

    `again` says this exact file was imported before. It is judged afresh and
    then enriches only the rows no statement has enriched yet.
    """
    # Only rows dated inside the stored range can be judged. The rest are ignored.
    stored_dates = [row.posted_date for row in stored]
    first, last = min(stored_dates, default=None), max(stored_dates, default=None)
    in_range = [row for row in rows if first and last and first <= row.posted_date <= last]
    if not in_range:
        raise StatementRejected(
            "None of its rows fall inside the dates already stored, so there is nothing"
            " to match it against. Import the export that covers this statement first."
        )
    claims = _claim(in_range, stored, newest_first=False)
    matched = [(row, claimed) for row, claimed in zip(in_range, claims, strict=True) if claimed]
    if len(matched) * 100 < len(in_range) * _PERCENT_TO_ACCEPT:
        raise StatementRejected(
            f"{len(matched)} of its {len(in_range)} rows inside the stored date range match"
            f" stored transactions, and at least {_PERCENT_TO_ACCEPT}% must."
            " It may belong to another account."
        )

    enriched = [(row, claimed) for row, claimed in matched if not (again and claimed.enriched)]

    dates = [row.posted_date for row in rows]
    result = ImportResult(
        source="statement",
        already_imported=again,
        first_date=min(dates, default=None),
        last_date=max(dates, default=None),
        rows_total=len(rows),
        rows_new=0,
        rows_matched=len(matched),
        rows_enriched=len(enriched),
        rows_unmatched=len(in_range) - len(matched),
        rows_ignored=len(rows) - len(in_range),
        value_dates_ignored=sum(row.value_date_ignored for row in rows),
        gaps=find_gaps(stored),
    )
    if again:
        import_id = _record_statement_again(db, account_id, sha256, result)
    else:
        import_id = _record_import(db, account_id, bank_account_id, sha256, result, received_on)
    if enriched:
        db.execute(
            update(Transaction),
            [
                {
                    "id": claimed.id,
                    "purchase_date": row.purchase_date,
                    "raw_description": row.raw_description,
                    "enriched_by_import": import_id,
                }
                for row, claimed in enriched
            ],
        )
    return result


def _stored_rows(db: Session, bank_account_id: int) -> list[_Stored]:
    """Every row stored for CommBank, in one query. Matching and the chain run on these."""
    rows = db.execute(
        select(
            Transaction.id,
            Transaction.posted_date,
            Transaction.amount_cents,
            Transaction.balance_cents,
            Transaction.created_by_import,
            Transaction.enriched_by_import.is_not(None),
        ).where(Transaction.bank_account_id == bank_account_id)
    ).all()
    return [
        _Stored(
            id=row_id,
            posted_date=posted_date,
            amount_cents=amount_cents,
            balance_cents=balance_cents,
            created_by_import=created_by_import,
            enriched=enriched,
        )
        for row_id, posted_date, amount_cents, balance_cents, created_by_import, enriched in rows
    ]


def _claim(
    rows: Sequence[Row], stored: list[_Stored], *, newest_first: bool
) -> list[_Stored | None]:
    """The identity rule, one to one (decision 63): the stored row each file row claims, if any.

    Two rows are the same transaction if they share amount and balance and are
    dated within 3 days. A file row claims at most one stored row and a stored
    row is claimed once. The nearest dates pair up first, so a row on a stored
    row's own date always gets it ahead of a look-alike a day or two away.
    Only rows stored before this file are offered, so rows in one file never
    match each other.

    Rows alike in date, amount and balance pair up oldest with oldest
    (decision 74). `newest_first` says which way the file runs: an export lists
    the newest row first and a statement the oldest. A stored row is taken to
    be older if an earlier import created it, and within one import if it was
    stored later, because an export is stored in its own order.
    """
    by_figures: dict[tuple[int, int], list[_Stored]] = {}
    for candidate in stored:
        figures = (candidate.amount_cents, candidate.balance_cents)
        by_figures.setdefault(figures, []).append(candidate)

    pairs = [
        (
            abs((candidate.posted_date - row.posted_date).days),
            (candidate.created_by_import, -candidate.id),
            -index if newest_first else index,
            index,
            candidate,
        )
        for index, row in enumerate(rows)
        for candidate in by_figures.get((row.amount_cents, row.balance_cents), [])
    ]
    claims: list[_Stored | None] = [None] * len(rows)
    claimed: set[int] = set()
    for days_apart, _, _, index, candidate in sorted(pairs, key=lambda pair: pair[:3]):
        if days_apart <= 3 and claims[index] is None and candidate.id not in claimed:
            claims[index] = candidate
            claimed.add(candidate.id)
    return claims


def _already_imported(db: Session, account_id: int, sha256: str) -> ImportResult | None:
    """The result for a file whose hash is already recorded, or None if it is new.

    Importing an export again changes nothing, so nothing is new this time, and
    the rows it once added count as already stored.
    """
    record = _find_import(db, account_id, sha256)
    if record is None:
        return None
    return ImportResult(
        source=record.source,
        already_imported=True,
        first_date=record.first_date,
        last_date=record.last_date,
        rows_total=record.rows_total,
        rows_new=0,
        rows_matched=record.rows_new + record.rows_matched,
        rows_enriched=0,
        rows_unmatched=record.rows_unmatched,
        rows_ignored=record.rows_ignored,
        value_dates_ignored=0,
        gaps=[],
    )


def _find_import(db: Session, account_id: int, sha256: str) -> Import | None:
    return db.scalar(select(Import).where(Import.account_id == account_id, Import.sha256 == sha256))


def _record_import(
    db: Session,
    account_id: int,
    bank_account_id: int,
    sha256: str,
    result: ImportResult,
    received_on: date | None,
) -> int:
    record = Import(
        account_id=account_id,
        bank_account_id=bank_account_id,
        source=result.source,
        sha256=sha256,
        first_date=result.first_date,
        last_date=result.last_date,
        received_on=received_on or result.last_date,
        rows_total=result.rows_total,
        rows_new=result.rows_new,
        rows_matched=result.rows_matched,
        rows_enriched=result.rows_enriched,
        rows_unmatched=result.rows_unmatched,
        rows_ignored=result.rows_ignored,
        gaps=_gaps_json(result.gaps),
    )
    db.add(record)
    db.flush()
    return record.id


def _record_statement_again(db: Session, account_id: int, sha256: str, result: ImportResult) -> int:
    """Bring a statement's one record up to date, and return its id.

    A file keeps one record however often it is imported. Its matched, unmatched
    and ignored counts become this run's. Its enriched count grows by this run's,
    so it holds every row the file has enriched.
    """
    record = _find_import(db, account_id, sha256)
    assert record is not None
    record.rows_matched = result.rows_matched
    record.rows_enriched += result.rows_enriched
    record.rows_unmatched = result.rows_unmatched
    record.rows_ignored = result.rows_ignored
    record.gaps = _gaps_json(result.gaps)
    db.flush()
    return record.id


def _gaps_json(gaps: Sequence[Gap]) -> list[dict[str, Any]]:
    return [gap.model_dump(mode="json") for gap in gaps]
