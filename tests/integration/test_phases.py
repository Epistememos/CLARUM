"""The way through the phases, and a best practice the expert first asks about (scripted model, no API calls)."""
import json

import pytest

from clarum import interview
from clarum.interview.phases import MOVES, SKIP, move
from clarum.interview.session import Suggestion
from clarum.llm.client import LLM

NO_QUESTION = {"text": "", "why": "", "options": [], "targets": []}
ASKS = {"text": "For every vendor?", "why": "", "options": ["Yes"], "targets": []}
ADDS = {"op": "upsert", "kind": "term", "id": "duplicate", "reason": "x",
        "data_json": json.dumps({"name": "duplicate", "definition": "the same invoice twice"})}


def turn(changes=(), question=NO_QUESTION):
    return {"changes": list(changes), "message_to_expert": "", "question": question, "phase_signal": "continue"}


@pytest.fixture
def reviewing(monkeypatch):
    answers = []
    monkeypatch.setattr(LLM, "__init__", lambda self, settings, ledger: None)
    monkeypatch.setattr(LLM, "call", lambda self, **k: answers.pop(0) if answers else turn(question=ASKS))
    s = interview.Session(phase="best_practices", suggestions=[Suggestion(title="Duplicates", question="Add it?"), Suggestion(title="Audit log")])
    s.question = interview.Question(text="Add it?", kind="suggestion", ref="0")
    return s, answers


def test_asking_about_a_suggestion_is_not_rejecting_it(reviewing):
    s, answers = reviewing
    answers += [turn(question=ASKS), turn([ADDS])]
    interview.handle_expert_message(s, "maybe, for which vendors?")
    assert s.suggestions[0].status == "pending" and not s.workflow.rejected and s.suggestion_index == 0
    assert s.question.text == "For every vendor?" and "Reject" in s.question.options
    interview.handle_expert_message(s, "yes, all of them")
    assert s.suggestions[0].status == "modified" and not s.workflow.rejected
    assert s.suggestion_index == 1 and "Audit log" in s.question.text  # on to the next one


def test_a_suggestion_can_still_be_rejected_after_a_question(reviewing):
    s, answers = reviewing
    answers += [turn(question=ASKS), turn()]
    interview.handle_expert_message(s, "maybe, for which vendors?")
    interview.handle_expert_message(s, "no, we never get those")
    assert s.suggestions[0].status == "rejected" and [r.summary for r in s.workflow.rejected] == ["Duplicates"]


def test_an_event_that_does_not_count_changes_nothing():
    s = interview.Session(phase="testing")
    assert move(s, "core_complete") is False and s.phase == "testing"
    assert move(s, "reopened") is True and s.phase == "clarify"


def test_every_phase_can_be_reached_and_skipped():
    phases = set(SKIP)
    assert {to for _, to in MOVES.values()} == phases - {"intake"}
    s = interview.Session()
    for _ in phases:
        interview.skip_phase(s)
    assert s.phase == "complete"
