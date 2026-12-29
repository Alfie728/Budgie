"""The six events every stream is made of (decision 47).

They are defined here once. The API description carries them, so the web app's
types are generated from the same definitions (decision 89).
"""

from typing import Annotated, Literal

from pydantic import Field

from budgie.model import Model
from budgie.threads import Card, Outcome, Step


class Status(Model):
    """A progress line, such as "Checking your spending"."""

    type: Literal["status"] = "status"
    text: str


class Token(Model):
    """A piece of the answer. A second attempt replaces the first."""

    type: Literal["token"] = "token"
    text: str
    attempt: int


class CardShown(Model):
    """A card, already saved to the thread under this id."""

    type: Literal["card"] = "card"
    id: str
    card: Card


class Approval(Model):
    """A pause that waits for the user. Nothing sends one until Milestone 4."""

    type: Literal["approval"] = "approval"
    id: str
    kind: Literal["tool_approval", "confirm_table", "choose_one", "question", "confirm_card"]
    text: str


class Done(Model):
    """The finished answer, as saved to the thread."""

    type: Literal["done"] = "done"
    id: str
    text: str
    outcome: Outcome
    steps: tuple[Step, ...] = ()
    specialists: tuple[str, ...] = ()


class Error(Model):
    """The stream broke. The question is kept, so it can be sent again."""

    type: Literal["error"] = "error"
    message: str


StreamEvent = Annotated[
    Status | Token | CardShown | Approval | Done | Error, Field(discriminator="type")
]
