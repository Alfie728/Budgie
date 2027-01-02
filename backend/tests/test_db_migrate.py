from collections.abc import Iterator
from datetime import date
from typing import Any, LiteralString

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg.types.json import Jsonb
from sqlalchemy.orm import Session

from budgie import accounts, config, db, ledger, money, recurring, synth, testing
from budgie.synth import demo


def _migrate(url: str) -> list[str]:
    """`db.migrate` on its own engine, as `budgie migrate` runs it."""
    engine = db.engine(url)
    try:
        return db.migrate(engine)
    finally:
        engine.dispose()


def _migration_record(conn: psycopg.Connection) -> list[tuple[object, ...]]:
    return conn.execute("SELECT version_num FROM alembic_version").fetchall()


def _tables(conn: psycopg.Connection) -> set[str]:
    rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()
    return {name for (name,) in rows}


def test_running_the_migrations_twice_changes_nothing_the_second_time(
    empty_database_url: str,
) -> None:
    first = _migrate(empty_database_url)
    with psycopg.connect(empty_database_url) as conn:
        record, tables = _migration_record(conn), _tables(conn)

    second = _migrate(empty_database_url)

    assert first == [
        "0001_ledger",
        "0002_categorise",
        "0003_plan",
        "0004_plan_evidence",
        "0005_confidence",
        "0006_threads",
        "0007_chat",
        "0008_bank_accounts",
    ]
    assert second == []
    with psycopg.connect(empty_database_url) as conn:
        assert _migration_record(conn) == record == [("0008_bank_accounts",)]
        assert _tables(conn) == tables
    assert tables == {
        "alembic_version",
        "accounts",
        "bank_accounts",
        "imports",
        "transactions",
        "categories",
        "merchants",
        "merchant_aliases",
        "merchant_types",
        "cycle_settings",
        "cycles",
        "recurring",
        "savings_goals",
        "budget_lines",
        "budget_payers",
        "budget_amounts",
        "category_mappings",
        "threads",
        "thread_items",
    }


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


def test_migrations_create_the_ledger_tables_with_their_columns(
    reader: psycopg.Connection,
) -> None:
    assert _columns(reader, "bank_accounts") == {"id", "account_id", "bank", "created_at"}
    assert _columns(reader, "accounts") == {"id", "name", "created_at"}
    assert _columns(reader, "imports") == {
        "id",
        "account_id",
        "bank_account_id",
        "source",
        "sha256",
        "first_date",
        "last_date",
        "received_on",
        "rows_total",
        "rows_new",
        "rows_matched",
        "rows_enriched",
        "rows_unmatched",
        "rows_ignored",
        "gaps",
        "created_at",
    }
    assert _columns(reader, "transactions") == {
        "id",
        "account_id",
        "bank_account_id",
        "posted_date",
        "purchase_date",
        "amount_cents",
        "balance_cents",
        "description",
        "raw_description",
        "created_by_import",
        "enriched_by_import",
        "override",
        "merchant_id",
        "merchant",
        "location",
        "memo",
        "category",
        "source",
        "created_at",
    }


def test_transactions_are_indexed_for_matching_and_by_posted_date(
    reader: psycopg.Connection,
) -> None:
    indexes = _indexes(reader, "transactions")

    # Not unique: two real rows can share an amount and a balance (decision 63).
    assert (["account_id", "amount_cents", "balance_cents"], False) in indexes
    assert (["account_id", "posted_date"], False) in indexes


def test_a_file_hash_is_unique_per_account(reader: psycopg.Connection) -> None:
    assert (["account_id", "sha256"], True) in _indexes(reader, "imports")


def test_a_test_starts_with_a_new_account_that_has_no_rows(
    reader: psycopg.Connection, account_id: int
) -> None:
    transactions = reader.execute(
        "SELECT count(*) FROM transactions WHERE account_id = %s", (account_id,)
    ).fetchone()
    imports = reader.execute(
        "SELECT count(*) FROM imports WHERE account_id = %s", (account_id,)
    ).fetchone()

    assert (transactions, imports) == ((0,), (0,))


# Alembic's record of which migrations ran, which `0001_ledger.sql` never made.
_BOOKKEEPING = ["alembic_version"]


def _schema(conn: psycopg.Connection) -> dict[str, list[tuple[object, ...]]]:
    """Every column, constraint and index in the public schema, as Postgres describes them."""
    columns = conn.execute(
        "SELECT c.relname, a.attnum, a.attname, format_type(a.atttypid, a.atttypmod),"
        " a.attnotnull, a.attidentity, pg_get_expr(d.adbin, d.adrelid)"
        " FROM pg_attribute a"
        " JOIN pg_class c ON c.oid = a.attrelid"
        " JOIN pg_namespace n ON n.oid = c.relnamespace"
        " LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum"
        " WHERE n.nspname = 'public' AND c.relkind = 'r' AND a.attnum > 0"
        " AND NOT a.attisdropped AND c.relname::text <> ALL (%s)"
        " ORDER BY c.relname, a.attnum",
        (_BOOKKEEPING,),
    ).fetchall()
    constraints = conn.execute(
        "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)"
        " FROM pg_constraint WHERE connamespace = 'public'::regnamespace"
        " AND conrelid::regclass::text <> ALL (%s)"
        " ORDER BY 1, 2",
        (_BOOKKEEPING,),
    ).fetchall()
    indexes = conn.execute(
        "SELECT tablename, indexname, indexdef FROM pg_indexes"
        " WHERE schemaname = 'public' AND tablename::text <> ALL (%s) ORDER BY 1, 2",
        (_BOOKKEEPING,),
    ).fetchall()
    return {"columns": columns, "constraints": constraints, "indexes": indexes}


def test_the_alembic_migration_creates_the_same_schema_as_the_old_0001_ledger_sql(
    empty_database_url: str, old_sql_database_url: str
) -> None:
    with psycopg.connect(old_sql_database_url) as conn:
        old = _schema(conn)

    _ledger_only(empty_database_url)
    with psycopg.connect(empty_database_url) as conn:
        new = _schema(conn)

    assert len(old["columns"]) == 3 + 14 + 11
    assert new == old


def _alembic_check(url: str) -> None:
    """`alembic check`: raises if the mapped classes and the database differ."""
    engine = db.engine(url)
    try:
        with engine.connect() as connection:
            config = Config()
            config.set_main_option("script_location", str(db.MIGRATIONS_DIR))
            config.attributes["connection"] = connection
            command.check(config)
    finally:
        engine.dispose()


def test_alembic_finds_no_difference_between_the_mapped_classes_and_the_migrations(
    empty_database_url: str,
) -> None:
    _migrate(empty_database_url)

    _alembic_check(empty_database_url)


def _ledger_only(url: str) -> None:
    engine = db.engine(url)
    with engine.begin() as connection:
        config = Config()
        config.set_main_option("script_location", str(db.MIGRATIONS_DIR))
        config.attributes["connection"] = connection
        command.upgrade(config, "0001_ledger")
    engine.dispose()


def test_categorisation_upgrade_keeps_history_and_seeds_old_and_new_accounts(
    empty_database_url: str,
) -> None:
    from sqlalchemy.orm import Session

    from budgie import accounts, categorise, ledger

    _ledger_only(empty_database_url)
    with psycopg.connect(empty_database_url) as conn:
        conn.execute("INSERT INTO accounts (name) VALUES ('Earlier')")
        conn.execute(
            "INSERT INTO imports (account_id, source, sha256, rows_total, rows_new,"
            " rows_matched, rows_enriched, rows_unmatched, rows_ignored)"
            " VALUES (1, 'csv', 'example', 1, 1, 0, 0, 0, 0)"
        )
        conn.execute(
            "INSERT INTO transactions (account_id, posted_date, amount_cents,"
            " balance_cents, description, created_by_import)"
            " VALUES (1, '2026-12-01', -100, 100, 'Example Shop', 1)"
        )
    assert _migrate(empty_database_url) == [
        "0002_categorise",
        "0003_plan",
        "0004_plan_evidence",
        "0005_confidence",
        "0006_threads",
        "0007_chat",
        "0008_bank_accounts",
    ]
    assert _migrate(empty_database_url) == []
    engine = db.engine(empty_database_url)
    with Session(engine) as session:
        assert ledger.movements(session, 1)[0].description == "Example Shop"
        assert categorise.run(session, 1).pending == 1
        assert ledger.movements(session, 1)[0].category == "uncategorised"
        new = accounts.create(session)
        categories = categorise.categories(session, 1)
        assert categories == categorise.categories(session, new)
        assert len(categories) == len({c.slug for c in categories}) == 36
        assert {c.slug for c in categories if not c.spending} == {
            "income",
            "savings",
            "own_account_transfer",
            "excluded",
        }
        assert all(c.definition and c.example and c.group and c.name for c in categories)
    engine.dispose()


def test_plan_upgrade_preserves_confirmed_amounts_and_limits_old_payer_corrections(
    empty_database_url: str,
) -> None:
    from datetime import date

    from sqlalchemy.orm import Session

    from budgie import accounts, categorise, ledger, money

    engine = db.engine(empty_database_url)
    with engine.begin() as connection:
        config = Config()
        config.set_main_option("script_location", str(db.MIGRATIONS_DIR))
        config.attributes["connection"] = connection
        command.upgrade(config, "0003_plan")
    with Session(engine) as session, session.begin():
        account = accounts.create(session)
    with psycopg.connect(empty_database_url) as conn:
        conn.execute("""
            INSERT INTO cycle_settings (account_id,effective,rhythm,payday,buffer)
              VALUES (1,'2026-01-05','weekly','2026-01-05',5000);
            INSERT INTO savings_goals (account_id,effective,target,expected)
              VALUES (1,'2026-01-05',10000,100000);
            INSERT INTO budget_lines (account_id,effective,slug,kind,speed)
              VALUES (1,'2026-01-05','fitness','fixed','next bill');
            INSERT INTO category_mappings (account_id,effective,slug,category)
              VALUES (1,'2026-01-05','fitness','fitness');
            INSERT INTO budget_amounts (account_id,effective,slug,cents,since)
              VALUES (1,'2026-01-05','fitness',1500,'2026-01-05');
            INSERT INTO merchants (account_id,key,name,correction)
              VALUES (1,'["mock market", null, ""]','Mock Market','income');
            INSERT INTO imports (account_id,source,sha256,rows_total,rows_new,rows_matched,
                                 rows_enriched,rows_unmatched,rows_ignored)
              VALUES (1,'csv','example',2,2,0,0,0,0);
            INSERT INTO transactions (account_id,posted_date,amount_cents,balance_cents,
                description,created_by_import,merchant_id,category,source,override)
              VALUES (1,'2026-01-03',-200,100,'Mock Market',1,1,'income','user',false),
                     (1,'2026-01-04',-100,0,'Mock Market',1,1,'income','user',true);
            INSERT INTO recurring (account_id,merchant_id,incoming,confirmed_on,evidence)
              VALUES (1,1,true,'2026-01-05','{"category":null}');
        """)
    assert db.migrate(engine) == [
        "0004_plan_evidence",
        "0005_confidence",
        "0006_threads",
        "0007_chat",
        "0008_bank_accounts",
    ]
    with Session(engine) as session:
        approved = money.plan(session, account, date(2026, 1, 6))
        assert approved and (approved.target, approved.expected) == (10000, 100000)
        assert approved.lines["fitness"].speed == "next_bill"
        old, exception = ledger.movements(session, account)
        assert old.category == "uncategorised" and exception.category == "income"
        ledger.import_file(
            session,
            account,
            b'"Transaction Date","Description","Amount","Balance"\n'
            b'"06/01/2026","Mock Market","-1","99"\n'
            b'"05/01/2026","Mock Market","100","100"',
        )
        categorise.run(session, account)
        income, purchase = ledger.movements(session, account, start=date(2026, 1, 5))
        assert income.category == "income" and purchase.category == "uncategorised"
    engine.dispose()


def test_confidence_upgrade_preserves_review_and_missing_scores(empty_database_url: str) -> None:
    engine = db.engine(empty_database_url)
    try:
        with engine.begin() as connection:
            command.upgrade(db._alembic_config(connection), "0004_plan_evidence")
            connection.exec_driver_sql("INSERT INTO accounts (name) VALUES ('Earlier')")
            connection.exec_driver_sql("""
                INSERT INTO merchants (account_id, key, name, confidence, review)
                VALUES (1, 'bay', 'Bay', 'low', 'low'),
                       (1, 'hill', 'Hill', 'medium', NULL),
                       (1, 'lake', 'Lake', 'high', NULL),
                       (1, 'park', 'Park', NULL, 'unresolved')
            """)
        assert db.migrate(engine) == [
            "0005_confidence",
            "0006_threads",
            "0007_chat",
            "0008_bank_accounts",
        ]
        with engine.connect() as connection:
            assert connection.exec_driver_sql(
                "SELECT confidence, review FROM merchants ORDER BY key"
            ).all() == [(0.0, "low"), (0.5, None), (1.0, None), (None, "unresolved")]
    finally:
        engine.dispose()


def test_files_already_imported_arrived_on_the_day_they_were_stored(
    empty_database_url: str,
) -> None:
    engine = db.engine(empty_database_url)
    try:
        with engine.begin() as connection:
            command.upgrade(db._alembic_config(connection), "0005_confidence")
            connection.exec_driver_sql("INSERT INTO accounts (name) VALUES ('Earlier')")
            # 8pm on Sunday in London is already Monday in Sydney.
            connection.exec_driver_sql("""
                INSERT INTO imports (account_id, source, sha256, rows_total, rows_new,
                    rows_matched, rows_enriched, rows_unmatched, rows_ignored, created_at)
                VALUES (1, 'csv', 'a', 1, 1, 0, 0, 0, 0, '2026-03-01 20:00+00')
            """)
        assert db.migrate(engine) == ["0006_threads", "0007_chat", "0008_bank_accounts"]
        with engine.connect() as connection:
            received = connection.exec_driver_sql("SELECT received_on FROM imports").scalar_one()
        assert received == date(2026, 3, 2)
    finally:
        engine.dispose()


# A Milestone 2 database, in an order that never points at a row not yet there.
_MILESTONE_2 = (
    "accounts",
    "categories",
    "merchant_types",
    "merchants",
    "merchant_aliases",
    "imports",
    "transactions",
    "recurring",
    "cycle_settings",
    "cycles",
    "savings_goals",
    "budget_lines",
    "budget_payers",
    "budget_amounts",
    "category_mappings",
)


def _rows(conn: psycopg.Connection, table: LiteralString) -> list[dict[str, Any]]:
    return [row for (row,) in conn.execute(f"SELECT to_jsonb(t) FROM {table} t ORDER BY t")]


def _copy_to_milestone_2(source: str, target: str) -> None:
    """The same person in the tables as Milestone 2 left them."""
    engine = db.engine(target)
    with engine.begin() as connection:
        command.upgrade(db._alembic_config(connection), "0005_confidence")
    engine.dispose()
    with psycopg.connect(source) as old, psycopg.connect(target) as new:
        for table in _MILESTONE_2:
            known = _columns(new, table)
            rows = [{k: v for k, v in row.items() if k in known} for row in _rows(old, table)]
            new.execute(
                f"INSERT INTO {table} OVERRIDING SYSTEM VALUE"
                f" SELECT * FROM jsonb_populate_recordset(NULL::{table}, %s)",
                (Jsonb(rows),),
            )
            if "id" in known:
                new.execute(
                    f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), max(id)) FROM {table}"
                )


@pytest.fixture
def own_database_url(server_url: str, template_name: str) -> Iterator[str]:
    """A migrated database that no other test adds a person to."""
    with testing.temporary_database(server_url, template=template_name) as url:
        yield url


def _figures(session: Session, account: int, as_of: date) -> list[object]:
    return [
        ledger.movements(session, account),
        ledger.coverage(session, account, as_of),
        recurring.detect(session, account, as_of),
        money.plan(session, account, as_of),
        money.overview(session, account, as_of),
    ]


def test_a_milestone_2_database_moves_to_one_commbank_account_with_every_figure_unchanged(
    own_database_url: str, empty_database_url: str
) -> None:
    day = date(2026, 11, 25)
    settings = config.load({})
    before, after = db.engine(own_database_url), db.engine(empty_database_url)
    with Session(before) as session:
        account = accounts.the_account(session)
        session.commit()
        demo.load(session, account, "monthly", day, settings)
        session.commit()
    _copy_to_milestone_2(own_database_url, empty_database_url)

    assert db.migrate(after) == ["0006_threads", "0007_chat", "0008_bank_accounts"]

    with psycopg.connect(empty_database_url) as conn:
        ((bank_account, holder, bank),) = conn.execute(
            "SELECT id, account_id, bank FROM bank_accounts"
        )
        assert (holder, bank) == (account, "commbank")
        for table in ("imports", "transactions"):
            assert {row["bank_account_id"] for row in _rows(conn, table)} == {bank_account}
    later = synth.generate(1, synth.LAST_DAY, profile="synthetic", persona="monthly")
    with Session(before) as left, Session(after) as moved:
        figures = _figures(left, account, day)
        overview = figures[-1]
        assert isinstance(overview, money.Overview) and overview.safe_to_spend
        assert _figures(moved, account, day) == figures
        left.commit()
        moved.commit()
        # The next export lands on the moved rows as it would have before.
        result = ledger.import_file(moved, account, later.export)
        assert result.rows_new and result.rows_matched and not result.gaps
        assert ledger.import_file(left, account, later.export) == result
    before.dispose()
    after.dispose()


def test_the_chat_memory_has_its_own_schema(empty_database_url: str) -> None:
    _migrate(empty_database_url)
    _migrate(empty_database_url)
    memory = db.checkpoints(empty_database_url)
    try:
        assert (
            memory.get_tuple({"configurable": {"thread_id": "none", "checkpoint_ns": ""}}) is None
        )
    finally:
        db.close(memory)
    with psycopg.connect(empty_database_url) as conn:
        rows = conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'chat'").fetchall()
    assert {"checkpoints", "checkpoint_blobs", "checkpoint_writes"} <= {name for (name,) in rows}
