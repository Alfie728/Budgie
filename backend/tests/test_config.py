from datetime import date
from pathlib import Path

import pytest
from pydantic import SecretStr

from budgie import config


def test_the_profile_defaults_to_synthetic_on_the_compose_database() -> None:
    settings = config.load({})

    assert settings.profile == "synthetic"
    assert settings.database_url == SecretStr(
        "postgresql://budgie:budgie@localhost:5433/budgie_synthetic"
    )


def test_the_real_profile_refuses_to_start_without_its_database_address() -> None:
    with pytest.raises(config.ConfigError, match="BUDGIE_DATABASE_URL_REAL"):
        config.load({"BUDGIE_PROFILE": "real"})


def test_the_real_profile_uses_the_address_it_is_given() -> None:
    settings = config.load(
        {
            "BUDGIE_PROFILE": "real",
            "BUDGIE_DATABASE_URL_REAL": "postgresql://example.invalid/budgie_real",
        }
    )

    assert settings.profile == "real"
    assert settings.database_url == SecretStr("postgresql://example.invalid/budgie_real")


def test_a_blank_real_address_counts_as_missing() -> None:
    with pytest.raises(config.ConfigError, match="BUDGIE_DATABASE_URL_REAL"):
        config.load({"BUDGIE_PROFILE": "real", "BUDGIE_DATABASE_URL_REAL": ""})


def test_a_profile_that_is_neither_synthetic_nor_real_is_refused() -> None:
    with pytest.raises(config.ConfigError, match="rael"):
        config.load({"BUDGIE_PROFILE": "rael"})


def test_the_synthetic_address_can_be_set() -> None:
    settings = config.load(
        {"BUDGIE_DATABASE_URL_SYNTHETIC": "postgresql://example.invalid/elsewhere"}
    )

    assert settings.database_url == SecretStr("postgresql://example.invalid/elsewhere")


def test_the_synthetic_profile_never_uses_the_real_address() -> None:
    settings = config.load({"BUDGIE_DATABASE_URL_REAL": "postgresql://example.invalid/budgie_real"})

    assert settings.profile == "synthetic"
    assert settings.database_url == SecretStr(
        "postgresql://budgie:budgie@localhost:5433/budgie_synthetic"
    )


def test_tests_create_their_databases_on_the_compose_server_by_default() -> None:
    assert config.load({}).test_database_url == SecretStr(
        "postgresql://budgie:budgie@localhost:5433/postgres"
    )


def test_the_test_server_can_be_set() -> None:
    settings = config.load({"BUDGIE_TEST_DATABASE_URL": "postgresql://example.invalid/postgres"})

    assert settings.test_database_url == SecretStr("postgresql://example.invalid/postgres")


def test_printing_the_settings_shows_no_database_password() -> None:
    settings = config.load(
        {
            "BUDGIE_PROFILE": "real",
            "BUDGIE_DATABASE_URL_REAL": "postgresql://owner:hunter2real@example.invalid/budgie",
            "BUDGIE_DATABASE_URL_SYNTHETIC": "postgresql://budgie:hunter2synth@localhost:5433/s",
            "BUDGIE_TEST_DATABASE_URL": "postgresql://budgie:hunter2test@localhost:5433/postgres",
        }
    )

    for printed in (str(settings), repr(settings), f"{settings.database_url}"):
        assert "hunter2" not in printed


def test_a_profile_line_in_dot_env_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`make` passes `.env` in. Read by Budgie itself, it would bypass the profile guard."""
    (tmp_path / ".env").write_text(
        "BUDGIE_PROFILE=real\nBUDGIE_DATABASE_URL_REAL=postgresql://example.invalid/budgie_real\n"
    )
    monkeypatch.chdir(tmp_path)

    assert config.load({}).profile == "synthetic"


def test_settings_come_from_the_process_environment_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    monkeypatch.setenv("BUDGIE_DATABASE_URL_SYNTHETIC", "postgresql://example.invalid/from_env")

    assert config.load().database_url == SecretStr("postgresql://example.invalid/from_env")


@pytest.mark.parametrize("name", ["budgie_profile", "Budgie_Profile"])
def test_only_the_exact_upper_case_names_are_read(name: str) -> None:
    """`make` overrides BUDGIE_PROFILE only, so any other spelling must not reach the profile."""
    settings = config.load(
        {
            "BUDGIE_PROFILE": "synthetic",
            name: "real",
            "budgie_database_url_real": "postgresql://example.invalid/budgie_real",
        }
    )

    assert settings.profile == "synthetic"
    assert settings.database_url_real is None


def test_review_cutoff_is_a_number_in_the_unit_interval() -> None:
    assert config.load({}).review_cutoff == 0.5
    for value in ("0", "0.73", "1"):
        assert config.load({"BUDGIE_REVIEW_CUTOFF": value}).review_cutoff == float(value)
    for value in ("-0.1", "1.1", "NaN", "high"):
        with pytest.raises(config.ConfigError, match="BUDGIE_REVIEW_CUTOFF"):
            config.load({"BUDGIE_REVIEW_CUTOFF": value})


def test_only_the_synthetic_profile_takes_a_chosen_date() -> None:
    chosen = config.load({"BUDGIE_AS_OF": "2026-11-30"})
    assert config.today(chosen) == date(2026, 11, 30)
    assert config.load({"BUDGIE_AS_OF": ""}).as_of is None
    with pytest.raises(config.ConfigError, match="YYYY-MM-DD"):
        config.load({"BUDGIE_AS_OF": "last Monday"})
    real = {"BUDGIE_PROFILE": "real", "BUDGIE_DATABASE_URL_REAL": "postgresql://example/real"}
    assert config.load(real).as_of is None
    with pytest.raises(config.ConfigError, match="real profile"):
        config.load(real | {"BUDGIE_AS_OF": "2026-11-30"})
