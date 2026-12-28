"""The judge and the confidence experiment, with invented replies and no network."""

import json
import socket
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest
from pydantic import SecretStr

from budgie import config, llm
from evals import judge
from evals.dataset import build
from evals.judge import Jev, Label, Opinion, Opus, Pair, main
from evals.report import CaseResult
from evals.runner import Outcome
from evals.score import Scores

PAIR = Pair(planted="pet_store", name="Pet shop", definition="Sells pet supplies")


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected network connection")

    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    monkeypatch.setattr(judge, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(judge, "CALIBRATION", tmp_path / "calibration.json")


def _jev(reply: Any) -> tuple[Jev, list[httpx.Request]]:
    sent: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, httpx.Response) else httpx.Response(200, json=reply)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    return Jev(config.load({"TYPESAFE_API_KEY": "dummy"}), client), sent


def _score(*levels: object, model: str = llm.JEV) -> dict[str, Any]:
    answer = {"type": "score", "probabilities": {str(n): v for n, v in enumerate(levels)}}
    return {"model": model, "answers": {"answer": answer}}


def _opinions(rows: tuple[Label, ...], missed: int = 0, flagged: int = 0) -> list[Opinion]:
    """Right answers, except for the first few near misses and matches."""
    wrong = [r for r in rows if not r.same][:missed] + [r for r in rows if r.same][:flagged]
    return [Opinion(same=r.same != (r in wrong)) for r in rows]


def test_labels_leave_out_types_only_the_held_out_cases_use() -> None:
    rows = judge.labels()
    data = build()
    planted = {e.event.merchant_type for e in data.development}
    assert {r.planted for r in rows} <= planted
    assert sum(not r.same for r in rows if r.before_prompt) == 5


@pytest.mark.parametrize(
    "missed, flagged, passed", [(0, 0, True), (2, 1, True), (3, 0, False), (0, 2, False)]
)
def test_both_bars_must_hold(missed: int, flagged: int, passed: bool) -> None:
    rows = judge.labels()
    run = judge.grade(rows, _opinions(rows, missed, flagged))
    assert (run.caught, run.flagged, run.passed) == (10 - missed, flagged, passed)


def test_a_failed_call_counts_against_the_judge() -> None:
    rows = judge.labels()
    run = judge.grade(rows, [Opinion(failure="invalid")] * 30)
    assert (run.caught, run.flagged, run.failures, run.passed) == (0, 20, 30, False)


def test_jev_sends_one_pair_and_adds_the_two_matching_levels() -> None:
    jev, sent = _jev(_score(0.25, 0.25, 0.25, 0.25))
    assert jev(PAIR) == Opinion(same=True, probability=0.5, levels=[0.25] * 4)
    body = json.loads(sent[0].content)
    assert body["model"] == "jev-1.16.0"
    assert body["state"] == {
        "known_type": "pet store",
        "proposed_type": {"name": "Pet shop", "definition": "Sells pet supplies"},
    }
    assert sent[0].headers["authorization"] == "Bearer dummy"
    assert body["questions"]["answer"]["type"] == "score"
    # The average level is 1.5 here, but most of the probability is on "different".
    assert _jev(_score(0.51, 0.0, 0.0, 0.49))[0](PAIR).same is False


def test_the_confidence_question_stays_a_noul() -> None:
    reply = {"model": llm.JEV, "answers": {"answer": {"type": "noul", "noul": 0.8}}}
    assert _jev(reply)[0].probability({}, judge.CATEGORY_QUESTION) == 0.8
    reply["answers"] = {"answer": {"type": "noul", "noul": 1.2}}
    with pytest.raises(llm.BatchFailure, match="invalid"):
        _jev(reply)[0].probability({}, judge.CATEGORY_QUESTION)


@pytest.mark.parametrize(
    "reply, failure, calls",
    [
        (httpx.ReadTimeout("slow"), "timeout", 2),
        (httpx.Response(429), "provider", 2),
        (_score(0.0, 0.0, 0.0, 0.2), "invalid", 1),
        (_score(0.0, 0.0, 1.0), "invalid", 1),
        (_score(0.0, 0.0, 0.0, 1.0, model="jev-other"), "invalid", 1),
        ({"answers": {}}, "invalid", 1),
    ],
)
def test_jev_failures_are_never_a_no(reply: Any, failure: llm.Failure, calls: int) -> None:
    jev, sent = _jev(reply)
    assert judge.attempt(jev, PAIR) == Opinion(failure=failure)
    assert len(sent) == calls


@pytest.mark.parametrize("stop", ["end_turn", "refusal"])
def test_opus_writes_its_reason_before_its_verdict(
    stop: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    wire: list[dict[str, Any]] = []

    def respond(transport: httpx2.HTTPTransport, request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        wire.append(body)
        text = json.dumps({"reason": "Both sell pet supplies.", "same": True})
        return httpx2.Response(
            200,
            json={
                "id": "fixture",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "stop_reason": stop,
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
                "content": [{"type": "text", "text": text}],
            },
        )

    monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", respond)
    opinion = judge.attempt(Opus(config.load({"ANTHROPIC_API_KEY": "dummy"})), PAIR)
    if stop == "refusal":
        assert opinion == Opinion(failure="refusal")
    else:
        assert opinion == Opinion(same=True, reason="Both sell pet supplies.")
    assert len(wire) == 1
    schema = wire[0]["output_config"]["format"]["schema"]
    assert list(schema["properties"]) == ["reason", "same"]
    assert wire[0]["output_config"]["effort"] == "medium"
    assert wire[0]["model"] == "claude-opus-5-5"


def test_no_candidate_is_the_tagging_model_and_the_cheapest_comes_first() -> None:
    assert [k.model for k in judge.CANDIDATES] == ["jev-1.16.0", "claude-opus-5-5"]
    assert llm.TAGGING.model not in {k.model for k in judge.CANDIDATES}


@pytest.fixture
def scripted(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """Both candidates answer from the labels. The value is how many near misses each misses."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy")
    monkeypatch.setenv("TYPESAFE_API_KEY", "dummy")
    missed = {Jev.model: 0, Opus.model: 0}
    answers = {(r.planted, r.name): r.same for r in judge.labels()}
    near = [key for key, same in answers.items() if not same]

    def reply(self: Jev | Opus, pair: Pair) -> Opinion:
        key = (pair.planted, pair.name)
        same = answers.get(key, pair.name != "Bakery") or key in near[: missed[self.model]]
        return Opinion(same=same, reason="Invented." if isinstance(self, Opus) else None)

    monkeypatch.setattr(Jev, "__call__", reply)
    monkeypatch.setattr(Opus, "__call__", reply)
    return missed


def test_calibration_picks_the_cheapest_that_passes_every_run(
    scripted: dict[str, int], capsys: pytest.CaptureFixture[str]
) -> None:
    scripted[Jev.model] = 3
    assert main(["calibrate", "--live"]) == 0
    assert "Chosen judge: claude-opus-5-5." in capsys.readouterr().out
    record = judge.Calibration.model_validate_json(judge.CALIBRATION.read_bytes())
    assert [(c.passed, [r.caught for r in c.runs]) for c in record.candidates] == [
        (False, [7, 7, 7]),
        (True, [10, 10, 10]),
    ]
    (directory,) = judge.RESULTS.iterdir()
    lines = [json.loads(line) for line in (directory / "labels.jsonl").read_text().splitlines()]
    assert len(lines) == 180
    assert lines[-1]["opinion"]["reason"] == "Invented." and lines[-1]["case"]["planted"]
    # The same question on the same labels gets one result.
    assert main(["calibrate", "--live"]) == 1


def test_a_changed_question_reruns_only_its_own_judge(
    scripted: dict[str, int], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    scripted[Jev.model] = 3
    assert main(["calibrate", "--live"]) == 0
    before = judge.Calibration.model_validate_json(judge.CALIBRATION.read_bytes())
    monkeypatch.setattr(Jev, "version", "changed")
    scripted.update({Jev.model: 0, Opus.model: 3})
    capsys.readouterr()
    assert main(["calibrate", "--live"]) == 0
    assert capsys.readouterr().out.startswith("90 calls: 90 jev-1.16.0\n")
    after = judge.Calibration.model_validate_json(judge.CALIBRATION.read_bytes())
    assert after.candidates[1] == before.candidates[1]
    assert after.chosen == Jev.model


def test_an_untrusted_judge_gives_no_score(
    scripted: dict[str, int], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["score", "unused"]) == 1
    assert "Calibrate" in capsys.readouterr().err
    scripted.update({Jev.model: 3, Opus.model: 3})
    assert main(["calibrate", "--live"]) == 0
    assert main(["score", "unused"]) == 1
    assert "No candidate passed" in capsys.readouterr().err
    judge.CALIBRATION.unlink()
    scripted.update({Jev.model: 0})
    assert main(["calibrate", "--live"]) == 0
    assert judge.chosen() is Jev
    monkeypatch.setattr(Jev, "version", "changed")
    assert main(["score", "unused"]) == 1
    assert "changed" in capsys.readouterr().err


def _case(trial: int, example: Any, category: str, name: str | None, number: float) -> str:
    """One saved line, scored as the evaluator would score it."""
    kind = llm.Proposal(name=name, definition="Invented") if name else "fast_food"
    row = CaseResult(
        trial=trial,
        call=1,
        case_id=example.id,
        persona=example.persona,
        purpose=example.purpose,
        difficulty=example.difficulty,
        kind="merchant",
        accepted_categories=example.accepted_categories,
        accepted_types=example.accepted_types,
        outcome=Outcome(
            sent=True,
            answer=llm.Answer(id=1, category=category, merchant_type=kind, confidence=number),
            failure=None,
            saved_category=category,
        ),
        scores=Scores(
            category=category in example.accepted_categories,
            propose=True if name else None,
        ),
    )
    return row.model_dump_json()


@pytest.fixture
def saved(tmp_path: Path) -> Path:
    """A small development run: a repeated proposal, a wrong type and a wrong category."""
    report = json.loads((judge.ROOT / "evals/baselines/categorisation.json").read_bytes())
    report["split"] = "development"
    report["versions"]["dataset"] = build().version
    for trial in report["trials"]:
        del trial["held"]  # As in the runs saved before decision 141.
    folder = tmp_path / "saved"
    folder.mkdir()
    (folder / "report.json").write_text(json.dumps(report))
    by_name = {e.event.brand: e for e in build().development}
    garage, burger = by_name["Birch Auto Repair"], by_name["KFC"]
    lines = [
        _case(1, garage, "car_maintenance", "Auto repair", 0.9),
        _case(2, garage, "car_maintenance", "Auto repair", 0.4),
        _case(3, garage, "shopping", "Bakery", 0.9),
        _case(1, burger, "eating_out", None, 0.9),
    ]
    (folder / "cases.jsonl").write_text("\n".join(lines) + "\n")
    return folder


def test_score_asks_once_per_distinct_proposal(
    scripted: dict[str, int], saved: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["calibrate", "--live"]) == 0
    capsys.readouterr()
    assert main(["score", str(saved)]) == 0
    assert capsys.readouterr().out.startswith("2 calls: jev-1.16.0\nNothing was sent.")
    assert main(["score", str(saved), "--live"]) == 0
    out = capsys.readouterr().out
    assert "not in the joint figure" in out and "development at 10 per call 2/3." in out


def test_confidence_compares_both_numbers_on_the_same_answers(
    saved: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    asked: list[dict[str, Any]] = []

    def reply(self: Jev, state: dict[str, Any], question: dict[str, Any]) -> float:
        asked.append(state)
        return 0.1 if state["category"]["name"] == "Shopping" else 0.8

    monkeypatch.setenv("TYPESAFE_API_KEY", "dummy")
    monkeypatch.setattr(Jev, "probability", reply)
    assert main(["confidence", str(saved), "--live"]) == 0
    assert len(asked) == 3
    assert {a["transaction"]["bank_description"] for a in asked} == {"Birch Auto Repair", "KFC"}
    assert "accepted" not in json.dumps(asked)
    out = capsys.readouterr().out
    (result,) = json.loads(out[out.index("[") :])
    assert (result["right"], result["wrong"], result["wrong_cases"]) == (3, 1, 1)
    assert result["tagger"] == {
        "separation": pytest.approx(1 / 3),
        "wrong_kept": 1,
        "right_reviewed": 1,
    }
    assert result["jev"] == {"separation": 1.0, "wrong_kept": 0, "right_reviewed": 0}


def test_separation() -> None:
    assert judge.separation([0.9, 0.5], [0.5]) == 0.75
    assert judge.separation([0.9], []) is None


@pytest.mark.parametrize("command", ["calibrate", "score", "confidence"])
def test_real_profile_stops_before_any_client(
    command: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Opened a client on the real profile")

    monkeypatch.setenv("BUDGIE_PROFILE", "real")
    monkeypatch.setenv("BUDGIE_DATABASE_URL_REAL", "postgresql://example.invalid/unused")
    monkeypatch.setattr(httpx, "Client", forbidden)
    monkeypatch.setattr(llm, "ask", forbidden)
    folders = [] if command == "calibrate" else ["unused"]
    assert main([command, *folders, "--live"]) == 2
    assert "synthetic" in capsys.readouterr().err


def test_calibration_needs_both_keys_before_the_first_call(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Called a model without both keys")

    monkeypatch.setattr(Jev, "__call__", forbidden)
    assert main(["calibrate"]) == 0
    assert capsys.readouterr().out.startswith("180 calls: 90 jev-1.16.0, 90 claude-opus-5-5")
    monkeypatch.setenv("TYPESAFE_API_KEY", "dummy")
    assert main(["calibrate", "--live"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().err
    assert SecretStr("dummy") == config.load().typesafe_key
