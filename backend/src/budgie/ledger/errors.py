"""The ways `import_file` refuses a file. A refused file changes nothing."""


class UnrecognisedFile(Exception):
    """The file is not a NetBank export or a statement PDF."""

    def __init__(self) -> None:
        super().__init__("This is not a NetBank export or a statement PDF.")


class InvalidFile(Exception):
    """A row cannot be read. The message names the line and shows nothing from it."""

    def __init__(self, line: int) -> None:
        super().__init__(f"Line {line} of the file cannot be read, so nothing was imported.")
        self.line = line


class StatementRejected(Exception):
    """The statement is refused. The reason shows nothing from a row."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"This statement was rejected, so nothing changed. {reason}")
        self.reason = reason
