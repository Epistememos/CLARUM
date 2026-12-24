"""Message templates: drafted by the model, saved by the expert, filled by code."""
from clarum import interview
from clarum.llm.client import LLM
from clarum.rulebook import analysis, compiler, messages
from clarum.rulebook.ir import MessageTemplate

from fixtures.sample_workflow import expense_workflow

LATE = {"amount": "500", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-05-01"}


def session():
    s = interview.Session()
    s.workflow = expense_workflow()
    return s


def test_template_is_filled_by_code():
    wf = expense_workflow()
    result = compiler.load(compiler.compile_workflow(wf)).run(LATE)
    t = MessageTemplate(to="the employee", subject="Your {amount} expense: {outcome}",
                        body="Submitted {days_late} days after the expense. Why: {reasons}.")
    m = messages.render(t, result)
    assert m["subject"] == "Your 500 expense: reject"
    assert "61 days" in m["body"] and "Late submissions are rejected" in m["body"]


def test_expert_saves_a_message_and_it_is_used():
    s = session()
    errors = interview.save_message(s, "reject", "the employee", "Expense rejected", "Rejected because: {reasons}")
    assert not errors
    o = next(o for o in s.workflow.outcomes if o.id == "reject")
    assert o.message.subject == "Expense rejected" and o.certainty == "confirmed"
    assert s.changelog[-1].by == "expert"
    result = compiler.load(compiler.compile_workflow(s.workflow)).run(LATE)
    assert messages.for_result(s.workflow, result)["body"] == "Rejected because: Late submissions are rejected"

    assert not interview.save_message(s, "reject", "", "", "")  # an empty body removes it
    assert next(o for o in s.workflow.outcomes if o.id == "reject").message is None


def test_unknown_placeholder_is_refused_and_flagged():
    s = session()
    errors = interview.save_message(s, "reject", "{employee_email}", "x", "Dear {name}")
    assert errors and "{employee_email}" in errors[0] and "{name}" in errors[0]
    wf = expense_workflow()
    wf.outcomes[0].message = MessageTemplate(body="{nope}")
    assert any(i.code == "bad_placeholder" for i in analysis.analyze(wf)[0])


def test_drafts_stay_out_of_the_rulebook_until_saved(monkeypatch):
    s = session()
    reply = {"messages": [
        {"outcome": "reject", "to": "the employee", "subject": "Rejected", "body": "Because {reasons}", "why": "they must know"},
        {"outcome": "not_a_result", "to": "x", "subject": "x", "body": "x", "why": "x"},
    ]}
    monkeypatch.setattr(LLM, "__init__", lambda self, settings, ledger: None)
    monkeypatch.setattr(LLM, "call", lambda self, **kw: reply)
    v0 = s.workflow.version
    interview.draft_messages(s)
    assert set(s.message_drafts) == {"reject"}
    assert s.workflow.version == v0 and all(o.message is None for o in s.workflow.outcomes)
