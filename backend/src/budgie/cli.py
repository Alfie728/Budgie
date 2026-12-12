"""The command line: the only way in until the API arrives in Milestone 3."""

import argparse
import sys
from collections.abc import Sequence

import psycopg

from budgie import config, db


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="budgie", description="Budgie's command line.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="run the migrations on this profile's database")
    parser.parse_args(argv)

    try:
        settings = config.load()
    except config.ConfigError as error:
        print(f"budgie: {error}", file=sys.stderr)
        return 2

    try:
        with db.connect(settings.database_url) as conn:
            ran = db.migrate(conn)
    except psycopg.OperationalError as error:
        print(f"budgie: cannot reach the {settings.profile} database: {error}", file=sys.stderr)
        return 1

    for name in ran:
        print(f"Ran {name}")
    print(f"The {settings.profile} database is up to date.")
    return 0
