import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from budgie import llm


@pytest.fixture(autouse=True)
def installation(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUDGIE_OWNER_NAME", "Robin Example")
    monkeypatch.setenv("BUDGIE_OWNER_ADDRESS", "12 Sample Parade")


def test_request_digest_covers_order_types_and_model_settings() -> None:
    a = llm.Case(id=1, merchant="Mock Cafe")
    b = llm.Case(id=2, payee="Jo Example", direction="out", memo="rent")
    kind = llm.MerchantType(slug="cafe", name="Cafe", definition="Sells coffee")
    request = llm.Request(cases=[a, b], types=[kind])
    digest = llm.request_digest(request)
    assert len(digest) == 64
    assert digest == llm.request_digest(llm.Request.model_validate_json(request.model_dump_json()))
    assert digest != llm.request_digest(llm.Request(cases=[b, a], types=[kind]))
    assert digest != llm.request_digest(llm.Request(cases=[a, b], types=[]))
    assert digest != llm.request_digest(request, job=llm.CHAT)


def test_smoke_replays_forty_development_cases_without_clients(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evals.recordings import replay

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Replay opened a provider or tracing client")

    monkeypatch.setattr(llm.Live, "__init__", forbidden)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LANGSMITH_API_KEY", raising=False)
    results = replay(session)
    assert len(results) == 40 and all(r.sent for r in results)
    for result in results:
        if result.failure:
            assert result.answer is None
        else:
            assert result.answer


@pytest.mark.parametrize(
    "problem", ["missing", "extra", "digest", "version", "id", "reply", "unused", "raw"]
)
def test_bad_recordings_fail_locally(problem: str, session: Session, tmp_path: Path) -> None:
    from evals.recordings import DIRECTORY, FILENAME, ReplayError, replay

    data = json.loads((DIRECTORY / FILENAME).read_bytes())
    first = data["batches"][0]
    if problem == "extra":
        (tmp_path / "orphan.json").write_text("{}")
    elif problem == "digest":
        first["digest"] = "0" * 64
    elif problem == "version":
        data["version"] += 1
    elif problem == "id":
        first["case_ids"].reverse()
    elif problem == "reply":
        first["outcome"] = {"answers": []}
    elif problem == "unused":
        data["batches"].append(first)
    elif problem == "raw":
        first["headers"] = {}
    if problem != "missing":
        (tmp_path / FILENAME).write_text(json.dumps(data))
    with pytest.raises(ReplayError):
        replay(session, tmp_path)


def test_recorded_refusal_writes_no_tags(session: Session, tmp_path: Path) -> None:
    from evals.recordings import DIRECTORY, FILENAME, replay

    data = json.loads((DIRECTORY / FILENAME).read_bytes())
    data["batches"][0]["outcome"] = "refusal"
    path = tmp_path / FILENAME
    original = json.dumps(data)
    path.write_text(original)
    first = replay(session, tmp_path)[:10]
    assert all(r.failure == "refusal" and r.answer is None for r in first)
    assert all(r.saved_category in (None, "uncategorised") for r in first)
    assert path.read_text() == original
