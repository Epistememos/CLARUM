"""Discovery flights: list the slots a workflow judges, then pick what to offer from its answers.

    python -m examples.flights.slots list                 data/flights/ -> data/flights/slots.xlsx
    python -m examples.flights.slots pick results.csv     the csv of a run -> up to 3 offers per group, on the screen

The slots are the pilot's free hours in the next two weeks, for every group not marked green in the responses. This file
decides nothing: weather, daylight, weight and who is free are columns, and the rulebook says what they mean.
"""
from __future__ import annotations

import csv
import datetime as dt
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook

from clarum.config import DATA_DIR

FOLDER = DATA_DIR / "flights"
FREE = {4: ("15:00", "18:00"), 5: ("09:00", "18:00"), 6: ("09:00", "18:00")}  # Friday, Saturday, Sunday
PREFLIGHT, FLIGHT = dt.timedelta(hours=0.5), dt.timedelta(hours=0.8)
EVERY = dt.timedelta(hours=1)  # between two takeoffs in the list
DAYS, OFFERS = 14, 3
GREEN = "B6D7A8"  # flown
WINDOWS = {"Morning": (0, 12), "Afternoon": (12, 24)}  # takeoff hours; sunrise, sunset and night are not offered
COLUMNS = ["flight_id", "passengers", "flight_date", "arrival_time", "flight_time", "passengers_free", "weight_status", "mcgill", "asked_on"]


def takeoffs(now: dt.datetime) -> list[dt.datetime]:
    """Arrival, preflight and flight all fit in the free hours."""
    out = []
    for day in (now.date() + dt.timedelta(days=k) for k in range(DAYS + 1)):
        if day.weekday() in FREE:
            first, last = (dt.datetime.combine(day, dt.time.fromisoformat(t)) for t in FREE[day.weekday()])
            t = first + PREFLIGHT
            while t + FLIGHT <= last:
                if t - PREFLIGHT > now:
                    out.append(t)
                t += EVERY
    return out


def is_free(availability: str, windows: str, t: dt.datetime) -> bool:
    """What a passenger ticked in the form. Hours they typed by hand are not read: check those with them."""
    days = availability.lower()
    day = ("weekend" if t.weekday() > 4 else "weekday") in days or t.strftime("%A").lower() in days
    return day and any(w in windows and a <= t.hour < b for w, (a, b) in WINDOWS.items())


def responses(path: Path) -> dict[str, dict]:
    head, *rows = load_workbook(path).worksheets[0].iter_rows()
    names = [c.value for c in head]
    return {r["Full Legal Name"]: r for cells in rows
            for r in [{**dict(zip(names, (c.value for c in cells))), "flown": cells[0].fill.fgColor.rgb[-6:] == GREEN}]}


def groups(path: Path) -> list[dict]:
    head, *rows = load_workbook(path, data_only=True)["Flights"].iter_rows(values_only=True)
    return [dict(zip(head, r)) for r in rows if r[0]]


def rows(people: dict[str, dict], flights: list[dict], now: dt.datetime) -> list[dict]:
    out = []
    for f in flights:
        names = [f[c] for c in ("front_passenger", "rear_passenger_1", "rear_passenger_2") if f[c]]
        known = [people[n] for n in names if n in people]
        if not known or any(p["flown"] for p in known):
            continue
        for t in takeoffs(now):
            free = all(is_free(p["Your availability"] or "", p["Preferred flight window"] or "", t) for p in known)
            out.append(dict(zip(COLUMNS, [
                f["flight_id"], ", ".join(names), t.date().isoformat(), f"{t - PREFLIGHT:%H:%M}", f"{t:%H:%M}", "yes" if free else "no",
                f["status"], "yes" if any(p["Are you a student/staff of McGill?"] == "Yes" for p in known) else "no",
                min(p["Timestamp"] for p in known).date().isoformat()])))
    return out


def pick(results: list[dict]) -> list[dict]:
    """One pilot: no two groups at the same time. McGill first, then who asked first; each gets one offer before anyone's second."""
    taken: list[dt.datetime] = []
    order = sorted({(r["mcgill"] != "yes", r["asked_on"], r["flight_id"]) for r in results})
    offers: list[dict] = []
    for _ in range(OFFERS):
        for *_, flight in order:
            for r in sorted(results, key=lambda r: (r["result"] != "suggest", r["flight_date"], r["flight_time"])):
                t = dt.datetime.fromisoformat(f"{r['flight_date']}T{r['flight_time']}")
                if r["flight_id"] == flight and r["result"] in ("suggest", "backup") and all(abs(t - x) >= PREFLIGHT + FLIGHT for x in taken):
                    taken.append(t)
                    offers.append(r)
                    break
    return sorted(offers, key=lambda r: (r["flight_date"], r["flight_time"]))


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["list"]:
        found = rows(responses(FOLDER / "discovery_flights_responses.xlsx"), groups(FOLDER / "weight_and_balance_c172m.xlsx"), dt.datetime.now())
        wb = Workbook()
        ws = wb.active
        ws.append(COLUMNS)
        for r in found:
            ws.append(list(r.values()))
        for letter, width in zip("ABCDEFGHI", (10, 60, 13, 13, 12, 16, 15, 9, 12)):
            ws.column_dimensions[letter].width = width
        ws.freeze_panes, ws.auto_filter.ref = "A2", ws.dimensions
        wb.save(FOLDER / "slots.xlsx")
        print(f"{len(found)} rows, {len({r['flight_id'] for r in found})} groups: {FOLDER / 'slots.xlsx'}")
    elif sys.argv[1:2] == ["pick"] and len(sys.argv) == 3:
        with open(sys.argv[2], encoding="utf-8-sig", newline="") as f:
            for r in pick(list(csv.DictReader(f))):
                print(f"{r['flight_date']}  be there {r['arrival_time']}, takeoff {r['flight_time']}  {r['result']:8} {r['flight_id']} {r['passengers']}")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
