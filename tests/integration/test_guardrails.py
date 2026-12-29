"""What each source of changes may do to the rulebook (no API calls). The basics are in test_engine.py."""
import json

import pytest

from clarum import interview
from clarum.interview import numbers
from clarum.interview.guardrails import AGREED, EXPERT_EDIT, FROM_MODEL, SUGGESTION

from fixtures.sample_workflow import expense_workflow


def ch(kind, id_, data=None, op="upsert"):
    return {"op": op, "kind": kind, "id": id_, "data_json": json.dumps(data or {}), "reason": "test"}


def session(text="Receipts are required above 50 EUR."):
    s = interview.Session(turn=2, workflow=expense_workflow())
    s.transcript.append(interview.Message(role="expert", text=text, turn=2))
    return s


def decision(s, id_="final_decision"):
    return next(d for d in s.workflow.decisions if d.id == id_).model_dump()


# ---- an accepted suggestion adds, it does not rewrite ---------------------------------------------------

def test_a_suggestion_keeps_whose_words_the_rules_rest_on():
    s = session()
    before = {r.id: r.source.origin for r in s.workflow.decisions[1].rules}
    d = decision(s)
    d["rules"].insert(0, {"id": "duplicate", "when": ["amount > 9000"], "output": "flag"})
    n, errors = interview.apply_changes(s, [ch("decision", "final_decision", d)], {"final_decision"}, SUGGESTION)
    after = {r.id: r.source.origin for r in s.workflow.decisions[1].rules}
    assert n == 1 and not errors and after == {"duplicate": "best_practice", **before}


@pytest.mark.parametrize("change", [
    lambda rules: rules[0].update(when=["days_late > 90"]),
    lambda rules: rules.pop(0),
    lambda rules: rules.reverse(),
])
def test_a_suggestion_cannot_rewrite_the_experts_rules(change):
    s = session()
    d, was = decision(s), s.workflow.model_dump()
    change(d["rules"])
    n, errors = interview.apply_changes(s, [ch("decision", "final_decision", d)], {"final_decision"}, SUGGESTION)
    assert n == 0 and errors and s.workflow.model_dump() == was


# ---- what the model cannot do without asking --------------------------------------------------------------

def test_the_order_of_rules_is_not_changed_silently():
    s = session()
    d = decision(s)
    d["rules"][0], d["rules"][2] = d["rules"][2], d["rules"][0]
    _, errors = interview.apply_changes(s, [ch("decision", "final_decision", d)], set())
    assert errors and "order" in errors[0] and s.workflow.decisions[1].rules[0].id == "reject_late"
    _, errors = interview.apply_changes(s, [ch("decision", "final_decision", d)], {"flag_entertainment"})
    assert not errors and s.workflow.decisions[1].rules[0].id == "flag_entertainment"


def test_the_order_may_change_when_the_expert_just_said_so():
    s = session("Entertainment comes first, before anything about lateness.")
    d = decision(s)
    d["rules"][0], d["rules"][2] = d["rules"][2], d["rules"][0]
    d["source"] = {"origin": "expert", "quote": "Entertainment comes first"}
    _, errors = interview.apply_changes(s, [ch("decision", "final_decision", d)], set())
    assert not errors


def test_confirmed_rules_do_not_disappear_with_their_table():
    s = session()
    s.workflow.decisions[0].certainty = "inferred"
    _, errors = interview.apply_changes(s, [ch("decision", "receipt_check", op="delete")], set())
    assert errors and "receipt_needed" in errors[0] and len(s.workflow.decisions) == 2
    _, errors = interview.apply_changes(s, [ch("decision", "receipt_check", op="delete")], {"receipt_check"})
    assert not errors and len(s.workflow.decisions) == 1


def test_the_final_decision_is_not_switched_silently():
    s = session()
    _, errors = interview.apply_changes(s, [ch("meta", "workflow", {"final_decision": "receipt_check"})], set())
    assert errors and s.workflow.meta.final_decision == "final_decision"
    _, errors = interview.apply_changes(s, [ch("meta", "workflow", {"final_decision": "receipt_check"})], {"receipt_check"})
    assert not errors and s.workflow.meta.final_decision == "receipt_check"


@pytest.mark.parametrize("change", [ch("term", "x", op="update"), {**ch("term", "x"), "data_json": "[1]"}, ch("nothing", "x")])
def test_a_change_that_makes_no_sense_is_refused(change):
    s = session()
    n, errors = interview.apply_changes(s, [change], set())
    assert n == 0 and len(errors) == 1


# ---- numbers the expert never said -------------------------------------------------------------------------

def stated(when):
    return {"type": "boolean", "expression": when, "certainty": "stated",
            "source": {"origin": "expert", "quote": "Receipts are required above"}}


def test_a_quote_does_not_cover_a_number_it_does_not_contain():
    s = session()
    interview.apply_changes(s, [ch("derived", "right", stated("amount > 50")), ch("derived", "wrong", stated("amount > 80"))], set())
    got = {d.id: d.certainty for d in s.workflow.derived}
    assert got["right"] == "stated" and got["wrong"] == "inferred"
    assert any(m.text == "number check" and "80" in m.detail[0] for m in s.transcript)


def test_a_number_from_the_question_just_answered_counts():
    s = session("Receipts are required above that, yes.")
    s.question = interview.Question(text="Is the limit 80 EUR?")
    interview.apply_changes(s, [ch("derived", "limit", stated("amount > 80"))], set())
    assert s.workflow.derived[-1].certainty == "stated"


@pytest.mark.parametrize("words, number", [
    ("above 50 EUR", 50), ("above 50 EUR", 51), ("1,500 dollars", 1500), ("10 000 euros", 10000), ("over 5k", 5000), ("7.500 EUR", 7500),
    ("within 10%", 0.1), ("within 2 percent", 1.02), ("two months", 60), ("three weeks", 21), ("sixty days", 60), ("twenty-five", 25),
    ("two hundred and fifty", 250), ("a dozen", 12), ("a year", 365),
])
def test_numbers_are_read_as_people_say_them(words, number):
    assert numbers.not_said({number}, words) == []


@pytest.mark.parametrize("words, number", [("above 50 EUR", 80), ("within 10%", 0.2), ("two months", 90), ("no number here", 50)])
def test_other_numbers_are_not(words, number):
    assert numbers.not_said({number}, words) == [number]


# ---- the table of who may do what ----------------------------------------------------------------------------

def test_only_the_model_has_to_earn_a_certainty():
    assert FROM_MODEL.confirms is None and FROM_MODEL.asks_others
    assert all(a.confirms for a in (SUGGESTION, EXPERT_EDIT, AGREED))
    assert not SUGGESTION.changes_rules and SUGGESTION.asks_others
