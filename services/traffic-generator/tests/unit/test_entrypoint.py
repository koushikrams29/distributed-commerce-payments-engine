import pytest

from app import __main__ as entry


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


def test_enabled_generator_refuses_to_start_without_its_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TRAFFIC_ENABLED", "true")
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("TRAFFIC_SECRET", "")

    with pytest.raises(SystemExit, match="ADMIN_PASSWORD, TRAFFIC_SECRET"):
        entry.main()
