"""The base for the models other modules see (decision 75)."""

from pydantic import BaseModel, ConfigDict


class Model(BaseModel):
    """A Pydantic model that cannot be changed once built and converts nothing.

    Strict means a field takes its own type only: whole cents are an `int`, so
    `"750"` and `7.5` are refused, not turned into a number.
    """

    model_config = ConfigDict(hide_input_in_errors=True, frozen=True, strict=True, extra="forbid")
