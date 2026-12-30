"""What a thread can hold. Each shape is a snapshot, saved as it was shown."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, JsonValue, NonNegativeInt

from budgie.ledger import Gap
from budgie.model import Model

Outcome = Literal["answered", "withheld", "stopped", "refused", "failed"]


class Step(Model):
    """One lookup in a turn: the tool, its inputs, its result and how it ended (decision 153)."""

    tool: str
    inputs: dict[str, JsonValue]
    result: JsonValue = None
    ended: Literal["ok", "repeat", "failed", "limit"]
    # The line under "How I worked this out", written by code when the step ended.
    words: str = ""


class Usage(Model):
    input_tokens: NonNegativeInt
    output_tokens: NonNegativeInt


class Question(Model):
    kind: Literal["question"] = "question"
    text: str


class Answer(Model):
    kind: Literal["answer"] = "answer"
    text: str
    outcome: Outcome
    steps: tuple[Step, ...] = ()
    usage: Usage | None = None


class ImportCard(Model):
    """What one upload added, and any dates still missing."""

    kind: Literal["import"] = "import"
    source: Literal["csv", "statement"]
    already_imported: bool
    first_date: date | None
    last_date: date | None
    rows_new: NonNegativeInt
    rows_matched: NonNegativeInt
    rows_enriched: NonNegativeInt
    gaps: tuple[Gap, ...] = ()


# One card exists so far. A second one makes this a union on `kind`.
Card = ImportCard
Content = Annotated[Question | Answer | ImportCard, Field(discriminator="kind")]


class ThreadItem(Model):
    """One message or card. Its id never changes, so a link can point at it."""

    id: str
    as_of: date | None
    content: Content
