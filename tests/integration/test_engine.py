"""Guardrails, exports and the full phase flow, with a scripted fake LLM (no API calls)."""
import json
import subprocess
import sys

from clarum import interview
from clarum.export import bundle
from clarum.interview import guard, rounds
from clarum.llm.client import LLM

from fixtures.sample_workflow import expense_workflow


def ch(kind, id_, data, op="upsert", reason="test"):
    return {"op": op, "kind": kind, "id": id_, "data_json": json.dumps(data), "reason": reason}


def session_with_text(text="Receipts are required above 50 EUR."):
    s = interview.Session()
    s.turn = 1
    s.transcript.append(interview.Message(role="expert", text=text, turn=1))
    return s


def test_stated_requires_verbatim_quote():
    s = session_with_text("Receipts are required above 50 EUR. Columns: amount, amount2.")
    data = {"type": "decimal", "certainty": "stated", "source": {"origin": "expert", "quote": "invented words"}}
    interview.apply_changes(s, [ch("input", "amount", data)], set())
    assert s.workflow.inputs[0].certainty == "inferred"

    data["source"]["quote"] = "required above 50 EUR"
    interview.apply_changes(s, [ch("input", "amount2", data)], set())
    assert s.workflow.inputs[1].certainty == "stated"


def test_confirmed_only_for_targets():
    s = session_with_text("Receipts are required above 50 EUR. The has_receipt column is yes/no.")
    data = {"type": "boolean", "certainty": "confirmed", "source": {"origin": "llm_inference"}}
    interview.apply_changes(s, [ch("input", "has_receipt", data)], set())
    assert s.workflow.inputs[0].certainty == "inferred"
    interview.apply_changes(s, [ch("input", "has_receipt", data)], {"has_receipt"})
    assert s.workflow.inputs[0].certainty == "confirmed"


def test_no_silent_change_of_confirmed_element():
    s = session_with_text()
    s.workflow = expense_workflow()
    rule = s.workflow.decisions[0].model_dump()
    rule["rules"][0]["when"] = ["amount > 80", "not has_receipt"]  # silently moves a confirmed threshold
    _, errors = interview.apply_changes(s, [ch("decision", "receipt_check", rule)], set())
    assert errors and "receipt_needed" in errors[0]
    assert s.workflow.decisions[0].rules[0].when[0] == "amount > 50"
    # allowed when the expert was asked about it
    _, errors = interview.apply_changes(s, [ch("decision", "receipt_check", rule)], {"receipt_needed"})
    assert not errors and s.workflow.decisions[0].rules[0].when[0] == "amount > 80"


def test_column_lock_keeps_a_renamed_column_inferred():
    s = session_with_text("Each row has expense_type and amount (in USD).")
    stated = {"type": "decimal", "certainty": "stated", "source": {"origin": "expert", "quote": "amount (in USD)"}}
    interview.apply_changes(s, [ch("input", "amount", stated), ch("input", "expense_amount", stated)], set())
    got = {i.id: i.certainty for i in s.workflow.inputs}
    assert got == {"amount": "stated", "expense_amount": "inferred"}
    interview.refresh_analysis(s)
    assert any(i["element_ids"] == ["expense_amount"] and "named exactly 'expense_amount'" in i["message"] for i in s.issues)
    assert any(m.text == "column lock" for m in s.transcript if m.role == "trace")


def test_column_lock_needs_the_exact_name_in_the_question():
    s = session_with_text("Each row has expense_type and amount.")
    confirmed = {"type": "boolean", "certainty": "confirmed", "source": {"origin": "expert"}}
    # targeted, but the question never showed the name: not enough
    s.question = interview.Question(text="Do you also track tolls separately?", targets=["is_toll"])
    interview.apply_changes(s, [ch("input", "is_toll", confirmed)], {"is_toll"})
    assert s.workflow.inputs[0].certainty == "inferred"
    # the question shows the exact name and targets it: confirmed
    s.question = interview.Question(text="Is there a column named is_toll (yes/no)?", targets=["is_toll"])
    interview.apply_changes(s, [ch("input", "is_toll", confirmed)], {"is_toll"})
    assert s.workflow.inputs[0].certainty == "confirmed"
    # once confirmed, later edits keep it
    s.question = None
    edited = {**confirmed, "description": "toll or parking", "certainty": "stated",
              "source": {"origin": "expert", "quote": "expense_type and amount"}}
    interview.apply_changes(s, [ch("input", "is_toll", edited)], set())
    assert s.workflow.inputs[0].certainty == "stated"


def test_result_lock_keeps_an_added_result_inferred():
    s = session_with_text("The three results we use are reimburse and send_back.")
    stated = {"action": "other", "certainty": "stated", "source": {"origin": "expert", "quote": "The three results we use"}}
    interview.apply_changes(s, [ch("outcome", "reimburse", stated), ch("outcome", "escalate_to_expert", stated)], set())
    got = {o.id: o.certainty for o in s.workflow.outcomes}
    assert got == {"reimburse": "stated", "escalate_to_expert": "inferred"}
    interview.refresh_analysis(s)
    assert any("result named exactly 'escalate_to_expert'" in i["message"] for i in s.issues)
    assert any(m.text == "result lock" for m in s.transcript if m.role == "trace")
    # confirmed once a question shows the exact name
    s.question = interview.Question(text="Should I add a result called escalate_to_expert?", targets=["escalate_to_expert"])
    interview.apply_changes(s, [ch("outcome", "escalate_to_expert", {**stated, "certainty": "confirmed"})], {"escalate_to_expert"})
    assert s.workflow.outcomes[1].certainty == "confirmed"


def test_column_lock_whole_words_only():
    assert guard.mentions("columns: amount (in USD)", "amount")
    assert not guard.mentions("columns: expense_amount", "amount")
    assert not guard.mentions("columns: amount", "amount_usd")


def test_bad_expression_refused():
    s = session_with_text()
    _, errors = interview.apply_changes(s, [ch("derived", "x", {"type": "integer", "expression": "__import__('os').system('x')"})], set())
    assert errors and not s.workflow.derived


def test_export_and_generated_tests_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(bundle, "OUTPUTS_DIR", tmp_path)
    s = interview.Session()
    s.workflow = expense_workflow()
    s.test_runs = [interview.TestRun(round=1, cases=[
        {"name": "ok", "kind": "normal", "record": {"amount": "20", "has_receipt": "no", "category": "meals", "expense_date": "2025-01-01", "submission_date": "2025-01-05"}},
        {"name": "late", "kind": "boundary", "record": {"amount": "20", "has_receipt": "yes", "category": "meals", "expense_date": "2025-01-01", "submission_date": "2025-02-01"}},
    ])]
    interview.approve_round(s)
    assert [t.expected_outcome for t in s.workflow.tests] == ["approve", "reject"]
    files = bundle.export_all(s)
    for key in ("rulebook_pdf", "code", "tests", "zip"):
        assert files[key].exists() and files[key].stat().st_size > 0
    assert (files["vault"] / ".obsidian" / "graph.json").exists()
    assert list((files["vault"] / "Rules").glob("*.md"))
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(files["tests"])], cwd=files["tests"].parent, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


# ---- full flow with a scripted LLM ---------------------------------------------------------

def test_full_flow_with_fake_llm(monkeypatch):
    wf = expense_workflow()
    S = {"origin": "expert", "quote": "receipts above 50"}

    def el(e):
        d = e.model_dump()
        d["certainty"], d["source"] = "stated", S
        for r in d.get("rules", []):
            r["certainty"], r["source"] = "stated", S
        return d

    first_turn = {
        "changes": [ch("meta", "workflow", wf.meta.model_dump())]
        + [ch("input", i.id, el(i)) for i in wf.inputs]
        + [ch("derived", d.id, el(d)) for d in wf.derived]
        + [ch("decision", d.id, el(d)) for d in wf.decisions]
        + [ch("outcome", o.id, el(o)) for o in wf.outcomes],
        "message_to_expert": "Understood.",
        "question": {"text": "", "why": "", "options": [], "targets": []},
        "phase_signal": "core_complete",
    }
    suggestion = {"suggestions": [{"title": "Duplicate check", "rationale": "Avoid paying twice", "url": "https://example.org",
                                   "question": "Add it?", "changes": [ch("input", "is_duplicate", {"type": "boolean", "required": False, "certainty": "suggested"})]}]}
    tester = {"cases": [{"name": "simple", "kind": "normal", "record_json": json.dumps({"amount": "20", "has_receipt": "no", "category": "meals", "expense_date": "2025-01-01", "submission_date": "2025-01-05"}),
                         "judgment_values_json": "{}", "predicted_outcome": "approve", "predicted_rules": [], "reasoning": "", "ambiguity": ""}]}
    judge = {"verdicts": [], "summary": "ok"}

    def fake_call(self, *, purpose, **kw):
        return {"interview": first_turn, "best_practices": suggestion, "tester": tester, "judge": judge}[purpose]

    monkeypatch.setattr(LLM, "__init__", lambda self, settings, ledger: None)
    monkeypatch.setattr(LLM, "call", fake_call)

    s = interview.Session()
    interview.handle_expert_message(s, "We check expense reports. Each row has amount, has_receipt, category, expense_date "
                                    "and submission_date. We need receipts above 50 EUR. More than 30 days late is rejected, entertainment from 200 EUR is flagged. Results: approve, reject or flag.")
    assert s.phase == "best_practices", [i["message"] for i in s.issues]
    assert all(r.certainty == "stated" for d in s.workflow.decisions for r in d.rules)

    interview.start_best_practices(s)
    assert s.question and s.question.kind == "suggestion"
    assert "`is_duplicate`" in s.question.text  # the new column's exact name is shown
    interview.handle_expert_message(s, "Accept")
    assert any(i.id == "is_duplicate" and i.certainty == "confirmed" and i.source.origin == "best_practice" for i in s.workflow.inputs)
    assert s.phase == "testing"

    interview.run_test_round(s)
    assert s.test_runs and s.test_runs[0].cases
    interview.approve_round(s)
    assert s.phase == "complete" and s.workflow.tests
    kinds = {m.kind for m in s.transcript if m.role == "trace"}
    assert {"thought", "action", "check"} <= kinds
    titles = [m.text for m in s.transcript if m.role == "trace"]
    assert "update rulebook" in titles and "run checks" in titles and "save regression suite" in titles


def test_short_quotes_do_not_count():
    assert not guard.quote_found("yes", "yes thats right")
    assert guard.quote_found("60 days", "its 60 days, more than that is late")


def test_a_no_does_not_confirm():
    s = session_with_text("Each row has amount and has_receipt. Receipts are required above 50 EUR.")
    inferred = {"type": "decimal", "description": "limit", "certainty": "inferred", "source": {"origin": "llm_inference"}}
    interview.apply_changes(s, [ch("input", "amount", inferred)], set())
    s.question = interview.Question(text="Is the amount in EUR?", targets=["amount"])
    s.turn = 2
    s.transcript.append(interview.Message(role="expert", text="no, its in USD", turn=2))
    # unchanged and marked confirmed after a "no": refused
    interview.apply_changes(s, [ch("input", "amount", {**inferred, "certainty": "confirmed"})], {"amount"})
    assert s.workflow.inputs[0].certainty == "inferred"
    assert any(m.text == "not confirmed" for m in s.transcript if m.role == "trace")
    # changed to what the expert said: confirmed
    interview.apply_changes(s, [ch("input", "amount", {**inferred, "unit": "USD", "certainty": "confirmed"})], {"amount"})
    assert s.workflow.inputs[0].certainty == "confirmed"


def test_a_no_does_not_confirm_a_column_name():
    s = session_with_text("Each row has expense_type and amount.")
    data = {"type": "decimal", "certainty": "inferred", "source": {"origin": "llm_inference"}}
    interview.apply_changes(s, [ch("input", "expense_amount", data)], set())
    s.question = interview.Question(text="Is the column named exactly expense_amount?", targets=["expense_amount"])
    s.turn = 2
    s.transcript.append(interview.Message(role="expert", text="nope, its amount", turn=2))
    interview.apply_changes(s, [ch("input", "expense_amount", {**data, "description": "x", "certainty": "confirmed"})],
                         {"expense_amount"})
    assert s.workflow.inputs[0].certainty == "inferred"


def test_suite_never_saves_a_result_the_expert_rejected(monkeypatch):
    s = interview.Session()
    s.workflow = expense_workflow()
    late = {"name": "R1.01 late entertainment", "kind": "trap",
            "record": {"amount": "500", "has_receipt": "yes", "category": "entertainment",
                       "expense_date": "2025-03-01", "submission_date": "2025-05-01"},
            "judgment_values": {}, "predicted_outcome": "flag", "verdict": "needs_expert", "intended_outcome": "flag",
            "explanation": "", "fix_suggestion": "", "question_for_expert": "Flag or reject?", "targets": []}
    s.test_runs = [interview.TestRun(round=1, cases=[late])]
    late = s.test_runs[0].cases[0]  # the run keeps its own copy
    interview.rerun(s)
    assert late.actual_outcome == "reject"
    s.review_queue, s.phase = [late.name], "test_review"
    rounds.ask_next_review(s)
    monkeypatch.setattr(rounds, "interviewer_turn", lambda s, text, note="": None)  # the model changes nothing

    interview.handle_expert_message(s, "Correct result is flag")
    # the code still says reject: the case comes back instead of being saved
    assert s.phase == "test_review" and s.question and s.question.kind == "test_review"
    assert "Still wrong" in s.question.text
    assert interview.approve_round(s) is False and not s.workflow.tests

    interview.handle_expert_message(s, "ok you're right, reject is correct")  # free text naming one result
    assert s.phase == "testing"
    assert interview.approve_round(s) is True
    assert [t.expected_outcome for t in s.workflow.tests] == ["reject"]
