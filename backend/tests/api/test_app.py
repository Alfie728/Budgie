"""Serving the built web app, and the description its types come from."""

import json
import subprocess
import sys
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from budgie import api

TODAY = date(2026, 3, 2)


@pytest.fixture
def app(client: Any) -> TestClient:
    opened: TestClient = client(TODAY)
    return opened


@pytest.mark.parametrize("path", ["/", "/t/2026-12-04?item=ti_8f3k&panel=transactions", "/any/x"])
def test_any_page_address_returns_the_one_page(app: TestClient, path: str) -> None:
    response = app.get(path)
    assert (response.status_code, response.text) == (200, "<title>Budgie</title>")


def test_a_built_file_is_served_and_nothing_outside_the_build(app: TestClient) -> None:
    assert app.get("/assets/app.js").text == "run()"
    assert app.get("/%2e%2e/secret.txt").text == "<title>Budgie</title>"


@pytest.mark.parametrize("path", ["/api", "/api/", "/api/nope", "/api/threads/a/b"])
def test_an_unknown_api_address_is_not_found(app: TestClient, path: str) -> None:
    response = app.get(path)
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"
    assert app.post("/api/nope").status_code == 404


def test_another_sites_name_for_this_machine_is_refused(app: TestClient) -> None:
    assert app.get("/api/threads", headers={"Host": "example.com"}).status_code == 400


def test_the_six_events_are_in_the_description() -> None:
    schemas = api.description()["components"]["schemas"]
    events = schemas["StreamEvent"]["discriminator"]["mapping"]
    assert set(events) == {"status", "token", "card", "approval", "done", "error"}
    printed = subprocess.run(
        [sys.executable, "-m", "budgie.cli", "api-description"], capture_output=True, check=True
    )
    assert json.loads(printed.stdout) == api.description()
