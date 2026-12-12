"""Connecting, and the migration runner.

Migrations are numbered SQL files, run in order, each in its own transaction,
and recorded in `schema_migrations`. Forward only: undoing one means restoring
the backup taken before it (decision 67).
"""

from pathlib import Path

import psycopg

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url)


def migrate(conn: psycopg.Connection, migrations_dir: Path = MIGRATIONS_DIR) -> list[str]:
    """Run every migration not yet recorded. Returns the names it ran, in order."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " name text PRIMARY KEY,"
        " applied_at timestamptz NOT NULL DEFAULT now())"
    )
    applied = {name for (name,) in conn.execute("SELECT name FROM schema_migrations")}
    conn.commit()

    ran = []
    for path in sorted(migrations_dir.glob("[0-9][0-9][0-9][0-9]_*.sql")):
        if path.stem in applied:
            continue
        with conn.transaction():
            conn.execute(path.read_bytes())
            conn.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (path.stem,))
        ran.append(path.stem)
    return ran
