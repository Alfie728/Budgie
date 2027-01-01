"""The API through FastAPI's test client, on this file's own database (decision 94)."""

from collections.abc import Callable, Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from budgie import api, categorise, ledger
from budgie.agents import Chat

# Days before or after `MONDAY`, a description and signed cents.
Entry = tuple[int, str, int]
MONDAY = date(2026, 3, 2)

Client = Callable[..., TestClient]
Upload = Callable[..., None]


@pytest.fixture
def web(tmp_path: Path) -> Path:
    """A stand-in for the built web app."""
    (tmp_path / "dist" / "assets").mkdir(parents=True)
    (tmp_path / "dist" / "index.html").write_text("<title>Budgie</title>")
    (tmp_path / "dist" / "assets" / "app.js").write_text("run()")
    (tmp_path / "secret.txt").write_text("outside the build")
    return tmp_path / "dist"


@pytest.fixture
def client(engine: Engine, account_id: int, web: Path) -> Iterator[Client]:
    """`client(day)` is the app as it is on that day, for this test's account."""
    opened: list[TestClient] = []

    def on(day: date, chat: Chat | None = None) -> TestClient:
        app = api.create_app(engine, lambda: day, web, chat=chat)
        app.dependency_overrides[api.current_account] = lambda: account_id
        opened.append(TestClient(app, base_url="http://localhost"))
        return opened[-1]

    yield on
    for each in opened:
        each.close()


@pytest.fixture
def upload(session: Session, account_id: int) -> Upload:
    """Import an export with an unbroken balance chain, and sort it by local rules."""

    def take(entries: list[Entry], *, received: date | None = None, closing: int = 200000) -> None:
        lines = ['"Transaction Date","Description","Amount","Balance"']
        for offset, name, cents in sorted(entries, reverse=True):
            day = MONDAY + timedelta(days=offset)
            amount, balance = Decimal(cents) / 100, Decimal(closing) / 100
            lines.append(f'"{day:%d/%m/%Y}","{name}","{amount:.2f}","{balance:.2f}"')
            closing -= cents
        data = "\n".join(lines).encode()
        ledger.import_file(session, account_id, data, received_on=received)
        categorise.run(session, account_id)
        session.commit()

    return take
