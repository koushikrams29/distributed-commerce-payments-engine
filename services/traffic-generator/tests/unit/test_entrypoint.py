import pytest

from app import __main__ as entry
from app.config import Settings


class _StopIdling(Exception):
    pass


def test_kill_switch_idles_instead_of_generating_traffic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRAFFIC_ENABLED", "false")
    idled: list[float] = []

    def sleep(seconds: float) -> None:
        idled.append(seconds)
        raise _StopIdling

    monkeypatch.setattr(entry.time, "sleep", sleep)

    with pytest.raises(_StopIdling):
        entry.main()
    assert idled == [entry.IDLE_SECONDS]


def test_settings_read_the_variables_the_compose_file_sets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Regression: the secret was read as TRAFFIC_TRAFFIC_SECRET because of the prefix.
    monkeypatch.setenv("TRAFFIC_SECRET", "s3cret")
    monkeypatch.setenv("ADMIN_PASSWORD", "pw")
    monkeypatch.setenv("TRAFFIC_BASE_INTERVAL_SECONDS", "600")

    settings = Settings()

    assert settings.traffic_secret == "s3cret"
    assert settings.admin_password == "pw"
    assert settings.base_interval_seconds == 600


def test_enabled_generator_refuses_to_start_without_its_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRAFFIC_ENABLED", "true")
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("TRAFFIC_SECRET", "")

    with pytest.raises(SystemExit, match="ADMIN_PASSWORD, TRAFFIC_SECRET"):
        entry.main()
