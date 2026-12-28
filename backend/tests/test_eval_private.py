"""The private check, on invented rows with no key and no network (decision 142)."""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from budgie import config, llm
from evals import private

SINCE = datetime(2026, 3, 2, tzinfo=UTC)
REAL = {
    "BUDGIE_PROFILE": "real",
    "BUDGIE_DATABASE_URL_REAL": "postgresql://example.invalid/unused",
    "BUDGIE_OWNER_NAME": "Robin Example",
    "BUDGIE_OWNER_ADDRESS": "12 Sample Parade",
    "ANTHROPIC_API_KEY": "dummy",
    "BUDGIE_REVIEW_CUTOFF": "0.5",
}


def up_row(
    name: str, cents: int, kind: str | None = "Purchase", message: str | None = None, own: str = ""
) -> dict[str, Any]:
    return {
        "attributes": {
            "description": name,
            "message": message,
            "transactionType": kind,
            "createdAt": "2026-03-04T10:00:00+11:00",
            "amount": {"value": f"{cents / 100:.2f}", "valueInBaseUnits": cents},
        },
        "relationships": {
            "category": {"data": {"id": "takeaway"}},
            "transferAccount": {"data": {"id": own} if own else None},
        },
    }


ROWS = [
    up_row("Sample Noodles", -1800),
    up_row("SAMPLE  NOODLES", -2100),
    up_row("Jo Sample", -4000, "Payment", "rent"),
    up_row("Jo Sample", -2000, "Payment", "dinner"),
    up_row("Jo Sample", 2000, "Payment Received", "dinner"),
    up_row("Mock Shoes", 5000, "Refund"),
    up_row("Rainy Day", -10000, "Transfer", own="saver"),
]


class Fake:
    """Answers every case alike and keeps the requests."""

    def __init__(self, category: str = "eating_out", confidence: float = 0.9, failures: int = 0):
        self.category, self.confidence, self.failures = category, confidence, failures
        self.requests: list[llm.Request] = []

    def tag(self, request: llm.Request) -> object:
        self.requests.append(request)
        if self.failures:
            self.failures -= 1
            raise llm.BatchFailure("timeout")
        kind = llm.Proposal(name="Noodle bar", definition="Shops selling noodles")
        return llm.Batch(
            answers=[
                llm.Answer(
                    id=c.id,
                    category=self.category,
                    merchant_type=None if c.payee else kind,
                    confidence=self.confidence,
                )
                for c in request.cases
            ]
        )


def write_labels(folder: Path, category: str = "Eating out") -> Path:
    path = folder / "labels.csv"
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, private.COLUMNS)
        writer.writeheader()
        writer.writerows({**line, "category": category} for line in private.sheet(ROWS))
    return path


@pytest.fixture
def folder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name, value in REAL.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(private, "private_folder", lambda path: path)
    return tmp_path


def test_fetch_follows_pages_and_keeps_the_key_with_up() -> None:
    seen: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        last = len(seen) == 2
        link = None if last else private.API + "transactions?page[after]=x"
        return httpx.Response(200, json={"data": [{"id": len(seen)}], "links": {"next": link}})

    client = httpx.Client(transport=httpx.MockTransport(respond))
    assert private.fetch("dummy", SINCE, client) == [{"id": 1}, {"id": 2}]
    assert seen[0].url.params["filter[since]"] == "2026-03-02T00:00:00+00:00"
    assert all(r.method == "GET" and r.url.host == "api.up.com.au" for r in seen)

    def elsewhere(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.up.com.au"
        return httpx.Response(200, json={"data": [], "links": {"next": "https://example.invalid"}})

    with pytest.raises(private.PrivateError, match="outside"):
        private.fetch("dummy", SINCE, httpx.Client(transport=httpx.MockTransport(elsewhere)))


def test_sheet_has_one_unanswered_line_per_distinct_case() -> None:
    lines = private.sheet(ROWS)
    assert [(x["name"], x["direction"], x["memo"], x["times"]) for x in lines] == [
        ("Sample Noodles", "", "", "2"),
        ("Jo Sample", "out", "rent", "1"),
        ("Jo Sample", "out", "dinner", "1"),
        ("Jo Sample", "in", "dinner", "1"),
        ("Mock Shoes", "", "", "1"),
    ]
    assert not any(x["category"] or x["also_accept"] for x in lines)
    assert {x["up_category"] for x in lines} == {"takeaway"}


def test_labels_need_a_known_category_on_every_line(tmp_path: Path) -> None:
    assert private.labelled(write_labels(tmp_path))[0].accepted == ("eating_out",)
    for category, message in (("", "no category"), ("Noodles", "unknown"), ("unsure", "No label")):
        with pytest.raises(private.PrivateError, match=message):
            private.labelled(write_labels(tmp_path, category))


def test_measure_sends_only_names_directions_and_memos(tmp_path: Path) -> None:
    fake = Fake()
    reads = private.measure(config.load(REAL), private.labelled(write_labels(tmp_path)), fake)
    assert len(fake.requests) == 3 and len(reads) == 15
    sent = {k for r in fake.requests for c in r.cases for k in c.model_dump(exclude_none=True)}
    assert sent == {"id", "merchant", "payee", "direction", "memo"}
    assert private.passed(reads, private.Mark(right_percent=100, unreviewed_mistakes=0))


def test_a_confident_mistake_fails_but_held_income_does_not_count(tmp_path: Path) -> None:
    cases = private.labelled(write_labels(tmp_path))
    wrong = private.measure(config.load(REAL), cases, Fake("travel"))
    assert sum(r.unreviewed_mistake for r in wrong if r.trial == 1) == 4
    unsure = private.measure(config.load(REAL), cases, Fake("travel", confidence=0.2))
    assert not any(r.unreviewed_mistake for r in unsure)
    assert not private.passed(unsure, private.Mark(right_percent=1, unreviewed_mistakes=0))


def test_a_transport_failure_is_retried_once(tmp_path: Path) -> None:
    cases = private.labelled(write_labels(tmp_path))
    assert len(private.measure(config.load(REAL), cases, Fake(failures=1))) == 15
    with pytest.raises(private.PrivateError, match="incomplete"):
        private.measure(config.load(REAL), cases, Fake(failures=2))


def test_run_is_dry_without_live_and_reports_only_pass_or_fail(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    write_labels(folder)
    fake = Fake()
    monkeypatch.setattr(llm.Live, "tag", lambda self, request: fake.tag(request))
    assert private.main(["run", "--folder", str(folder)]) == 0
    assert "5 cases, 0 kept local, 3 calls" in capsys.readouterr().out and not fake.requests
    assert private.main(["run", "--folder", str(folder), "--live"]) == 1
    assert "pass mark" in capsys.readouterr().err and not fake.requests

    mark = ["--right", "80", "--unreviewed", "1"]
    assert private.main(["run", "--folder", str(folder), "--live", *mark]) == 0
    output = capsys.readouterr().out
    assert "Private check: pass" in output and "Sample" not in output
    (result,) = folder.glob("result-*.json")
    assert result.stat().st_mode & 0o077 == 0
    assert json.loads(result.read_text())["mark"]["right_percent"] == 80


def test_cases_naming_the_owner_stay_local(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BUDGIE_OWNER_NAME", "Jo Sample")
    write_labels(folder)
    assert private.main(["run", "--folder", str(folder)]) == 0
    assert "2 cases, 3 kept local" in capsys.readouterr().out


def test_sheet_never_overwrites_labels(folder: Path) -> None:
    (folder / "transactions.json").write_text(json.dumps(ROWS))
    assert private.main(["sheet", "--folder", str(folder)]) == 0
    before = (folder / "labels.csv").read_text()
    assert private.main(["sheet", "--folder", str(folder)]) == 1
    assert (folder / "labels.csv").read_text() == before


def test_refuses_the_synthetic_profile_and_a_tracked_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    assert private.main(["sheet", "--folder", str(tmp_path)]) == 1
    assert "real profile" in capsys.readouterr().err
    with pytest.raises(private.PrivateError, match="gitignored"):
        private.private_folder(Path(__file__).parent)


def test_a_changed_cutoff_no_longer_matches_the_baseline(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDGIE_REVIEW_CUTOFF", "0.5")
    private.matching_baseline()
    monkeypatch.setenv("BUDGIE_REVIEW_CUTOFF", "0.6")
    with pytest.raises(private.PrivateError, match="differs"):
        private.matching_baseline()


def test_untraced_real_tagging_needs_the_private_flag() -> None:
    settings = config.load(REAL)
    with pytest.raises(config.ConfigError, match="synthetic"):
        llm.Live(settings, upload=False)
    with pytest.raises(config.ConfigError, match="never traced"):
        llm.Live(settings, upload=True, private=True)
    assert llm.Live(settings, upload=False, private=True).trace_key is None
