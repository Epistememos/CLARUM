"""One turn of the interviewer: the model answers, code applies what the guardrails accept, the next question follows."""
from __future__ import annotations

from ..llm import prompts
from .changes import apply_changes
from .context import ask, interviewer_message
from .phases import move
from .session import Question, Session, blocking_issues, refresh_analysis
from .traces import trace_changes, trace_checks


def interviewer_turn(s: Session, expert_text: str, note: str = "") -> None:
    system = prompts.interviewer_system(s.settings.user_mode, s.settings.domain)
    # only these may be confirmed by this answer
    targets = set(s.question.targets) if s.question else set()
    n0, v0 = len(s.changelog), s.workflow.version
    out = ask(s, "thinking", purpose="interview", system=system, user=interviewer_message(s, expert_text, note), schema=prompts.TURN_SCHEMA)
    _, errors = apply_changes(s, out.get("changes", []), targets)

    if errors:  # one repair attempt: the model sees exactly why its changes were refused
        s.trace("error", f"guardrails refused {len(errors)} change" + ("s" if len(errors) > 1 else ""), errors[:3])
        refresh_analysis(s)
        s.last_errors = errors
        repair_note = ("Some of your changes were rejected (see rejected_changes_from_your_last_turn). Re-send corrected "
                       "versions of ONLY those changes, keep message_to_expert empty, and re-send your question.")
        out2 = ask(s, "repair refused changes", purpose="repair", system=system, user=interviewer_message(s, expert_text, repair_note), schema=prompts.TURN_SCHEMA)
        _, errors = apply_changes(s, out2.get("changes", []), targets)
        if errors:
            s.trace("error", f"still refused: {len(errors)}", errors[:3])
        if out2.get("question", {}).get("text"):
            out["question"], out["phase_signal"] = out2["question"], out2.get("phase_signal", "continue")
    s.last_errors = errors

    # both attempts together, as one step in the chat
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

    move(s, "expert_spoke")
    nothing_left = out.get("phase_signal") == "core_complete" or s.question is None
    if nothing_left and not blocking_issues(s) and move(s, "core_complete"):  # the model alone cannot end it
        s.question = None
        s.say("The core rulebook is complete: no gaps, overlaps or unconfirmed rules remain. "
              "Next step: I can look for general best practices you did not mention (web search).", "system")
