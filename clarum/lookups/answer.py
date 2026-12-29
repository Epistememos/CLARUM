"""What a lookup returns, and the time a case is about."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field


@dataclass
class Answer:
    origin: str  # what the facts were read from
    facts: dict = field(default_factory=dict)  # a fact that is absent or None is missing, never guessed
    missing: str = "it does not say"  # why a fact is missing


def window(settings: dict) -> tuple[dt.datetime, dt.datetime]:
    start = dt.datetime.combine(settings["date"], settings["time"], settings["timezone"])
    # through UTC, so that a clock change does not add or drop an hour
    end = (start.astimezone(dt.timezone.utc) + dt.timedelta(hours=settings["hours"])).astimezone(settings["timezone"])
    return start, end
