import pytest

from budgie import config
from evals.shared.guard import Guard


def test_evals_refuse_even_a_configured_real_profile() -> None:
    settings = config.load(
        {
            "BUDGIE_PROFILE": "real",
            "BUDGIE_DATABASE_URL_REAL": "postgresql://example.invalid/unused",
        }
    )
    with pytest.raises(config.ConfigError, match="synthetic"):
        Guard(settings)


@pytest.mark.parametrize(
    "command",
    ["sync", "check", "replay", "development", "contract", "record", "freeze", "baseline"],
)
def test_real_profile_stops_before_database_or_model(
    command: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import psycopg

    from budgie import db, llm
    from evals.__main__ import main

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("Opened a client on the real profile")

    monkeypatch.setenv("BUDGIE_PROFILE", "real")
    monkeypatch.setenv("BUDGIE_DATABASE_URL_REAL", "postgresql://example.invalid/unused")
    monkeypatch.setattr(psycopg, "connect", forbidden)
    monkeypatch.setattr(db, "engine", forbidden)
    monkeypatch.setattr(llm.Live, "__init__", forbidden)
    flags = [] if command in ("check", "freeze", "replay") else ["--live"]
    if command == "sync":
        flags = ["--upload"]
    if command == "baseline":
        flags.append("--confirm-held-out")
    assert main([command, *flags]) == 2
    assert "synthetic" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["development", "contract", "record", "baseline"])
def test_paid_commands_require_deliberate_opt_in(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evals.__main__ import main

    monkeypatch.setenv("BUDGIE_PROFILE", "synthetic")
    assert main([command]) == 2
    if command == "baseline":
        assert main([command, "--live"]) == 2


def test_replay_command_only_prints_counts(capsys: pytest.CaptureFixture[str]) -> None:
    from evals.__main__ import main

    assert main(["replay"]) == 0
    assert capsys.readouterr().out == "Replayed 40 synthetic development cases.\n"


def test_check_is_offline_and_cannot_upload(capsys: pytest.CaptureFixture[str]) -> None:
    from evals.__main__ import main

    assert main(["check", "--upload"]) == 2
    assert main(["check", "--live"]) == 2
    assert main(["check"]) == 0
    assert "120" in capsys.readouterr().out
