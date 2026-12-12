"""The profile switch. Settings come from the environment, with no settings library."""

import os
from collections.abc import Mapping
from typing import Literal

from budgie.model import Model

Profile = Literal["synthetic", "real"]

_COMPOSE_SERVER = "postgresql://budgie:budgie@localhost:5433"


class Settings(Model):
    profile: Profile
    database_url: str
    test_database_url: str


class ConfigError(Exception):
    """The environment does not describe a profile Budgie will start on."""


def load(environ: Mapping[str, str] = os.environ) -> Settings:
    """Read the four BUDGIE_ settings. A setting left blank counts as not set."""
    profile = environ.get("BUDGIE_PROFILE") or "synthetic"
    test_database_url = environ.get("BUDGIE_TEST_DATABASE_URL") or f"{_COMPOSE_SERVER}/postgres"

    if profile == "synthetic":
        database_url = (
            environ.get("BUDGIE_DATABASE_URL_SYNTHETIC") or f"{_COMPOSE_SERVER}/budgie_synthetic"
        )
        return Settings(
            profile="synthetic", database_url=database_url, test_database_url=test_database_url
        )

    if profile == "real":
        real_url = environ.get("BUDGIE_DATABASE_URL_REAL")
        if not real_url:
            raise ConfigError(
                "The real profile needs BUDGIE_DATABASE_URL_REAL. It has no default, "
                "so that reaching real data takes two deliberate steps."
            )
        return Settings(profile="real", database_url=real_url, test_database_url=test_database_url)

    raise ConfigError(f"BUDGIE_PROFILE must be 'synthetic' or 'real', not {profile!r}.")
