from pathlib import Path

import psycopg
import pytest

from budgie import db


def _migration_record(conn: psycopg.Connection) -> list[tuple[object, ...]]:
    return conn.execute("SELECT name, applied_at FROM schema_migrations ORDER BY name").fetchall()


def _tables(conn: psycopg.Connection) -> set[str]:
    rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
    return {name for (name,) in rows}


def test_running_the_migrations_twice_changes_nothing_the_second_time(
    empty_database_url: str,
) -> None:
    with db.connect(empty_database_url) as conn:
        first = db.migrate(conn)
        record, tables = _migration_record(conn), _tables(conn)

        second = db.migrate(conn)

        assert first == ["0001_ledger"]
        assert second == []
        assert _migration_record(conn) == record
        assert _tables(conn) == tables
        assert tables == {"schema_migrations", "accounts", "imports", "transactions"}


def _columns(conn: psycopg.Connection, table: str) -> set[str]:
    rows = conn.execute(
        "SELECT column_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND table_name = %s",
        (table,),
    ).fetchall()
    return {name for (name,) in rows}


def _indexes(conn: psycopg.Connection, table: str) -> list[tuple[list[str], bool]]:
    """Each index on the table as its columns in order, and whether it is unique."""
    rows = conn.execute(
        "SELECT array_agg(a.attname::text ORDER BY k.position), ix.indisunique"
        " FROM pg_index ix"
        " CROSS JOIN LATERAL unnest(ix.indkey) WITH ORDINALITY AS k (attnum, position)"
        " JOIN pg_attribute a ON a.attrelid = ix.indrelid AND a.attnum = k.attnum"
        " WHERE ix.indrelid = %s::regclass"
        " GROUP BY ix.indexrelid, ix.indisunique",
        (table,),
    ).fetchall()
    return [(columns, unique) for columns, unique in rows]


def test_migration_0001_creates_the_three_ledger_tables_with_their_columns(
    conn: psycopg.Connection,
) -> None:
    assert _columns(conn, "accounts") == {"id", "name", "created_at"}
    assert _columns(conn, "imports") == {
        "id",
        "account_id",
        "source",
        "sha256",
        "first_date",
        "last_date",
        "rows_total",
        "rows_new",
        "rows_matched",
        "rows_enriched",
        "rows_unmatched",
        "rows_ignored",
        "gaps",
        "created_at",
    }
    assert _columns(conn, "transactions") == {
        "id",
        "account_id",
        "posted_date",
        "purchase_date",
        "amount_cents",
        "balance_cents",
        "description",
        "raw_description",
        "created_by_import",
        "enriched_by_import",
        "created_at",
    }


def test_transactions_are_indexed_for_matching_and_by_posted_date(
    conn: psycopg.Connection,
) -> None:
    indexes = _indexes(conn, "transactions")

    # Not unique: two real rows can share an amount and a balance (decision 63).
    assert (["account_id", "amount_cents", "balance_cents"], False) in indexes
    assert (["account_id", "posted_date"], False) in indexes


def test_a_file_hash_is_unique_per_account(conn: psycopg.Connection) -> None:
    assert (["account_id", "sha256"], True) in _indexes(conn, "imports")


def test_a_test_starts_with_a_new_account_that_has_no_rows(
    conn: psycopg.Connection, account_id: int
) -> None:
    transactions = conn.execute(
        "SELECT count(*) FROM transactions WHERE account_id = %s", (account_id,)
    ).fetchone()
    imports = conn.execute(
        "SELECT count(*) FROM imports WHERE account_id = %s", (account_id,)
    ).fetchone()

    assert (transactions, imports) == ((0,), (0,))


def test_migrations_run_in_numbered_order_and_each_is_recorded(
    empty_database_url: str, tmp_path: Path
) -> None:
    (tmp_path / "0002_add_colour.sql").write_text("ALTER TABLE things ADD COLUMN colour text;")
    (tmp_path / "0010_add_size.sql").write_text("ALTER TABLE things ADD COLUMN size integer;")
    (tmp_path / "0001_things.sql").write_text("CREATE TABLE things (id integer);")

    with db.connect(empty_database_url) as conn:
        ran = db.migrate(conn, tmp_path)

        assert ran == ["0001_things", "0002_add_colour", "0010_add_size"]
        assert [name for name, _ in _migration_record(conn)] == ran
        assert _columns(conn, "things") == {"id", "colour", "size"}


def test_a_migration_added_later_runs_alone(empty_database_url: str, tmp_path: Path) -> None:
    (tmp_path / "0001_things.sql").write_text("CREATE TABLE things (id integer);")

    with db.connect(empty_database_url) as conn:
        db.migrate(conn, tmp_path)
        (tmp_path / "0002_add_colour.sql").write_text("ALTER TABLE things ADD COLUMN colour text;")

        assert db.migrate(conn, tmp_path) == ["0002_add_colour"]
        assert _columns(conn, "things") == {"id", "colour"}


def test_a_migration_that_fails_leaves_nothing_behind_and_the_ones_before_it_stay(
    empty_database_url: str, tmp_path: Path
) -> None:
    (tmp_path / "0001_things.sql").write_text("CREATE TABLE things (id integer);")
    (tmp_path / "0002_broken.sql").write_text(
        "CREATE TABLE half_made (id integer); SELECT * FROM no_such_table;"
    )

    with pytest.raises(psycopg.Error), db.connect(empty_database_url) as conn:
        db.migrate(conn, tmp_path)

    with db.connect(empty_database_url) as conn:
        assert _tables(conn) == {"schema_migrations", "things"}
        assert [name for name, _ in _migration_record(conn)] == ["0001_things"]
