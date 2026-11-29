import random
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.config import DEFAULT_CALENDAR_PATH
from app.events import EventCalendar
from app.schedule import local_time, next_gap_seconds, rate_multiplier

IST = 330
_ist = timezone(timedelta(minutes=IST))


@pytest.fixture
def calendar() -> EventCalendar:
    return EventCalendar.load(DEFAULT_CALENDAR_PATH)


def test_local_time_applies_the_configured_offset() -> None:
    local = local_time(datetime(2026, 11, 28, 12, 0, tzinfo=UTC), IST)

    assert local.hour == 17
    assert local.minute == 30


def test_evening_peak_is_busier_than_the_small_hours(calendar: EventCalendar) -> None:
    peak = rate_multiplier(datetime(2026, 11, 25, 21, 0, tzinfo=_ist), calendar)
    lull = rate_multiplier(datetime(2026, 11, 25, 3, 0, tzinfo=_ist), calendar)

    assert peak > lull * 5


def test_weekend_is_busier_than_a_weekday_at_the_same_hour(calendar: EventCalendar) -> None:
    # 2026-11-25 is a Wednesday, 2026-11-28 a Saturday; both at 10:00 local.
    weekday = rate_multiplier(datetime(2026, 11, 25, 10, 0, tzinfo=_ist), calendar)
    saturday = rate_multiplier(datetime(2026, 11, 28, 10, 0, tzinfo=_ist), calendar)

    assert saturday > weekday


def test_festival_multiplies_the_normal_load(calendar: EventCalendar) -> None:
    # Diwali 2026 is a one-off range in events.json. Both days are Tuesdays, so
    # the only difference between them is the festival.
    ordinary = rate_multiplier(datetime(2026, 11, 3, 12, 0, tzinfo=_ist), calendar)
    festival = rate_multiplier(datetime(2026, 11, 10, 12, 0, tzinfo=_ist), calendar)

    assert festival == pytest.approx(ordinary * 2.5)


def test_gaps_average_the_base_interval_at_normal_load() -> None:
    rng = random.Random(42)
    gaps = [
        next_gap_seconds(
            rng, base_interval_seconds=900, multiplier=1.0, min_gap_seconds=1
        )
        for _ in range(20_000)
    ]

    assert sum(gaps) / len(gaps) == pytest.approx(900, rel=0.05)


def test_gap_mean_scales_inversely_with_load() -> None:
    rng = random.Random(42)

    def mean_gap(multiplier: float) -> float:
        gaps = [
            next_gap_seconds(
                rng, base_interval_seconds=900, multiplier=multiplier, min_gap_seconds=1
            )
            for _ in range(20_000)
        ]
        return sum(gaps) / len(gaps)

    assert mean_gap(0.5) == pytest.approx(1800, rel=0.05)
    assert mean_gap(4.0) == pytest.approx(225, rel=0.05)


def test_gap_never_drops_below_the_minimum() -> None:
    rng = random.Random(1)
    gaps = [
        next_gap_seconds(rng, base_interval_seconds=1, multiplier=1000, min_gap_seconds=5)
        for _ in range(200)
    ]

    assert min(gaps) == 5


def test_bundled_calendar_is_valid_and_non_empty() -> None:
    calendar = EventCalendar.load(Path(DEFAULT_CALENDAR_PATH))

    assert calendar.events
    assert calendar.multiplier_on(date(2026, 3, 3)) == 1.0
