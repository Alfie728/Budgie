"""`import_file`: the one function other modules call in `ledger`."""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb

from budgie.ledger.chain import Gap, Row, find_gaps
from budgie.ledger.export import parse_csv

Source = Literal["csv", "statement"]


@dataclass(frozen=True)
class ImportResult:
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
    gaps: list[Gap]


def import_file(db: psycopg.Connection, account_id: int, data: bytes) -> ImportResult:
    """Take in one bank file. The whole file lands or none of it does."""
    sha256 = hashlib.sha256(data).hexdigest()
    with db.transaction():
        stored = _stored_rows(db, account_id)
        earlier = _already_imported(db, account_id, sha256)
        if earlier is not None:
            return replace(earlier, gaps=find_gaps(stored))

        rows = parse_csv(data)
        claims = _claim(rows, stored)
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
            gaps=find_gaps([*stored, *new_rows]),
        )
        import_id = _record_import(db, account_id, sha256, result)
        with db.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO transactions (account_id, posted_date, amount_cents, balance_cents,"
                " description, created_by_import) VALUES (%s, %s, %s, %s, %s, %s)",
                [
                    (
                        account_id,
                        row.posted_date,
                        row.amount_cents,
                        row.balance_cents,
                        row.description,
                        import_id,
                    )
                    for row in new_rows
                ],
            )
    return result


@dataclass(frozen=True)
class _Stored:
    id: int
    posted_date: date
    amount_cents: int
    balance_cents: int


def _stored_rows(db: psycopg.Connection, account_id: int) -> list[_Stored]:
    rows = db.execute(
        "SELECT id, posted_date, amount_cents, balance_cents FROM transactions"
        " WHERE account_id = %s",
        (account_id,),
    ).fetchall()
    return [_Stored(*row) for row in rows]


def _claim(rows: Sequence[Row], stored: list[_Stored]) -> list[_Stored | None]:
    """The identity rule, one to one (decision 63): the stored row each file row claims, if any.

    Two rows are the same transaction if they share amount and balance and are
    dated within 3 days. A file row claims at most one stored row and a stored
    row is claimed once. The nearest dates pair up first, so a row on a stored
    row's own date always gets it ahead of a look-alike a day or two away.
    Only rows stored before this file are offered, so rows in one file never
    match each other.
    """
    by_figures: dict[tuple[int, int], list[_Stored]] = {}
    for candidate in stored:
        figures = (candidate.amount_cents, candidate.balance_cents)
        by_figures.setdefault(figures, []).append(candidate)

    pairs = [
        (abs((candidate.posted_date - row.posted_date).days), candidate.id, index, candidate)
        for index, row in enumerate(rows)
        for candidate in by_figures.get((row.amount_cents, row.balance_cents), [])
    ]
    claims: list[_Stored | None] = [None] * len(rows)
    claimed: set[int] = set()
    for days_apart, _, index, candidate in sorted(pairs, key=lambda pair: pair[:3]):
        if days_apart <= 3 and claims[index] is None and candidate.id not in claimed:
            claims[index] = candidate
            claimed.add(candidate.id)
    return claims


def _already_imported(db: psycopg.Connection, account_id: int, sha256: str) -> ImportResult | None:
    """The result for a file whose hash is already recorded, or None if it is new.

    Importing it again changes nothing, so nothing is new or enriched this
    time, and the rows it once added count as already stored.
    """
    row = db.execute(
        "SELECT source, first_date, last_date, rows_total, rows_new + rows_matched,"
        " rows_unmatched, rows_ignored FROM imports WHERE account_id = %s AND sha256 = %s",
        (account_id, sha256),
    ).fetchone()
    if row is None:
        return None
    source, first_date, last_date, rows_total, rows_stored, rows_unmatched, rows_ignored = row
    return ImportResult(
        source=source,
        already_imported=True,
        first_date=first_date,
        last_date=last_date,
        rows_total=rows_total,
        rows_new=0,
        rows_matched=rows_stored,
        rows_enriched=0,
        rows_unmatched=rows_unmatched,
        rows_ignored=rows_ignored,
        gaps=[],
    )


def _record_import(
    db: psycopg.Connection, account_id: int, sha256: str, result: ImportResult
) -> int:
    row = db.execute(
        "INSERT INTO imports (account_id, source, sha256, first_date, last_date, rows_total,"
        " rows_new, rows_matched, rows_enriched, rows_unmatched, rows_ignored, gaps)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        (
            account_id,
            result.source,
            sha256,
            result.first_date,
            result.last_date,
            result.rows_total,
            result.rows_new,
            result.rows_matched,
            result.rows_enriched,
            result.rows_unmatched,
            result.rows_ignored,
            Jsonb(
                [
                    {"after": gap.after.isoformat(), "before": gap.before.isoformat()}
                    for gap in result.gaps
                ]
            ),
        ),
    ).fetchone()
    assert row is not None
    import_id: int = row[0]
    return import_id
