"""One turn of the interviewer: the model answers, code applies what the guardrails accept, the next question follows."""
from __future__ import annotations

from ..llm import prompts
from .changes import apply_changes
from .context import interviewer_message, make_llm
from .session import Question, Session, blocking_issues, refresh_analysis
from .traces import trace_call, trace_changes, trace_checks


def interviewer_turn(s: Session, expert_text: str, note: str = "") -> None:
    llm = make_llm(s)
    system = prompts.interviewer_system(s.settings.user_mode, s.settings.domain)
    targets = set(s.question.targets) if s.question else set()
    n0, v0 = len(s.changelog), s.workflow.version
    out = llm.call(purpose="interview", system=system, user=interviewer_message(s, expert_text, note), schema=prompts.TURN_SCHEMA)
    trace_call(s, llm, "thinking")
    _, errors = apply_changes(s, out.get("changes", []), targets)

    if errors:  # one repair attempt: the model sees exactly why its changes were refused
        s.trace("error", f"guardrails refused {len(errors)} change" + ("s" if len(errors) > 1 else ""), errors[:3])
        refresh_analysis(s)
        s.last_errors = errors
        repair_note = ("Some of your changes were rejected (see rejected_changes_from_your_last_turn). Re-send corrected "
                       "versions of ONLY those changes, keep message_to_expert empty, and re-send your question.")
        out2 = llm.call(purpose="repair", system=system, user=interviewer_message(s, expert_text, repair_note), schema=prompts.TURN_SCHEMA)
        trace_call(s, llm, "repair refused changes")
        _, errors = apply_changes(s, out2.get("changes", []), targets)
        if errors:
            s.trace("error", f"still refused: {len(errors)}", errors[:3])
        if out2.get("question", {}).get("text"):
            out["question"], out["phase_signal"] = out2["question"], out2.get("phase_signal", "continue")
    s.last_errors = errors

    trace_changes(s, n0, v0)
    refresh_analysis(s)
    trace_checks(s)
    s.say(out.get("message_to_expert", ""))
    q = out.get("question") or {}
    if q.get("text"):
        s.question = Question(text=q["text"], why=q.get("why", ""), options=q.get("options", []), targets=q.get("targets", []))
        s.say(q["text"])
    else:
        s.question = None

    if s.phase in ("intake", "clarify"):
        s.phase = "clarify"
        if not blocking_issues(s) and (out.get("phase_signal") == "core_complete" or s.question is None):
            s.question = None
            s.phase = "best_practices"
            s.say("The core rulebook is complete: no gaps, overlaps or unconfirmed rules remain. "
                  "Next step: I can look for general best practices you did not mention (web search).", "system")
