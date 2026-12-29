"""How an interview moves from one phase to the next. Only this module changes a session's phase.

  intake -> clarify -> best_practices -> testing -> test_review -> complete

The other modules say what happened (`move(s, "core_complete")`); the table says where that leads.
"""
from __future__ import annotations

from typing import Literal

from .session import Phase, Session

INTERVIEWING = ("intake", "clarify", "best_practices")  # the rulebook is still being written

Event = Literal["expert_spoke", "core_complete", "practices_done", "cases_to_review", "cases_agreed", "approved", "reopened"]

# what happened -> (the phases where it counts, None: all of them; the phase it leads to)
MOVES: dict[Event, tuple[tuple[Phase, ...] | None, Phase]] = {
    "expert_spoke": (("intake",), "clarify"),
    "core_complete": (("intake", "clarify"), "best_practices"),
    "practices_done": (None, "testing"),
    "cases_to_review": (None, "test_review"),
    "cases_agreed": (None, "testing"),
    "approved": (None, "complete"),
    "reopened": (None, "clarify"),
}
SKIP: dict[Phase, Phase] = {"intake": "best_practices", "clarify": "best_practices", "best_practices": "testing",
                            "testing": "complete", "test_review": "complete", "complete": "complete"}


def move(s: Session, event: Event) -> bool:
    """False when the event does not count in this phase: nothing changes then."""
    where, to = MOVES[event]
    if where is not None and s.phase not in where:
        return False
    s.phase = to
    return True


def skip_phase(s: Session) -> None:
    """The expert decides to move on, whatever is still open."""
    s.phase, s.question = SKIP[s.phase], None
    s.say(f"Moved to phase '{s.phase}' at the expert's request.", "system")
