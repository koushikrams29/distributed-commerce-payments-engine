"""Calendar of festival and sale periods that lift traffic above normal levels."""

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path


@dataclass(frozen=True)
class Event:
    name: str
    multiplier: float
    # Yearly events repeat on the same month and days. One-off events have a
    # concrete start and end, which is how lunar festivals are entered.
    month: int | None = None
    from_day: int | None = None
    to_day: int | None = None
    start: date | None = None
    end: date | None = None

    def covers(self, day: date) -> bool:
        if self.start is not None and self.end is not None:
            return self.start <= day <= self.end
        return day.month == self.month and self.from_day <= day.day <= self.to_day


class EventCalendar:
    def __init__(self, events: list[Event]) -> None:
        self.events = tuple(events)

    @classmethod
    def load(cls, path: Path) -> "EventCalendar":
        raw = json.loads(path.read_text(encoding="utf-8"))
        events = [_yearly(item) for item in raw.get("yearly", [])]
        events += [_one_off(item) for item in raw.get("one_off", [])]
        return cls(events)

    def multiplier_on(self, day: date) -> float:
        """Overlapping events do not stack: the strongest one wins."""
        return max(
            (event.multiplier for event in self.events if event.covers(day)),
            default=1.0,
        )

    def active_on(self, day: date) -> list[str]:
        return [event.name for event in self.events if event.covers(day)]


def _yearly(item: dict) -> Event:
    event = Event(
        name=item["name"],
        multiplier=float(item["multiplier"]),
        month=int(item["month"]),
        from_day=int(item["from_day"]),
        to_day=int(item["to_day"]),
    )
    if event.from_day > event.to_day:
        raise ValueError(f"{event.name}: from_day is after to_day")
    return _checked(event)


def _one_off(item: dict) -> Event:
    event = Event(
        name=item["name"],
        multiplier=float(item["multiplier"]),
        start=date.fromisoformat(item["start"]),
        end=date.fromisoformat(item["end"]),
    )
    if event.start > event.end:
        raise ValueError(f"{event.name}: start is after end")
    return _checked(event)


def _checked(event: Event) -> Event:
    if event.multiplier < 1.0:
        # Quiet periods come from the time-of-day curve, not from events.
        raise ValueError(f"{event.name}: multiplier must be at least 1.0")
    return event
