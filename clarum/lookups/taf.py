"""The airport forecast (TAF) for the hours of a flight. Data: aviationweather.gov, already split into periods."""
from __future__ import annotations

import datetime as dt
import math
import re

from ..rulebook.catalog import NO_CEILING
from .answer import Answer, window
from .web import LookupFailed, get_json

URL = "https://aviationweather.gov/api/data/taf"
TEMPORARY = ("TEMPO", "PROB")
CLEAR = {"SKC", "CLR", "NSC", "NCD", "CAVOK", "FEW", "SCT"}  # none of these is a ceiling
_PRECIPITATION = re.compile(r"DZ|RA|SN|SG|IC|PL|GR|GS|UP")


def read(settings: dict) -> Answer:
    airport = settings["airport"]
    tafs = get_json(URL, ids=airport, format="json")
    if not tafs:
        raise LookupFailed(f"no TAF is published for {airport}")
    taf, (start, end) = tafs[0], window(settings)
    issued = dt.datetime.fromisoformat(taf["issueTime"].replace("Z", "+00:00"))
    age = (dt.datetime.now(dt.timezone.utc) - issued).total_seconds() / 3600
    main, temporary = _during(taf["fcsts"], start.timestamp(), end.timestamp())
    out = Answer(f"TAF {airport} issued {issued:%Y-%m-%d %H:%M}Z",
                 {"issued_hours_ago": round(age, 1), "text": taf["rawTAF"], "covers_flight": main is not None})
    if main is None:
        first, last = (dt.datetime.fromtimestamp(taf[k], settings["timezone"]) for k in ("validTimeFrom", "validTimeTo"))
        out.missing = f"it covers {first:%Y-%m-%d %H:%M} to {last:%Y-%m-%d %H:%M} local time, not the whole flight"
        return out
    out.facts |= _facts(main, temporary if settings["conditions"] == "worst" else [], settings.get("runway_heading"))
    return out


def _during(periods: list[dict], start: float, end: float) -> tuple[list[dict] | None, list[dict]]:
    """The main and the temporary periods that touch the flight. None: the main ones leave part of it uncovered."""
    main = [dict(p) for p in periods if p["fcstChange"] not in TEMPORARY]
    for before, after in zip(main, main[1:]):  # while the weather is changing, the earlier one can still hold
        before["until"] = max(before["timeTo"], after["timeBec"] or 0)
    touching = [p for p in main if p["timeFrom"] < end and p.get("until", p["timeTo"]) > start]
    reached = start
    for p in touching:
        if p["timeFrom"] > reached:
            return None, []
        reached = max(reached, p["timeTo"])
    if reached < end:
        return None, []
    return touching, [p for p in periods if p["fcstChange"] in TEMPORARY and p["timeFrom"] < end and p["timeTo"] > start]


def _facts(main: list[dict], temporary: list[dict], runway: float | None) -> dict:
    def over(read, worst):
        """The worst value. A main period that does not say makes it missing; a temporary one only says what changes."""
        values = [read(p) for p in main]
        if None in values:
            return None
        return worst(values + [v for v in map(read, temporary) if v is not None])

    if any(p["notDecoded"] for p in main + temporary):  # part of the forecast could not be read
        return {}
    facts = {"wind_kt": over(lambda p: p["wspd"], max), "gust_kt": over(_gust, max),
             "visibility_sm": over(_visibility, min), "ceiling_ft": over(_ceiling, min),
             "thunderstorm": over(lambda p: "TS" in _weather(p) or any(c["type"] == "CB" for c in p["clouds"]), any),
             "freezing_precipitation": over(lambda p: "FZRA" in _weather(p) or "FZDZ" in _weather(p), any),
             "precipitation": over(_precipitation, any)}
    if runway is not None:
        facts["crosswind_kt"] = over(lambda p: _across(p, runway), max)
    return facts


def _gust(p: dict) -> float | None:
    return None if p["wspd"] is None else max(p["wspd"], p["wgst"] or 0)


def _across(p: dict, runway: float) -> float | None:
    gust = _gust(p)
    if gust is None or p["wdir"] is None:
        return None
    if p["wdir"] == "VRB":  # it can come from anywhere
        return gust
    return round(gust * abs(math.sin(math.radians(p["wdir"] - runway))), 1)


def _visibility(p: dict) -> float | None:
    text = str(p["visib"] if p["visib"] is not None else "").rstrip("+")
    return float(text) if text else None


def _ceiling(p: dict) -> float | None:
    if p["vertVis"] is not None:  # sky hidden by fog or snow
        return p["vertVis"]
    layers = [c for c in p["clouds"] if c["cover"] not in CLEAR]
    if not p["clouds"] or any(c["base"] is None for c in layers):
        return None
    return min((c["base"] for c in layers), default=NO_CEILING)


def _weather(p: dict) -> str:
    return p["wxString"] or ""


def _precipitation(p: dict) -> bool:
    # snow blown up from the ground (BLSN, DRSN) and weather nearby (VCSH) do not fall here
    return any(_PRECIPITATION.search(w) for w in _weather(p).split() if not w.lstrip("+-").startswith(("BL", "DR", "VC")))
