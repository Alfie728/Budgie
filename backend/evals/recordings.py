"""Only explicit recording writes. Replay never opens a client (decision 121)."""

from pathlib import Path
from typing import Literal

from sqlalchemy.orm import Session

from budgie import config, llm
from budgie.model import Model

from .dataset import Example, build, calls
from .guard import Guard
from .runner import Outcome, observe

DIRECTORY = Path(__file__).parent / "recordings"
FILENAME = "categorisation.json"


class Recording(Model):
    case_ids: tuple[str, ...]  # Planted order. The digest binds the actual request order.
    digest: str
    outcome: llm.Batch | llm.Failure


class Archive(Model):
    version: Literal[1]
    source: Literal["scripted", "live-development"]
    batches: tuple[Recording, ...]


class ReplayError(RuntimeError):
    """A local recording cannot reproduce the development request."""


def _checked(results: tuple[Outcome, ...]) -> llm.Batch | llm.Failure:
    if not all(r.sent for r in results):
        raise ReplayError("Incomplete recording")
    failure = results[0].failure
    if failure and all(r.failure == failure for r in results):
        return failure
    answers = [r.answer for r in results if r.answer]
    if len(answers) != len(results):
        raise ReplayError("Missing checked answer")
    return llm.Batch(answers=sorted(answers, key=lambda answer: answer.id))


class _Playback:
    def __init__(self, recording: Recording):
        self.recording = recording

    def tag(self, request: llm.Request) -> object:
        if llm.request_digest(request) != self.recording.digest:
            raise ReplayError("Changed request")
        outcome = self.recording.outcome
        reply = llm.BatchFailure(outcome) if isinstance(outcome, str) else outcome
        return llm.Scripted([(request.cases, reply)]).tag(request)


def replay(session: Session, directory: Path = DIRECTORY) -> list[Outcome]:
    Guard(config.load())
    try:
        if set(directory.glob("*.json")) != {directory / FILENAME}:
            raise ReplayError("Missing or unused recording")
        archive = Archive.model_validate_json((directory / FILENAME).read_bytes())
    except (ValueError, OSError):
        raise ReplayError("Invalid recording") from None
    batches = tuple(calls(build().smoke))
    if len(batches) != len(archive.batches):
        raise ReplayError("Missing or unused batch")
    results: list[Outcome] = []
    for batch, recording in zip(batches, archive.batches, strict=True):
        if recording.case_ids != tuple(e.id for e in batch):
            raise ReplayError("Changed case ids")
        outcomes = observe(session, batch, _Playback(recording))
        if _checked(outcomes) != recording.outcome:
            raise ReplayError("Invalid recorded reply")
        results.extend(outcomes)
    return results


class _Recorder:
    """Only recording needs the request. Answers come from the application."""

    def __init__(self, tagger: llm.Tagger):
        self.tagger = tagger
        self.digest: str | None = None

    def tag(self, request: llm.Request) -> object:
        digest = llm.request_digest(request)
        if self.digest and self.digest != digest:
            raise ReplayError("Request changed during retry")
        self.digest = digest
        return self.tagger.tag(request)


def capture(session: Session, batch: tuple[Example, ...], tagger: llm.Tagger) -> Recording:
    Guard(config.load())
    if isinstance(tagger, llm.Live):
        Guard(tagger.settings)
    recorder = _Recorder(tagger)
    results = observe(session, batch, recorder)
    if recorder.digest is None:
        raise ReplayError("No request recorded")
    return Recording(
        case_ids=tuple(e.id for e in batch), digest=recorder.digest, outcome=_checked(results)
    )


def record(session: Session, *, upload: bool = False) -> None:
    guard = Guard(config.load())
    model = llm.Live(guard.settings, upload=upload)
    batches = tuple(capture(session, batch, model) for batch in calls(build().smoke))
    archive = Archive(version=1, source="live-development", batches=batches)
    DIRECTORY.mkdir(exist_ok=True)
    temporary = DIRECTORY / (FILENAME + ".tmp")
    temporary.write_text(archive.model_dump_json(indent=2) + "\n")
    temporary.replace(DIRECTORY / FILENAME)
