"""Create two demo sessions from the built-in expense-report example (no LLM calls, no cost).

    .venv\\Scripts\\python scripts\\demo_sessions.py

demo_interview: mid-interview, one rule still to confirm, a question waiting.
demo_tested:    finished interview, one test round approved as the regression suite.
The conversation text is written by hand to illustrate the flow; it is not model output.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from clarum import storage  # noqa: E402
from clarum.interview import (Message, Question, Session, TestRun, apply_changes, approve_round,  # noqa: E402
                              blocking_issues, refresh_analysis, rerun)
from fixtures.sample_workflow import expense_workflow  # noqa: E402

DESCRIPTION = (
    "We check employee expense reports. Receipts are mandatory above 50 EUR. Reports submitted more than 30 days "
    "after the expense are rejected. Entertainment expenses of 200 EUR or more get flagged for the finance manager. "
    "Everything else is approved."
)


def _changes(wf, quote_for):
    out = [{"op": "upsert", "kind": "meta", "id": "workflow", "data_json": wf.meta.model_dump_json(), "reason": "workflow identity"}]
    for kind in ("input", "term", "derived", "decision", "outcome"):
        for e in wf.collection(kind):
            d = json.loads(e.model_dump_json())
            d["certainty"], d["source"] = "stated", {"origin": "expert", "quote": quote_for(e.id)}
            for r in d.get("rules", []):
                r["certainty"], r["source"] = "stated", {"origin": "expert", "quote": quote_for(r["id"])}
            out.append({"op": "upsert", "kind": kind, "id": e.id, "data_json": json.dumps(d), "reason": "from the expert's description"})
    return out


QUOTES = {
    "reject_late": "submitted more than 30 days after the expense are rejected",
    "days_late": "more than 30 days after the expense",
    "late_submission": "more than 30 days after the expense",
    "flag_entertainment": "Entertainment expenses of 200 EUR or more get flagged",
    "approve_rest": "Everything else is approved",
}


def quote_for(element_id: str) -> str:
    return QUOTES.get(element_id, "Receipts are mandatory above 50 EUR")


def build(session_id: str, title: str) -> Session:
    s = Session(id=session_id, title=title)
    s.turn = 1
    s.transcript.append(Message(role="expert", text=DESCRIPTION, turn=1))
    wf = expense_workflow()
    wf.meta.name = title
    apply_changes(s, _changes(wf, quote_for), set())
    return s


def interview() -> Session:
    s = build("demo_interview", "demo: expense report check")
    # the analyst assumed the 200 EUR threshold includes exactly 200: mark it inferred so it must be confirmed
    for d in s.workflow.decisions:
        for r in d.rules:
            if r.id == "flag_entertainment":
                r.certainty, r.source.origin = "inferred", "llm_inference"
                r.source.quote = "assumed 200 EUR itself is flagged"
    s.phase = "clarify"
    refresh_analysis(s)
    s.say("Thanks. I've drafted the rulebook: 5 inputs, 2 decision tables and 3 outcomes. One point is still my assumption.")
    s.question = Question(
        text="An entertainment expense of exactly 200 EUR: should it be flagged for the finance manager?",
        why="Your description says \"200 EUR or more\", but thresholds are often meant as strictly above. The code needs one answer.",
        options=["Yes, 200 EUR and above", "No, only above 200 EUR"], targets=["flag_entertainment"])
    s.say(s.question.text)
    return s


def tested() -> Session:
    s = build("demo_tested", "demo: expense report check (tested)")
    refresh_analysis(s)
    s.phase = "testing"
    base = {"amount": "120.00", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-03-10"}
    cases = [
        ("travel with receipt", "normal", {}, "approve", "agree"),
        ("no receipt above 50", "normal", {"has_receipt": "no"}, "reject", "agree"),
        ("exactly 30 days late", "boundary", {"submission_date": "2025-03-31"}, "approve", "agree"),
        ("31 days late", "boundary", {"submission_date": "2025-04-01"}, "reject", "agree"),
        ("entertainment at 200", "boundary", {"category": "entertainment", "amount": "200"}, "flag", "agree"),
        ("late entertainment", "trap", {"category": "entertainment", "amount": "500", "submission_date": "2025-05-01"}, "flag", "tester_misread"),
        ("missing category", "invalid_input", {"category": ""}, "INVALID_INPUT", "agree"),
    ]
    run = []
    for name, kind, delta, predicted, verdict in cases:
        c = {"name": name, "kind": kind, "record": {**base, **delta}, "judgment_values": {}, "predicted_outcome": predicted,
             "predicted_rules": [], "reasoning": "", "ambiguity": "", "verdict": verdict, "review": "ok" if verdict == "agree" else "resolved",
             "explanation": "", "fix_suggestion": "", "question_for_expert": "", "intended_outcome": ""}
        if verdict == "tester_misread":
            c.update(explanation="The rules are checked in order, so lateness wins over the entertainment flag.",
                     fix_suggestion="Say explicitly in the rulebook that a late report is rejected even when it would be flagged.",
                     expert_answer="Correct result is reject")
        run.append(c)
    s.test_runs = [TestRun(round=1, cases=run, summary="7 cases, 6 agreed, 1 wording issue fixed with the expert.")]
    for k, c in enumerate(run, 1):
        c["name"] = f"R1.{k:02d} {c['name']}"
    rerun(s)
    s.say("Test round 1: 7 cases, 6 agreed, 1 to review with you.", "system")
    s.say("Should a late entertainment expense be flagged or rejected?", "clarum")
    s.turn += 1
    s.transcript.append(Message(role="expert", text="Rejected. Lateness always wins.", turn=s.turn))
    approve_round(s)
    return s


if __name__ == "__main__":
    for s in (interview(), tested()):
        storage.delete(s.id)  # start over: a new demo does not continue the saved one
        storage.save(s)
        print(f"saved {s.id}: phase={s.phase}, blocking={len(blocking_issues(s))}, tests={len(s.workflow.tests)}")
