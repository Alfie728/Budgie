"""Workspace-local freeze and one-shot marker. Never retry a partial baseline."""

from pathlib import Path

from .measure import Report, Versions
from .report import TRIALS


class BaselineError(RuntimeError):
    """The held-out measurement cannot safely start."""


class Baseline:
    def __init__(self, directory: Path, report: Path | None = None):
        self.directory = directory
        self.frozen = directory / "frozen.json"
        self.started = directory / "started.json"
        self.report = report or directory / "report.json"

    def freeze(self, version: Versions) -> None:
        if self.started.exists() or self.report.exists():
            raise BaselineError("A baseline has already started in this workspace.")
        self.directory.mkdir(parents=True, exist_ok=True)
        self.frozen.write_text(version.model_dump_json(indent=2) + "\n")

    def verify(self, version: Versions) -> None:
        if (
            not self.frozen.is_file()
            or Versions.model_validate_json(self.frozen.read_bytes()) != version
        ):
            raise BaselineError("Freeze the current inputs before measuring the baseline.")
        if self.report.exists():
            raise BaselineError("A baseline report already exists.")
        if self.started.exists():
            raise BaselineError("A baseline has already started in this workspace.")

    def reserve(self, version: Versions) -> None:
        self.verify(version)
        try:
            with self.started.open("x") as marker:
                marker.write(version.model_dump_json(indent=2) + "\n")
        except FileExistsError:
            raise BaselineError("A baseline has already started in this workspace.") from None

    def publish(self, report: Report) -> None:
        if (
            not self.started.is_file()
            or Versions.model_validate_json(self.started.read_bytes()) != report.versions
            or report.split != "held-out"
            or not report.complete
            or len(report.trials) != TRIALS
            or any(t.total != 30 for t in report.trials)
        ):
            raise BaselineError("Only the complete reserved baseline can be published.")
        self.report.parent.mkdir(parents=True, exist_ok=True)
        with self.report.open("x") as handle:
            handle.write(report.model_dump_json(indent=2) + "\n")
