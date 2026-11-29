import json
from datetime import date
from pathlib import Path

import pytest

from app.events import EventCalendar


def _write(tmp_path: Path, payload: dict) -> Path:
    path = tmp_path / "events.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_yearly_event_repeats_every_year_on_the_same_days(tmp_path: Path) -> None:
    calendar = EventCalendar.load(
        _write(
            tmp_path,
            {"yearly": [{"name": "Sale", "month": 12, "from_day": 20, "to_day": 31, "multiplier": 2}]},
        )
    )

    assert calendar.multiplier_on(date(2026, 12, 20)) == 2
    assert calendar.multiplier_on(date(2031, 12, 31)) == 2
    assert calendar.multiplier_on(date(2026, 12, 19)) == 1.0
    assert calendar.multiplier_on(date(2026, 11, 25)) == 1.0


def test_one_off_event_covers_its_inclusive_range(tmp_path: Path) -> None:
    calendar = EventCalendar.load(
        _write(
            tmp_path,
            {"one_off": [{"name": "Festival", "start": "2027-10-26", "end": "2027-10-30", "multiplier": 3}]},
        )
    )

    assert calendar.multiplier_on(date(2027, 10, 26)) == 3
    assert calendar.multiplier_on(date(2027, 10, 30)) == 3
    assert calendar.multiplier_on(date(2027, 10, 31)) == 1.0
    assert calendar.active_on(date(2027, 10, 27)) == ["Festival"]


def test_overlapping_events_use_the_strongest_multiplier_not_the_product(tmp_path: Path) -> None:
    calendar = EventCalendar.load(
        _write(
            tmp_path,
            {
                "yearly": [{"name": "A", "month": 1, "from_day": 1, "to_day": 5, "multiplier": 1.5}],
                "one_off": [{"name": "B", "start": "2027-01-03", "end": "2027-01-03", "multiplier": 2.0}],
            },
        )
    )

    assert calendar.multiplier_on(date(2027, 1, 3)) == 2.0


@pytest.mark.parametrize(
    "payload",
    [
        {"yearly": [{"name": "Backwards", "month": 1, "from_day": 9, "to_day": 2, "multiplier": 2}]},
        {"one_off": [{"name": "Backwards", "start": "2027-02-02", "end": "2027-01-01", "multiplier": 2}]},
        {"one_off": [{"name": "Quiet", "start": "2027-02-01", "end": "2027-02-02", "multiplier": 0.5}]},
    ],
)
def test_invalid_events_are_rejected(tmp_path: Path, payload: dict) -> None:
    with pytest.raises(ValueError):
        EventCalendar.load(_write(tmp_path, payload))


def test_empty_calendar_means_ordinary_load(tmp_path: Path) -> None:
    calendar = EventCalendar.load(_write(tmp_path, {}))

    assert calendar.multiplier_on(date(2026, 6, 1)) == 1.0
    assert calendar.active_on(date(2026, 6, 1)) == []
