"""What an input can be looked up from, instead of being a column of the expert's data.

Only the descriptions are here: the interviewer reads them, the checklist checks against them. clarum/lookups/ does the
fetching, before the rules run, so the compiled code itself never goes online.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo

from .ir import InputField, Lookup, Workflow

NO_CEILING = 99999  # feet: above any limit a rule can set


# ---- reading a setting: the value, or ValueError with what is wrong -----------------------------------

def _airport(text: str) -> str:
    if not re.fullmatch(r"[A-Za-z]{4}", text):
        raise ValueError(f"'{text}' is not a 4-letter airport code such as CYHU")
    return text.upper()


def _date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text[:10])
    except ValueError:
        raise ValueError(f"'{text}' is not a date written YYYY-MM-DD") from None


def _time(text: str) -> dt.time:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(:\d{2})?", text)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError(f"'{text}' is not a time written HH:MM, on 24 hours")
    return dt.time(int(m[1]), int(m[2]))


def _timezone(text: str) -> ZoneInfo:
    try:
        return ZoneInfo(text)
    except Exception:  # an unknown name raises several kinds of error
        raise ValueError(f"'{text}' is not a time zone such as America/Toronto") from None


def _between(low: float, high: float) -> Callable[[str], float]:
    def read(text: str) -> float:
        try:
            n = float(text)
        except ValueError:
            n = float("nan")
        if not low <= n <= high:
            raise ValueError(f"'{text}' is not a number from {low:g} to {high:g}")
        return n
    return read


def _conditions(text: str) -> str:
    if text not in ("main", "worst"):
        raise ValueError(f"'{text}' is not 'main' or 'worst'")
    return text


# ---- the catalog ------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Setting:
    about: str
    read: Callable[[str], Any]


@dataclass(frozen=True)
class Fact:
    type: str
    about: str
    needs: tuple[str, ...] = ()  # settings only this fact needs


@dataclass(frozen=True)
class Source:
    about: str
    settings: dict[str, Setting]
    facts: dict[str, Fact]

    def needed(self, fact: str) -> list[str]:
        special = {n for f in self.facts.values() for n in f.needs}
        return [n for n in self.settings if n not in special or n in self.facts[fact].needs]


_WHEN = {
    "date": Setting("the day, YYYY-MM-DD", _date),
    "time": Setting("local start time, HH:MM on 24 hours", _time),
    "hours": Setting("how many hours it lasts: the whole time is checked", _between(0.25, 24)),
    "timezone": Setting("time zone of date and time, such as America/Toronto", _timezone),
}

CATALOG: dict[str, Source] = {
    "taf": Source(
        "the official airport forecast (TAF), from aviationweather.gov. It covers about the next 24 to 30 hours only",
        {"airport": Setting("4-letter airport code", _airport), **_WHEN,
         "conditions": Setting("'main': only the main forecast. 'worst': also what is forecast as temporary (TEMPO) or only "
                               "probable (PROB30, PROB40). Always ask the expert which", _conditions),
         "runway_heading": Setting("runway direction in degrees true, not magnetic", _between(0, 360))},
        {"covers_flight": Fact("boolean", "whether the TAF covers the whole time; if not, every other fact but issued_hours_ago and text is missing"),
         "issued_hours_ago": Fact("decimal", "age of the TAF, in hours"),
         "wind_kt": Fact("decimal", "strongest steady wind, knots"),
         "gust_kt": Fact("decimal", "strongest gust, knots; the steady wind when no gust is forecast"),
         "crosswind_kt": Fact("decimal", "strongest wind across the runway, gusts included, knots", ("runway_heading",)),
         "visibility_sm": Fact("decimal", "lowest visibility, statute miles. 6 means 6 or more: never use a limit above 6"),
         "ceiling_ft": Fact("decimal", f"lowest ceiling (broken or overcast) above the ground, feet; {NO_CEILING} when there is none"),
         "thunderstorm": Fact("boolean", "a thunderstorm or cumulonimbus is forecast"),
         "freezing_precipitation": Fact("boolean", "freezing rain or drizzle is forecast"),
         "precipitation": Fact("boolean", "rain, snow or any other precipitation is forecast"),
         "text": Fact("string", "the TAF as it was issued")}),
    "forecast": Source(
        "the general weather forecast up to 16 days ahead, from open-meteo.com. Less and less reliable after a few days",
        {"latitude": Setting("degrees, north is positive", _between(-90, 90)),
         "longitude": Setting("degrees, west is negative", _between(-180, 180)), **_WHEN},
        {"covers_flight": Fact("boolean", "whether the forecast reaches that day; if not, every other fact is missing"),
         "wind_kt": Fact("decimal", "strongest wind, knots"),
         "gust_kt": Fact("decimal", "strongest gust, knots"),
         "visibility_sm": Fact("decimal", "lowest visibility, statute miles"),
         "precipitation_chance": Fact("decimal", "highest chance of precipitation, percent"),
         "low_cloud_percent": Fact("decimal", "most sky covered by low cloud, percent"),
         "temperature_c": Fact("decimal", "lowest temperature, degrees Celsius"),
         "thunderstorm": Fact("boolean", "a thunderstorm is forecast"),
         "daylight": Fact("boolean", "the whole time is between sunrise and sunset"),
         "minutes_before_sunset": Fact("decimal", "minutes left between the end and sunset; negative when it ends after sunset")}),
}


def problems(wf: Workflow, i: InputField) -> list[str]:
    """What is wrong with how an input is looked up, in words the model can act on."""
    look = i.lookup
    source = CATALOG.get(look.source) if look else None
    if look is None:
        return []
    if source is None:
        return [f"there is no lookup '{look.source}', only {', '.join(CATALOG)}"]
    fact = source.facts.get(look.fact)
    if fact is None:
        return [f"{look.source} has no fact '{look.fact}', only {', '.join(source.facts)}"]
    out = [f"{look.source}.{look.fact} is {fact.type}, not {i.type}"] if fact.type != i.type else []
    given = {**look.fixed, **look.given}
    out += [f"setting '{n}' is not set ({source.settings[n].about})" for n in source.needed(look.fact) if n not in given]
    out += [f"{look.source} has no setting '{n}'" for n in given if n not in source.settings]
    out += [f"setting '{n}' is both fixed and given" for n in look.fixed if n in look.given]
    columns = {x.id for x in wf.inputs if x.lookup is None}
    out += [f"setting '{n}' is read from '{c}', which is not a column of the expert's data" for n, c in look.given.items() if c not in columns]
    for n, value in look.fixed.items():
        if n in source.settings:
            try:
                source.settings[n].read(value.strip())
            except ValueError as e:
                out.append(f"setting '{n}': {e}")
    return out


def describe(look: Lookup) -> str:
    """Where a fact comes from, for the expert to read."""
    source = CATALOG.get(look.source)
    fact = source.facts.get(look.fact) if source else None
    settings = [f"{n} {v}" for n, v in look.fixed.items()] + [f"{n} from {c}" for n, c in look.given.items()]
    return f"{fact.about if fact else look.fact}, from {look.source} ({', '.join(settings)})"


def spec() -> str:
    """The catalog as the interviewer reads it."""
    out = []
    for name, s in CATALOG.items():
        out += [f"- {name}: {s.about}.", "  settings:"] + [f"    {n}: {p.about}" for n, p in s.settings.items()] + ["  facts:"]
        out += [f"    {n} ({f.type}): {f.about}" + (f" [also needs {', '.join(f.needs)}]" if f.needs else "") for n, f in s.facts.items()]
    return "\n".join(out)
