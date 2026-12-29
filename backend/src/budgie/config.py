"""The profile switch. Settings come from the environment only (decision 87).

`pydantic-settings` reads them and never opens `.env`: `make` passes `.env` in,
so a plain `make` command still ignores a profile line there. The rules of
decision 68 stand: the profile defaults to synthetic, a blank setting counts as
not set, and the real profile refuses to start without its address.
"""

import os
from collections.abc import Mapping
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import Field, SecretStr, ValidationError
from pydantic_settings import (
    BaseSettings,
    EnvSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)
from pydantic_settings.sources.utils import parse_env_vars

Profile = Literal["synthetic", "real"]

_COMPOSE_SERVER = "postgresql://budgie:budgie@localhost:5433"


class Settings(BaseSettings):
    """The installation settings, one typed field each.

    Each is read under its exact upper-case name only. `make` overrides
    BUDGIE_PROFILE, so a `budgie_profile` line in `.env` must not count.

    The database addresses can carry a password, so they print as asterisks
    (decision 97). `get_secret_value()` gives the address itself.
    """

    model_config = SettingsConfigDict(
        case_sensitive=True,
        env_ignore_empty=True,
        hide_input_in_errors=True,
        strict=True,
        frozen=True,
        extra="forbid",
    )

    anthropic_key: SecretStr | None = Field(None, validation_alias="ANTHROPIC_API_KEY")
    langsmith_key: SecretStr | None = Field(None, validation_alias="LANGSMITH_API_KEY")
    typesafe_key: SecretStr | None = Field(None, validation_alias="TYPESAFE_API_KEY")
    up_key: SecretStr | None = Field(None, validation_alias="UP_API_KEY")
    owner_name: SecretStr | None = Field(None, validation_alias="BUDGIE_OWNER_NAME")
    owner_address: SecretStr | None = Field(None, validation_alias="BUDGIE_OWNER_ADDRESS")
    profile: Profile = Field("synthetic", validation_alias="BUDGIE_PROFILE")
    # The chosen date, on the synthetic profile only (decision 145).
    as_of: date | None = Field(None, strict=False, validation_alias="BUDGIE_AS_OF")
    review_cutoff: float = Field(0.5, ge=0, le=1, validation_alias="BUDGIE_REVIEW_CUTOFF")
    database_url_synthetic: SecretStr = Field(
        SecretStr(f"{_COMPOSE_SERVER}/budgie_synthetic"),
        validation_alias="BUDGIE_DATABASE_URL_SYNTHETIC",
    )
    database_url_real: SecretStr | None = Field(None, validation_alias="BUDGIE_DATABASE_URL_REAL")
    test_database_url: SecretStr = Field(
        SecretStr(f"{_COMPOSE_SERVER}/postgres"), validation_alias="BUDGIE_TEST_DATABASE_URL"
    )

    @property
    def database_url(self) -> SecretStr:
        """The address of this profile's database. `load` makes sure the real one is set."""
        if self.profile == "real" and self.database_url_real is not None:
            return self.database_url_real
        return self.database_url_synthetic

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Only what `load` passes in: never `.env`, a secrets folder or `os.environ` directly."""
        return (init_settings,)


class ConfigError(Exception):
    """The environment does not describe a profile Budgie will start on."""


def load(environ: Mapping[str, str] = os.environ) -> Settings:
    """Read the settings from `environ`. A setting left blank counts as not set."""
    values = _Environment(Settings, environ)()
    try:
        settings = Settings(**values)
    except ValidationError as error:
        fields = {problem["loc"] for problem in error.errors()}
        if ("BUDGIE_REVIEW_CUTOFF",) in fields:
            raise ConfigError("BUDGIE_REVIEW_CUTOFF must be a number from 0 to 1.") from None
        if ("BUDGIE_AS_OF",) in fields:
            raise ConfigError("BUDGIE_AS_OF must be a date, as YYYY-MM-DD.") from None
        if ("BUDGIE_PROFILE",) not in fields:
            raise
        profile = values["BUDGIE_PROFILE"]
        raise ConfigError(
            f"BUDGIE_PROFILE must be 'synthetic' or 'real', not {profile!r}."
        ) from None
    if settings.profile == "real" and settings.database_url_real is None:
        raise ConfigError(
            "The real profile needs BUDGIE_DATABASE_URL_REAL. It has no default, "
            "so that reaching real data takes two deliberate steps."
        )
    if settings.profile == "real" and settings.as_of is not None:
        raise ConfigError("The real profile always uses today's date, so BUDGIE_AS_OF must be off.")
    return settings


def today(settings: Settings) -> date:
    """The one place Budgie reads the clock. Only the command line and the API call it."""
    return settings.as_of or datetime.now(ZoneInfo("Australia/Sydney")).date()


class _Environment(EnvSettingsSource):
    """The library's own reading of environment variables, from a given mapping.

    `EnvSettingsSource` always reads `os.environ`. This changes only where it
    reads from, so matching names and dropping blank settings stay the library's.
    It relies on two internals, `_load_env_vars` and `parse_env_vars`, which is
    why `pyproject.toml` keeps `pydantic-settings` below 2.17.
    """

    def __init__(self, settings_cls: type[BaseSettings], environ: Mapping[str, str]) -> None:
        # Set first: the library's own __init__ calls `_load_env_vars`.
        self._environ = environ
        super().__init__(settings_cls)

    def _load_env_vars(self) -> Mapping[str, str | None]:
        return parse_env_vars(
            self._environ, self.case_sensitive, self.env_ignore_empty, self.env_parse_none_str
        )
