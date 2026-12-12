import pytest

from budgie import config


def test_the_profile_defaults_to_synthetic_on_the_compose_database() -> None:
    settings = config.load({})

    assert settings.profile == "synthetic"
    assert settings.database_url == "postgresql://budgie:budgie@localhost:5433/budgie_synthetic"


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
    assert settings.database_url == "postgresql://example.invalid/budgie_real"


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

    assert settings.database_url == "postgresql://example.invalid/elsewhere"


def test_the_synthetic_profile_never_uses_the_real_address() -> None:
    settings = config.load({"BUDGIE_DATABASE_URL_REAL": "postgresql://example.invalid/budgie_real"})

    assert settings.profile == "synthetic"
    assert settings.database_url == "postgresql://budgie:budgie@localhost:5433/budgie_synthetic"


def test_tests_create_their_databases_on_the_compose_server_by_default() -> None:
    assert config.load({}).test_database_url == "postgresql://budgie:budgie@localhost:5433/postgres"


def test_the_test_server_can_be_set() -> None:
    settings = config.load({"BUDGIE_TEST_DATABASE_URL": "postgresql://example.invalid/postgres"})

    assert settings.test_database_url == "postgresql://example.invalid/postgres"
