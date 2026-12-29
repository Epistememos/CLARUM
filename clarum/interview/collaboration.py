"""Several experts on one workflow: who they are, passing a question on, and settling what they disagree about.

A change to something another expert stated or confirmed is held (changes.py) until that expert, or the owner of the
workflow, decides. Until then the current rule stands and the checklist blocks.
"""
from __future__ import annotations

from ..rulebook.ir import Disagreement
from .changes import apply_changes
from .guardrails import AGREED
from .session import Expert, Session, refresh_analysis

_TRACE = {"certainty", "source", "derived_from", "id"}  # not what a rule says, only where it comes from


# ---- people -------------------------------------------------------------------------------------

def add_expert(s: Session, expert: Expert, by: Expert) -> None:
    """The first person to share a workflow that has no owner becomes its owner."""
    if not s.owner:
        s.owner = by.id
    known = {p.id for p in s.people}
    for p in (by, expert):
        if p.id not in known:
            s.people.append(p)
            known.add(p.id)
    s.say(f"{by.name} added {expert.name}" + (f" ({expert.area})" if expert.area else "") + " to this workflow.", "system")


def remove_expert(s: Session, expert_id: str) -> None:
    """What they said stays in the rulebook, under their name."""
    if expert_id == s.owner:
        return
    name = s.name_of(expert_id)
    s.people = [p for p in s.people if p.id != expert_id]
    if s.question and s.question.asked_to == expert_id:
        s.question.asked_to = ""
    s.say(f"{name} is no longer on this workflow.", "system")


def pass_question(s: Session, to: str) -> None:
    if s.question:
        s.question.asked_to = to
        s.say(f"{s.name_of(s.speaker)} passed this question to {s.name_of(to)}.", "system")


# ---- disagreements --------------------------------------------------------------------------------

def deciders(s: Session, d: Disagreement) -> set[str]:
    """The experts whose rule it is and the owner. Nobody left among them: anyone on the workflow."""
    here = {p.id for p in s.people}
    return (set(d.against) | {s.owner}) & here or here or set(d.against)


def waiting_for(s: Session) -> set[str]:
    """Who has something to do here that nobody else is asked to do."""
    out = {x for d in s.workflow.disagreements for x in deciders(s, d)}
    if s.question and s.question.asked_to:
        out.add(s.question.asked_to)
    return out


def _find(s: Session, disagreement_id: str) -> Disagreement | None:
    return next((d for d in s.workflow.disagreements if d.id == disagreement_id), None)


def _close(s: Session, d: Disagreement, outcome: str) -> None:
    s.workflow.disagreements = [x for x in s.workflow.disagreements if x.id != d.id]
    refresh_analysis(s)
    s.say(outcome, "system")


def settle(s: Session, disagreement_id: str, accept: bool) -> None:
    """The speaker decides. Accepting applies exactly the change that was shown, or nothing if the rule moved since."""
    d = _find(s, disagreement_id)
    if d is None or s.speaker not in deciders(s, d):
        return
    who, other, what = s.name_of(s.speaker), s.name_of(d.by), ", ".join(f"`{i}`" for i in d.contested)
    if not accept:
        return _close(s, d, f"{who} kept {what} as it is; {other}'s change is dropped.")
    now = next((e for e in s.workflow.collection(d.kind) if e.id == d.element), None)
    if now is None or now.model_dump() != d.before:
        return _close(s, d, f"{what} changed since {other} asked, so nothing was applied. {other} can say it again.")
    _, errors = apply_changes(s, [d.change], {d.element, *d.contested}, AGREED)
    _close(s, d, f"{other}'s change to {what} could not be applied: {'; '.join(errors)}" if errors else
           f"{who} accepted {other}'s change to {what}. Send any message and I will check that the rest of the rulebook agrees with it.")


def withdraw(s: Session, disagreement_id: str) -> None:
    d = _find(s, disagreement_id)
    if d is not None and d.by == s.speaker:
        _close(s, d, f"{s.name_of(d.by)} withdrew the change to `{d.element}`.")


def differences(before: dict, after: dict | None) -> list[str]:
    """What a change does, one line per thing it changes, in words the experts can compare."""
    if after is None:
        return [f"{before['id']}: removed"]

    def text(v) -> str:
        if isinstance(v, list):
            return " and ".join(map(str, v)) or "always"
        return str(v) if v not in ("", None) else "nothing"

    out = [f"{k.replace('_', ' ')}: {text(before.get(k))} → {text(after[k])}" for k in after
           if k not in _TRACE | {"rules"} and before.get(k) != after[k]]
    old, new = {r["id"]: r for r in before.get("rules", [])}, {r["id"]: r for r in after.get("rules", [])}
    out += [f"{i}: removed" for i in old if i not in new] + [f"{i}: added" for i in new if i not in old]
    for i in (i for i in new if i in old):
        out += [f"{i}, {line}" for line in differences(old[i], new[i])]
    if [i for i in old if i in new] != [i for i in new if i in old]:
        out.append("order: " + ", ".join(old) + " → " + ", ".join(new))
    return out
