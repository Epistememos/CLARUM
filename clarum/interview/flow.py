"""Where everything the expert types or clicks goes: the interview, a suggestion, or a test under review."""
from __future__ import annotations

from . import guard
from .interviewer import interviewer_turn
from .rounds import answer_review, ask_next_review
from .session import Message, Session
from .suggestions import after_suggestions, answer_suggestion, ask_suggestion


def handle_expert_message(s: Session, text: str) -> None:
    """Main entry point for anything the expert types or clicks."""
    if s.settings.mask_pii:
        text = guard.mask_pii(text)
    s.turn += 1
    if s.title == "New workflow" and s.phase == "intake":
        s.title = text.strip().split("\n")[0][:60]
    s.transcript.append(Message(role="expert", text=text, turn=s.turn, author=s.speaker))

    if s.phase == "complete":
        s.phase = "clarify"
        s.say("Reopening the workflow: the next approved version will replace the current one.", "system")

    q = s.question
    if q and q.kind == "suggestion":
        answer_suggestion(s, text)
    elif q and q.kind == "test_review":
        answer_review(s, text)
    else:
        interviewer_turn(s, text)
        # a clarification inside a queue is answered: resume the queue
        if s.question is None and s.phase == "best_practices" and s.suggestions:
            if s.suggestion_index < len(s.suggestions):
                ask_suggestion(s)
            else:
                after_suggestions(s)
        elif s.question is None and s.phase == "test_review":
            ask_next_review(s)


def skip_phase(s: Session) -> None:
    """Manual override from the UI (the expert decides to move on)."""
    order = ["intake", "clarify", "best_practices", "testing", "test_review", "complete"]
    if s.phase in ("intake", "clarify"):
        s.phase = "best_practices"
    elif s.phase == "best_practices":
        s.phase = "testing"
    elif s.phase in ("testing", "test_review"):
        s.phase = order[min(order.index(s.phase) + 1, len(order) - 1)]
    s.question = None
    s.say(f"Moved to phase '{s.phase}' at the expert's request.", "system")
