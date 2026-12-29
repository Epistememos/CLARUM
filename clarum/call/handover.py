"""The expert's own words go through the interview, which builds the rulebook under its usual guardrails: after the call, or part
by part while it goes on."""
from __future__ import annotations

from ..interview import CallRef, Session
from ..interview.context import make_llm
from ..interview.guard import mask_pii
from ..interview.interviewer import interviewer_turn
from ..interview.phases import move
from ..interview.session import Message
from . import coach
from .board import Call, Line, clock, save, words

PART = 1200  # words of the expert per step: a long call in one step would not fit in one answer

NOTE = """\
This is part {k} of a live call, written down by speech recognition: expect misheard words. <expert_message> holds only what
the expert said; quotes must come from it word for word. The conversation below adds the interviewer's questions, to
understand short answers ("yes", "500"). What only the interviewer said is not stated by the expert: if the expert agreed to it,
mark it "inferred" and it will be confirmed later.
When something sounds misheard (a strange name, a number that does not fit), mark it "inferred" and ask.
When the expert corrects or contradicts something from an earlier part, what they say now counts: change the element, and quote these
new words as its source.
{last}{before}
<conversation>
{talk}
</conversation>"""


def parts(call: Call, taken: int = 0) -> list[list[Line]]:
    """What is not in the rulebook yet, in steps. Cut by line number, which is what `taken` counts, then put in the order it was said."""
    out, size = [[]], 0
    for line in (x for x in call.lines if x.n >= taken and x.text.strip()):
        if size >= PART and line.who == "you":  # cut before a question, never between a question and its answer
            out.append([])
            size = 0
        out[-1].append(line)
        size += len(words(line.text)) if line.who != "you" else 0
    return [sorted(p, key=lambda x: (x.t, x.n)) for p in out if any(x.who != "you" for x in p)]


def bill(s: Session, call: Call) -> None:
    """Count what the call cost in its workflow, each request once."""
    ref = s.calls.setdefault(call.id, CallRef())
    s.ledger.calls += call.ledger.calls[ref.billed:]
    ref.billed = len(call.ledger.calls)


def build(s: Session, call: Call, ended: bool = True) -> list[str]:
    """Build the rulebook from what is new in the call since the last time. Returns why not, if it cannot.
    ended=False: the call goes on, and this is a copy of what was said so far."""
    if any(x.who == "room" for x in call.lines):
        coach.tell_apart(call, make_llm(s))
        if ended:
            save(call)
    ref = s.calls.get(call.id, CallRef())
    todo = parts(call, ref.taken)
    if not todo and ref.built and ended:  # all of it was processed during the call
        ref.done = True
        return []
    if not todo:
        return ["the transcript has nothing said by the expert"]
    bill(s, call)
    ref, me = s.calls[call.id], s.speaker
    if not ref.built:
        s.say(f"From the live call with {call.expert} ({clock(call.seconds)}): what they said, then the rulebook built from it.", "system")
    s.speaker = (call.expert_id or call.expert) if s.people else ""  # nobody could settle a disagreement on an open workflow
    try:
        for part in todo:
            last = part is todo[-1]
            _step(s, call, part, s.calls[call.id].built + 1, last, ended)
            ref = s.calls[call.id]  # a failed step puts copies back
            ref.built, ref.taken = ref.built + 1, max(x.n for x in part) + 1
    finally:
        s.speaker = me
    ref.done = ended
    return []


def _step(s: Session, call: Call, part: list[Line], k: int, last: bool, ended: bool) -> None:
    mask = mask_pii if s.settings.mask_pii else str
    said = mask("\n".join(x.text for x in part if x.who != "you"))
    order = ("This was the end of the call: ask the most important open question." if last and ended else
             "The call goes on in the next part: keep phase_signal at \"continue\"." + (" Ask the most important open question." if last else ""))
    first = min(x.n for x in part)
    earlier = [x for x in call.said() if x.n < first][-4:]
    before = f"\n<said_just_before>\n{mask(coach.written(earlier, mask=False))}\n</said_just_before>" if earlier else ""
    was = s.model_copy(deep=True)
    s.turn += 1
    move(s, "reopened")
    s.question = None
    s.transcript.append(Message(role="expert", text=said, turn=s.turn, author=s.speaker))
    try:
        interviewer_turn(s, said, NOTE.format(k=k, last=order, before=before, talk=mask(coach.written(part, mask=False))))
    except Exception:  # as if this part had not been tried, except for what it cost
        for field in Session.model_fields:
            if field != "ledger":
                setattr(s, field, getattr(was, field))
        raise
    if not last and s.question:  # the question is for when the expert is heard to the end
        if s.transcript[-1].text == s.question.text.strip():
            s.transcript.pop()
        s.question = None
    if not (last and ended) and s.phase != "clarify":  # nothing is open for the moment, but the expert has not finished
        move(s, "reopened")
        if s.transcript[-1].role == "system":
            s.transcript.pop()
