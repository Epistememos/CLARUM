"""Facts looked up before the rules run: read right, never guessed, and agreed by the expert (no network, no API calls)."""
import datetime as dt
import json

import pytest

from clarum import interview, lookups
from clarum.actions import outbox
from clarum.deployment import registry
from clarum.lookups import web
from clarum.rulebook import analysis, catalog
from clarum.rulebook.ir import Decision, InputField, Lookup, Meta, Outcome, Rule, Source, Workflow
from clarum.rulebook.ir import TestCase as Case
from clarum.rulebook.render import rulebook_markdown

S = Source(origin="expert", quote="test")
YES = {"certainty": "confirmed", "source": S}
DAY = dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc)


def at(hour):
    return int((DAY + dt.timedelta(hours=hour)).timestamp())


def period(start, end, change=None, **said):
    return {"timeFrom": at(start), "timeTo": at(end), "timeBec": None, "fcstChange": change, "wdir": None, "wspd": None, "wgst": None,
            "visib": "", "vertVis": None, "wxString": None, "notDecoded": None, "clouds": [], **said}


def cloud(cover, base=None, type=None):
    return {"cover": cover, "base": base, "type": type}


# 12Z to 36Z: good until 18Z, then lower and gusty; a chance of snow in fog between 14Z and 16Z
TAF = {"rawTAF": "TAF CYHU ...", "issueTime": "2026-12-30T11:40:00.000Z", "validTimeFrom": at(12), "validTimeTo": at(36), "fcsts": [
    period(12, 18, wdir=240, wspd=8, visib="6+", clouds=[cloud("SCT", 2000), cloud("BKN", 5000)]),
    period(14, 16, "PROB", visib=0.5, vertVis=300, wxString="-SN BLSN", clouds=[cloud("OVX")]),
    period(18, 36, "BECMG", timeBec=at(20), wdir=330, wspd=15, wgst=28, visib=4, wxString="-FZRA", clouds=[cloud("OVC", 900)])]}
FIXED = {"airport": "CYHU", "hours": "1", "timezone": "America/Toronto", "conditions": "main"}


@pytest.fixture(autouse=True)
def service(monkeypatch, tmp_path):
    """What the web services answer, and what they were asked."""
    asked = []
    answers = {"taf": [TAF]}

    def get_json(url, **query):
        asked.append((url, query))
        answer = answers["taf" if "taf" in url else "forecast"]
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(lookups.taf, "get_json", get_json)
    monkeypatch.setattr(lookups.forecast, "get_json", get_json)
    monkeypatch.setattr(registry, "DEPLOY_DIR", tmp_path / "deployments")
    monkeypatch.setattr(outbox, "RUNS_DIR", tmp_path / "runs")
    registry._CACHE.clear()
    service.asked, service.answers = asked, answers


def looked_up(id_, type_, fact, source="taf", fixed=FIXED, **more):
    return InputField(id=id_, type=type_, lookup=Lookup(source=source, fact=fact, fixed=fixed,
                                                       given={"date": "flight_date", "time": "flight_time"}), **{**YES, **more})


def flights():
    return Workflow(
        version=1, meta=Meta(name="Flights", final_decision="plan"),
        inputs=[InputField(id="passenger", type="string", **YES), InputField(id="flight_date", type="date", **YES),
                InputField(id="flight_time", type="string", **YES),
                looked_up("covered", "boolean", "covers_flight"), looked_up("visibility", "decimal", "visibility_sm")],
        decisions=[Decision(id="plan", question="Keep the flight?", hit_policy="first", outputs=["later", "move", "good"], **YES,
                            precedence=["too_early>*", "low>*"], rules=[
                                Rule(id="too_early", when=["not covered"], output="later", **YES),
                                Rule(id="low", when=["visibility < 5"], output="move", **YES),
                                Rule(id="fine", when=["visibility >= 5"], output="good", **YES)])],
        outcomes=[Outcome(id=o, **YES) for o in ("later", "move", "good")],
        tests=[Case(id="t", name="t", expected_outcome="good", record={
            "passenger": "A", "flight_date": "2026-12-30", "flight_time": "08:00", "covered": True, "visibility": 6})])


def row(time="08:00", day="2026-12-30", **more):
    return {"passenger": "A", "flight_date": day, "flight_time": time, **more}


def facts(time, conditions="main", hours="1", **extra):
    settings = {"airport": "CYHU", "date": "2026-12-30", "time": time, "hours": hours, "timezone": "America/Toronto", "conditions": conditions, **extra}
    read = catalog.CATALOG["taf"].settings
    return lookups.taf.read({n: read[n].read(v) for n, v in settings.items()}).facts


# ---- reading the TAF -------------------------------------------------------------------------------------

def test_the_main_forecast_at_the_local_time_of_the_flight():
    f = facts("08:00", runway_heading="240")  # 13Z
    assert (f["wind_kt"], f["gust_kt"], f["crosswind_kt"], f["visibility_sm"], f["ceiling_ft"]) == (8, 8, 0, 6, 5000)
    assert not f["thunderstorm"] and not f["precipitation"]


def test_temporary_weather_counts_only_when_asked_for():
    assert facts("09:30")["visibility_sm"] == 6
    f = facts("09:30", "worst")
    assert (f["visibility_sm"], f["ceiling_ft"], f["wind_kt"]) == (0.5, 300, 8) and f["precipitation"]


def test_while_the_weather_changes_both_periods_count():
    f = facts("13:30", runway_heading="240")  # 18:30Z, changing until 20Z
    assert (f["wind_kt"], f["gust_kt"], f["crosswind_kt"], f["visibility_sm"], f["ceiling_ft"]) == (15, 28, 28, 4, 900)
    assert f["freezing_precipitation"]


@pytest.mark.parametrize("time, hours, covered", [("07:00", "1", True), ("06:59", "1", False), ("08:00", "23", True), ("08:00", "23.5", False)])
def test_the_taf_must_cover_the_whole_flight(time, hours, covered):
    f = facts(time, hours=hours)
    assert f["covers_flight"] is covered and ("visibility_sm" in f) is covered


@pytest.mark.parametrize("broken, missing", [
    ({"visib": ""}, "visibility_sm"), ({"wspd": None}, "gust_kt"), ({"clouds": []}, "ceiling_ft"),
    ({"clouds": [cloud("BKN")]}, "ceiling_ft"), ({"notDecoded": "XX"}, "visibility_sm")])
def test_what_the_taf_does_not_say_is_missing(broken, missing):
    service.answers["taf"] = [{**TAF, "fcsts": [{**TAF["fcsts"][0], **broken}, TAF["fcsts"][2]]}]
    assert facts("08:00").get(missing) is None


def test_blowing_snow_is_not_falling_snow_and_no_ceiling_passes_every_limit():
    service.answers["taf"] = [{**TAF, "fcsts": [{**TAF["fcsts"][0], "wxString": "BLSN VCSH", "clouds": [cloud("SKC")]}, TAF["fcsts"][2]]}]
    f = facts("08:00")
    assert not f["precipitation"] and f["ceiling_ft"] == catalog.NO_CEILING


# ---- the general forecast ----------------------------------------------------------------------------------

def test_the_general_forecast_takes_the_worst_hour_and_knows_how_far_it_reaches():
    hours = [f"2026-12-30T{h:02}:00" for h in range(24)]
    service.answers["forecast"] = {"hourly": {"time": hours, **{n: [5] * 24 for n, _, _ in lookups.forecast.FACTS.values()},
                                              "wind_speed_10m": list(range(24)), "cloud_cover_low": [None] * 24},
                                   "daily": {"time": ["2026-12-30"], "sunrise": ["2026-12-30T07:35"], "sunset": ["2026-12-30T16:20"]}}
    settings = {"latitude": 45.5, "longitude": -73.2, "time": dt.time(9, 30), "hours": 1.0, "timezone": catalog.ZoneInfo("America/Toronto")}
    f = lookups.forecast.read({**settings, "date": dt.date(2026, 12, 30)}).facts
    assert f["covers_flight"] and f["wind_kt"] == 11 and f["low_cloud_percent"] is None  # 09:00 to 11:00
    sun = lambda h, m: [lookups.forecast.read({**settings, "date": dt.date(2026, 12, 30), "time": dt.time(h, m)}).facts[n]  # noqa: E731
                        for n in ("daylight", "minutes_before_sunset")]
    assert [sun(7, 34), sun(7, 35), sun(15, 20), sun(15, 21)] == [[False, 466], [True, 465], [True, 0], [False, -1]]
    assert lookups.forecast.read({**settings, "date": dt.date(2026, 12, 31)}).facts == {"covers_flight": False}


# ---- filling a row -----------------------------------------------------------------------------------------

def test_one_request_fills_every_fact_and_no_personal_value_leaves():
    filled, notes = lookups.fill(flights(), row())
    assert filled["visibility"] == 6 and filled["covered"] is True and "CYHU issued 2026-12-30 11:40Z" in notes["visibility"]["from"]
    assert service.asked == [(lookups.taf.URL, {"ids": "CYHU", "format": "json"})]


def test_a_value_in_the_row_is_kept():
    filled, notes = lookups.fill(flights(), row(covered="yes", visibility="3"))
    assert filled["visibility"] == "3" and not notes and not service.asked


@pytest.mark.parametrize("answer, record, why", [
    (web.LookupFailed("aviationweather.gov did not answer"), row(), "did not answer"),
    ([], row(), "no TAF is published"),
    ([{"unexpected": 1}], row(), "could not be read"),
    ([TAF], row(time="3pm"), "HH:MM"),
    ([TAF], row(time=""), "the row has no flight_time"),
    ([TAF], row(time=float("nan")), "the row has no flight_time")])
def test_what_cannot_be_looked_up_stays_empty_with_the_reason(answer, record, why):
    service.answers["taf"] = answer
    filled, notes = lookups.fill(flights(), record)
    assert filled["visibility"] is None and why in notes["visibility"]["missing"]


def test_a_failed_request_is_not_repeated_for_every_row(monkeypatch):
    tried = []

    def down(url, timeout):
        tried.append(url)
        raise OSError("down")

    monkeypatch.setattr(web.urllib.request, "urlopen", down)
    monkeypatch.setattr(web, "_kept", {})
    for _ in range(3):
        with pytest.raises(web.LookupFailed, match="example.org did not answer"):
            web.get_json("https://example.org/x", a=1)
    assert len(tried) == 1


# ---- a deployed workflow -------------------------------------------------------------------------------------

def test_a_deployed_workflow_looks_up_then_decides_and_keeps_what_it_saw():
    registry.deploy("f", flights())
    assert [registry.run("f", row(t))["outcome"] for t in ("08:00", "13:30", "06:00")] == ["good", "move", "later"]
    late = registry.run("f", row("06:00"))["looked_up"]
    assert lookups.in_words(late).count("TAF CYHU") == 1 and "not the whole flight" in lookups.in_words(late)
    assert registry.runs("f")[1]["looked_up"]["visibility"]["value"] == 4
    service.answers["taf"] = web.LookupFailed("aviationweather.gov did not answer")
    r = registry.run("f", row())
    assert r["outcome"] == "ESCALATE" and "did not answer" in r["reason"]


@pytest.mark.parametrize("rule", ["storm == True", "storm != False", "storm in [True]", "storm"])
def test_a_flight_is_not_kept_because_the_storm_could_not_be_looked_up(rule):
    wf = flights()
    wf.inputs[4] = looked_up("storm", "boolean", "thunderstorm")
    wf.decisions[0].rules = [Rule(id="low", when=[rule], output="move", **YES), Rule(id="fine", when=[], output="good", **YES)]
    wf.tests[0].record["storm"] = False
    registry.deploy("f", wf)
    assert registry.run("f", row())["outcome"] == "good"
    service.answers["taf"] = web.LookupFailed("down")
    assert registry.run("f", row())["outcome"] == "ESCALATE"


def test_the_results_of_a_run_show_the_facts_and_their_source():
    registry.deploy("f", flights())
    run, _ = outbox.start("f", [row("13:30"), row("08:00", visibility="2", covered="yes")], "file")
    head, first, second = outbox.results_file(run.id).read_text(encoding="utf-8").splitlines()
    assert head.endswith("covered,visibility,looked_up") and first.endswith("True,4.0,TAF CYHU issued 2026-12-30 11:40Z")
    assert ",move," in second and second.endswith("yes,2,")


# ---- the checklist and the interview --------------------------------------------------------------------------

def blocked(wf):
    return {(i.code, i.element_ids[0]) for i in analysis.blocking(analysis.analyze(wf)[0])}


def test_the_checklist_accepts_a_confirmed_lookup_and_its_columns_are_used():
    issues, _ = analysis.analyze(flights())
    assert not analysis.blocking(issues)
    assert [i.element_ids for i in issues if i.code == "unused_input"] == [["passenger"]]
    assert "looked up" in rulebook_markdown(flights()).lower() and "CYHU" not in rulebook_markdown(flights(), for_tester=True)


@pytest.mark.parametrize("change, says", [
    ({"source": "metar"}, "no lookup"), ({"fact": "fog"}, "no fact"), ({"fact": "covers_flight"}, "is boolean, not decimal"),
    ({"fact": "crosswind_kt"}, "'runway_heading' is not set"), ({"fixed": {**FIXED, "airport": "Montreal"}}, "4-letter"),
    ({"fixed": {**FIXED, "conditions": "some"}}, "'main' or 'worst'"), ({"fixed": {**FIXED, "timezone": "Montreal"}}, "time zone"),
    ({"given": {"date": "flight_date", "time": "covered"}}, "not a column")])
def test_the_checklist_refuses_a_lookup_that_cannot_work(change, says):
    wf = flights()
    wf.inputs[4].lookup = wf.inputs[4].lookup.model_copy(update=change)
    assert any(says in p for p in catalog.problems(wf, wf.inputs[4])) and ("bad_lookup", "visibility") in blocked(wf)


def test_the_source_of_a_fact_has_to_be_confirmed_by_the_expert():
    wf = flights()
    wf.inputs[4].certainty = "stated"
    assert blocked(wf) == {("lookup_unconfirmed", "visibility")}

    s = interview.Session(turn=2, workflow=wf)
    s.transcript.append(interview.Message(role="expert", text="Yes, that is right.", turn=2))
    data = json.loads(wf.inputs[4].model_dump_json()) | {"certainty": "confirmed"}
    change = [{"op": "upsert", "kind": "input", "id": "visibility", "data_json": json.dumps(data), "reason": "agreed"}]
    interview.apply_changes(s, change, set())
    assert s.workflow.inputs[4].certainty == "stated"  # nobody asked
    s.question = interview.Question(text="I read the lowest visibility from the CYHU TAF. Correct?", targets=["visibility"])
    interview.apply_changes(s, change, {"visibility"})
    assert s.workflow.inputs[4].certainty == "confirmed" and not blocked(s.workflow)
