"""A PDF's text, read in memory. The file never touches the disk (decision 62)."""

import subprocess

from budgie.ledger.errors import UnrecognisedFile


class PdftotextMissing(Exception):
    """`pdftotext` is not installed, so no statement can be read."""

    def __init__(self) -> None:
        super().__init__(
            "A statement is read with pdftotext, which is not installed. It comes with"
            " poppler (Homebrew) or poppler-utils (apt)."
        )


def pdf_text(data: bytes) -> str:
    """The text `pdftotext -layout` gives for these PDF bytes.

    The PDF goes in through standard input and the text comes back through
    standard output, so there is no file to delete afterwards. Raises
    `UnrecognisedFile` if `pdftotext` cannot read the bytes as a PDF.
    """
    try:
        done = subprocess.run(["pdftotext", "-layout", "-", "-"], input=data, capture_output=True)
    except FileNotFoundError:
        raise PdftotextMissing() from None
    if done.returncode != 0:
        raise UnrecognisedFile()
    return done.stdout.decode("utf-8", errors="replace")
