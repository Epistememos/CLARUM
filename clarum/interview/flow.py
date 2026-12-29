"""Where everything the expert types or clicks goes: the interview, a suggestion, or a test under review."""
from __future__ import annotations

from . import guard
from .interviewer import interviewer_turn
from .phases import move
from .rounds import answer_review, ask_next_review
from .session import Message, Session
from .suggestions import answer_suggestion, next_suggestion


def handle_expert_message(s: Session, text: str) -> None:
    """Main entry point for anything the expert types or clicks."""
    if s.settings.mask_pii:
        text = guard.mask_pii(text)
    s.turn += 1
    if s.title == "New workflow" and s.phase == "intake":
        s.title = text.strip().split("\n")[0][:60]
    s.transcript.append(Message(role="expert", text=text, turn=s.turn, author=s.speaker))

    if s.phase == "complete":
        move(s, "reopened")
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
            next_suggestion(s)
        elif s.question is None and s.phase == "test_review":
            ask_next_review(s)
