"""The slot list of the discovery flights example."""
import datetime as dt

from examples.flights import slots

TUESDAY = dt.datetime(2026, 12, 29, 20)


def test_slots_fit_the_free_hours_with_the_preflight():
    found = [f"{t:%a %H:%M}" for t in slots.takeoffs(TUESDAY)][:9]
    assert found == ["Fri 15:30", "Fri 16:30", "Sat 09:30", "Sat 10:30", "Sat 11:30", "Sat 12:30", "Sat 13:30", "Sat 14:30", "Sat 15:30"]
    assert max(t + slots.FLIGHT for t in slots.takeoffs(TUESDAY)).time() <= dt.time(18)
    assert slots.takeoffs(dt.datetime(2027, 1, 2, 9, 0))[0] == dt.datetime(2027, 1, 2, 10, 30)  # too late to arrive at 9:00


def test_a_passenger_is_free_on_the_days_and_windows_they_ticked():
    saturday, friday = dt.datetime(2027, 1, 2, 11, 30), dt.datetime(2027, 1, 1, 15, 30)
    assert slots.is_free("Weekends", "Sunrise, Morning", saturday) and not slots.is_free("Weekends", "Afternoon", saturday)
    assert slots.is_free("Weekends, Fridays", "Afternoon", friday) and not slots.is_free("Weekends", "Afternoon", friday)
    assert not slots.is_free("Weekdays, Weekends", "Sunrise, Sunset, Night", saturday)


def test_offers_never_overlap_and_everyone_gets_one_first():
    def row(flight, time, result="suggest", mcgill="yes", asked="2026-10-01"):
        return {"flight_id": flight, "flight_date": "2027-01-02", "flight_time": time, "result": result, "mcgill": mcgill, "asked_on": asked}

    times = ("09:30", "10:30", "11:30")
    offers = slots.pick([row(f, t, mcgill=m) for f, m in (("A", "no"), ("B", "yes")) for t in times] + [row("C", "15:30", "no")])
    assert [(o["flight_id"], o["flight_time"]) for o in offers] == [("B", "09:30"), ("A", "11:30")]
    assert slots.pick([row("A", "09:30", "backup"), row("A", "13:30")])[-1]["result"] == "suggest"
