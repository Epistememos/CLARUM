"""Guardrails, exports and the full phase flow, with a scripted fake LLM (no API calls)."""
import json
import subprocess
import sys

import pytest

from clarum import engine, export, testing
from clarum.llm import LLM

from fixtures.sample_workflow import expense_workflow


def ch(kind, id_, data, op="upsert", reason="test"):
    return {"op": op, "kind": kind, "id": id_, "data_json": json.dumps(data), "reason": reason}


def session_with_text(text="Receipts are required above 50 EUR."):
    s = engine.Session()
    s.turn = 1
    s.transcript.append(engine.Message(role="expert", text=text, turn=1))
    return s


def test_stated_requires_verbatim_quote():
    s = session_with_text()
    data = {"type": "decimal", "certainty": "stated", "source": {"origin": "expert", "quote": "invented words"}}
    engine.apply_changes(s, [ch("input", "amount", data)], set())
    assert s.workflow.inputs[0].certainty == "inferred"

    data["source"]["quote"] = "required above 50 EUR"
    engine.apply_changes(s, [ch("input", "amount2", data)], set())
    assert s.workflow.inputs[1].certainty == "stated"


def test_confirmed_only_for_targets():
    s = session_with_text()
    data = {"type": "boolean", "certainty": "confirmed", "source": {"origin": "llm_inference"}}
    engine.apply_changes(s, [ch("input", "has_receipt", data)], set())
    assert s.workflow.inputs[0].certainty == "inferred"
    engine.apply_changes(s, [ch("input", "has_receipt", data)], {"has_receipt"})
    assert s.workflow.inputs[0].certainty == "confirmed"


def test_no_silent_change_of_confirmed_element():
    s = session_with_text()
    s.workflow = expense_workflow()
    rule = s.workflow.decisions[0].model_dump()
    rule["rules"][0]["when"] = ["amount > 80", "not has_receipt"]  # silently moves a confirmed threshold
    _, errors = engine.apply_changes(s, [ch("decision", "receipt_check", rule)], set())
    assert errors and "receipt_needed" in errors[0]
    assert s.workflow.decisions[0].rules[0].when[0] == "amount > 50"
    # allowed when the expert was asked about it
    _, errors = engine.apply_changes(s, [ch("decision", "receipt_check", rule)], {"receipt_needed"})
    assert not errors and s.workflow.decisions[0].rules[0].when[0] == "amount > 80"


def test_bad_expression_refused():
    s = session_with_text()
    _, errors = engine.apply_changes(s, [ch("derived", "x", {"type": "integer", "expression": "__import__('os').system('x')"})], set())
    assert errors and not s.workflow.derived


def test_export_and_generated_tests_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(export, "OUTPUTS_DIR", tmp_path)
    s = engine.Session()
    s.workflow = expense_workflow()
    s.test_runs = [engine.TestRun(round=1, cases=[
        {"name": "ok", "kind": "normal", "record": {"amount": "20", "has_receipt": "no", "category": "meals", "expense_date": "2025-01-01", "submission_date": "2025-01-05"}},
        {"name": "late", "kind": "boundary", "record": {"amount": "20", "has_receipt": "yes", "category": "meals", "expense_date": "2025-01-01", "submission_date": "2025-02-01"}},
    ])]
    testing.approve_round(s)
    assert [t.expected_outcome for t in s.workflow.tests] == ["approve", "reject"]
    files = export.export_all(s)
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

    s = engine.Session()
    engine.handle_expert_message(s, "We check expense reports. We need receipts above 50 EUR.")
    assert s.phase == "best_practices", [i["message"] for i in s.issues]
    assert all(r.certainty == "stated" for d in s.workflow.decisions for r in d.rules)

    engine.start_best_practices(s)
    assert s.question and s.question.kind == "suggestion"
    engine.handle_expert_message(s, "Accept")
    assert any(i.id == "is_duplicate" and i.certainty == "confirmed" and i.source.origin == "best_practice" for i in s.workflow.inputs)
    assert s.phase == "testing"

    testing.run_test_round(s)
    assert s.test_runs and s.test_runs[0].cases
    testing.approve_round(s)
    assert s.phase == "complete" and s.workflow.tests
    kinds = {m.kind for m in s.transcript if m.role == "trace"}
    assert {"thought", "action", "check"} <= kinds
    titles = [m.text for m in s.transcript if m.role == "trace"]
    assert "update rulebook" in titles and "run checks" in titles and "save regression suite" in titles
