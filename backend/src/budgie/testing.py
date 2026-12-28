"""Disposable PostgreSQL databases shared by plain tests and synthetic evals."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg import sql
from sqlalchemy import make_url


@contextmanager
def temporary_database(server_url: str, template: str | None = None) -> Iterator[str]:
    """Create a database, give its address, and drop it afterwards."""
    name = f"budgie_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server_url, autocommit=True) as server:
        create(server, name, template=template)
    try:
        yield database_url(server_url, name)
    finally:
        with psycopg.connect(server_url, autocommit=True) as server:
            drop(server, name)


def database_url(server_url: str, name: str) -> str:
    """The address of database `name` on the test server, which psycopg and SQLAlchemy both read."""
    return make_url(server_url).set(database=name).render_as_string(hide_password=False)


def create(server: psycopg.Connection, name: str, template: str | None = None) -> None:
    statement = sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name))
    if template is not None:
        statement += sql.SQL(" TEMPLATE {}").format(sql.Identifier(template))
    server.execute(statement)


def drop(server: psycopg.Connection, name: str) -> None:
    server.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
