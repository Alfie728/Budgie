"""Recorded replies in the repo. Only explicit recording writes them (decision 121)."""

from pathlib import Path

from budgie.model import Model


class ReplayError(RuntimeError):
    """A recording is missing, stale or cannot be played back."""


def load[T: Model](path: Path, kind: type[T]) -> T:
    """The folder's only recording. Another file there is one that nothing plays."""
    try:
        if set(path.parent.glob("*.json")) != {path}:
            raise ReplayError("Missing or unused recording")
        return kind.model_validate_json(path.read_bytes())
    except (ValueError, OSError):
        raise ReplayError("Invalid recording") from None


def save(path: Path, archive: Model) -> None:
    """Replace the recording in one step, so that a failure leaves the old one whole."""
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(archive.model_dump_json(indent=2) + "\n")
    temporary.replace(path)
