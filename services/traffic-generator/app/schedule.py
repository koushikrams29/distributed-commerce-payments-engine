"""How busy the store is at a given moment.

Arrivals form a Poisson process whose rate changes with the time of day, the
weekday and the event calendar. Each gap is drawn at random from the rate in
force when the previous arrival happened.
"""

import random
from datetime import datetime, timedelta, timezone

from app.events import EventCalendar

# Index by local hour (0-23): the overnight lull, the evening peak.
HOUR_FACTORS = (
    0.25, 0.15, 0.10, 0.10, 0.10, 0.20,  # 00-05
    0.35, 0.50, 0.70, 0.90, 1.00, 1.00,  # 06-11
    1.05, 1.00, 0.95, 0.95, 1.00, 1.10,  # 12-17
    1.25, 1.45, 1.70, 1.80, 1.40, 0.70,  # 18-23
)
# Index by datetime.weekday(): Monday is 0, Sunday is 6.
WEEKDAY_FACTORS = (1.00, 1.00, 1.00, 1.00, 1.05, 1.25, 1.20)


def local_time(now: datetime, utc_offset_minutes: int) -> datetime:
    return now.astimezone(timezone(timedelta(minutes=utc_offset_minutes)))


def rate_multiplier(local: datetime, calendar: EventCalendar) -> float:
    """Relative load: 1.0 is an ordinary weekday mid-morning."""
    pattern = HOUR_FACTORS[local.hour] * WEEKDAY_FACTORS[local.weekday()]
    return pattern * calendar.multiplier_on(local.date())


def next_gap_seconds(
    rng: random.Random,
    *,
    base_interval_seconds: float,
    multiplier: float,
    min_gap_seconds: float,
) -> float:
    """Exponential gap whose mean shrinks as the load rises."""
    mean = base_interval_seconds / multiplier
    return max(min_gap_seconds, rng.expovariate(1.0 / mean))
