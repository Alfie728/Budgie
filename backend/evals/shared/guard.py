"""Check the profile before opening any eval resources."""

from dataclasses import dataclass

from budgie import config


@dataclass(frozen=True)
class Guard:
    settings: config.Settings

    def __post_init__(self) -> None:
        if self.settings.profile != "synthetic":
            raise config.ConfigError("Evals and recordings require the synthetic profile.")
