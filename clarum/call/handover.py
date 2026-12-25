"""After the call: the expert's own words go through the interview, which builds the rulebook under its usual guardrails."""
from __future__ import annotations

from ..interview import CallRef, Session
from ..interview.context import make_llm
from ..interview.guard import mask_pii
from ..interview.interviewer import interviewer_turn
from ..interview.session import Message
from . import coach
from .board import Call, Line, clock, save, words

PART = 1200  # words of the expert per step: a long call in one step would not fit in one answer

NOTE = """\
This is part {k} of {n} of a live call, written down by speech recognition: expect misheard words. <expert_message> holds only what
the expert said; quotes must come from it word for word. The conversation below adds the interviewer's questions, to
understand short answers ("yes", "500"). What only the interviewer said is not stated by the expert: if the expert agreed to it,
mark it "inferred" and it will be confirmed later.
When something sounds misheard (a strange name, a number that does not fit), mark it "inferred" and ask.
{last}
<conversation>
{talk}
</conversation>"""


def parts(call: Call) -> list[list[Line]]:
    out, size = [[]], 0
    for line in call.said():
        if size >= PART and line.who == "you":  # cut before a question, never between a question and its answer
            out.append([])
            size = 0
        out[-1].append(line)
        size += len(words(line.text)) if line.who != "you" else 0
    return [p for p in out if any(x.who != "you" for x in p)]


def bill(s: Session, call: Call) -> None:
    """Count what the call cost in its workflow, each request once."""
    ref = s.calls.setdefault(call.id, CallRef())
    s.ledger.calls += call.ledger.calls[ref.billed:]
    ref.billed = len(call.ledger.calls)


def build(s: Session, call: Call) -> list[str]:
    """Build the rulebook from the call, or carry on where an earlier try stopped. Returns why not, if it cannot."""
    if any(x.who == "room" for x in call.lines):
        coach.tell_apart(call, make_llm(s))
        save(call)
    todo = parts(call)
    if not todo:
        return ["the transcript has nothing said by the expert"]
    bill(s, call)
    ref, me = s.calls[call.id], s.speaker
    if not ref.built:
        s.say(f"From the live call with {call.expert} ({clock(call.seconds)}): what they said, then the rulebook built from it.", "system")
    s.speaker = (call.expert_id or call.expert) if s.people else ""  # nobody could settle a disagreement on an open workflow
    try:
        for k in range(ref.built, len(todo)):
            _step(s, todo[k], k + 1, len(todo))
            ref.built = k + 1
    finally:
        s.speaker = me
    ref.done = True
    return []


def _step(s: Session, part: list[Line], k: int, n: int) -> None:
    mask = mask_pii if s.settings.mask_pii else str
    said = mask("\n".join(x.text for x in part if x.who != "you"))
    last = ("This was the end of the call: ask the most important open question." if k == n else
            "The call goes on in the next part: keep phase_signal at \"continue\".")
    before = s.model_copy(deep=True)
    s.turn += 1
    s.phase, s.question = "clarify", None
    s.transcript.append(Message(role="expert", text=said, turn=s.turn, author=s.speaker))
    try:
        interviewer_turn(s, said, NOTE.format(k=k, n=n, last=last, talk=mask(coach.written(part, mask=False))))
    except Exception:  # as if this part had not been tried, except for what it cost
        for field in Session.model_fields:
            if field != "ledger":
                setattr(s, field, getattr(before, field))
        raise
    if k < n:  # the question is for the end of the call
        if s.question and s.transcript[-1].text == s.question.text.strip():
            s.transcript.pop()
        s.question = None
