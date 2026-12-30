"""The general forecast, up to 16 days ahead, for the hours of a flight. Data: open-meteo.com."""
from __future__ import annotations

import datetime as dt
import math

from .answer import Answer, window
from .web import get_json

URL = "https://api.open-meteo.com/v1/forecast"
METERS_IN_MILE = 1609.344
FACTS = {  # fact -> its name there, the worst of the hours, how to write it
    "wind_kt": ("wind_speed_10m", max, float),
    "gust_kt": ("wind_gusts_10m", max, float),
    "visibility_sm": ("visibility", min, lambda m: round(m / METERS_IN_MILE, 1)),
    "precipitation_chance": ("precipitation_probability", max, float),
    "low_cloud_percent": ("cloud_cover_low", max, float),
    "temperature_c": ("temperature_2m", min, float),
    "thunderstorm": ("weather_code", max, lambda code: code >= 95),
}


def read(settings: dict) -> Answer:
    start, end = window(settings)
    answer = get_json(URL, latitude=settings["latitude"], longitude=settings["longitude"], timezone=settings["timezone"].key,
                    hourly=",".join(name for name, _, _ in FACTS.values()), daily="sunrise,sunset", wind_speed_unit="kn", forecast_days=16)
    data = answer["hourly"]
    at = {t: k for k, t in enumerate(data["time"])}
    hours = _hours(start, end)
    out = Answer(f"open-meteo forecast read {dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M}Z", {"covers_flight": all(h in at for h in hours)})
    if not out.facts["covers_flight"]:
        out.missing = f"it covers {data['time'][0][:10]} to {data['time'][-1][:10]}, not the whole flight"
        return out
    for fact, (name, worst, write) in FACTS.items():
        values = [data[name][at[h]] for h in hours]
        out.facts[fact] = None if None in values else write(worst(values))
    return Answer(out.origin, out.facts | _sun(answer["daily"], start, end), out.missing)


def _sun(daily: dict, start: dt.datetime, end: dt.datetime) -> dict:
    """The service writes sunrise and sunset in local time, as start and end are."""
    day = daily["time"].index(start.date().isoformat())
    if not (daily["sunrise"][day] and daily["sunset"][day]):
        return {}
    rise, sets = (dt.datetime.fromisoformat(daily[n][day]) for n in ("sunrise", "sunset"))
    start, end = start.replace(tzinfo=None), end.replace(tzinfo=None)
    return {"daylight": rise <= start and end <= sets, "minutes_before_sunset": round((sets - end).total_seconds() / 60)}


def _hours(start: dt.datetime, end: dt.datetime) -> list[str]:
    """Every full hour from the one before the start to the one after the end, as the service writes them."""
    first, last, hour = start.replace(minute=0, tzinfo=None), end.replace(tzinfo=None), dt.timedelta(hours=1)
    return [(first + k * hour).isoformat(timespec="minutes") for k in range(math.ceil((last - first) / hour) + 1)]
