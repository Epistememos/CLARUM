"""What the model is shown: the rulebook, the checklist, the recent dialogue and the expert's message."""
from __future__ import annotations

import json

from ..llm.client import LLM
from ..rulebook.ir import Workflow
from . import guard
from .session import Session, blocking_issues
from .traces import trace_call


def make_llm(s: Session) -> LLM:
    return LLM(s.settings, s.ledger)


def ask(s: Session, step: str, **request) -> dict:
    """One request to the model, and its step in the chat (what it thought, what it cost). request: see LLM.call."""
    llm = make_llm(s)
    out = llm.call(**request)
    trace_call(s, llm, step)
    return out


def model_json(wf: Workflow) -> str:
    return wf.model_dump_json(exclude={"tests", "disagreements"}, exclude_defaults=False)


def dialogue(s: Session, n: int = 12) -> str:
    lines = []
    for m in [m for m in s.transcript if m.role != "trace"][-n:]:  # traces are for the expert, not the model
        who = {"expert": "EXPERT", "clarum": "CLARUM", "system": "SYSTEM"}[m.role]
        if m.author and len(s.people) > 1:
            who += f" ({s.name_of(m.author)})"
        lines.append(f"[turn {m.turn}] {who}: {m.text}")
    return "\n".join(lines)


def interviewer_message(s: Session, expert_text: str, note: str = "") -> str:
    # enough to act on; the request grows with every one
    issues = blocking_issues(s)[:10]
    warn = [i for i in s.issues if i["severity"] == "warning"][:5]

    def fmt(i):
        ex = f" | example case: {json.dumps(i['example'])}" if i.get("example") else ""
        return f"- [{i['code']}] {i['message']} (ids: {', '.join(i['element_ids'])}){ex}"

    parts = [
        f"<phase>{s.phase}</phase>\n<turn>{s.turn}</turn>",
        f"<workflow_model>\n{model_json(s.workflow)}\n</workflow_model>",
        "<checklist>\nBLOCKING ({}):\n{}\nWARNINGS:\n{}\n</checklist>".format(
            len(blocking_issues(s)), "\n".join(map(fmt, issues)) or "none", "\n".join(map(fmt, warn)) or "none"),
    ]
    if s.workflow.rejected:
        parts.append("<rejected_by_expert>\n" + "\n".join(f"- {r.summary}: {r.reason}" for r in s.workflow.rejected) + "\n</rejected_by_expert>")
    if len(s.people) > 1:
        speaker = s.name_of(s.speaker)
        parts.append("<experts>\nSeveral experts work on this rulebook:\n"
                     + "\n".join(f"- {p.name}" + (f": knows {p.area}" if p.area else "") for p in s.people) + f"""
{speaker} is speaking now.
- When {speaker} contradicts something another expert settled, send the change they ask for as usual, and all of it: every rule
  condition, value and definition it touches, so that the rulebook agrees with itself if it is accepted. Put those ids in as
  usual; code holds the change and shows it to the other expert, who accepts or refuses it with a button.
- So never ask anyone whether they agree with it, and do not say the change is made: say it is waiting for the other expert.
- Your question is for {speaker}: ask about another open point, or nothing (empty text) if there is none.
- When a change was accepted, bring everything that still says otherwise in line with it.
</experts>""")
    parts.append(f"<recent_dialogue>\n{dialogue(s)}\n</recent_dialogue>")
    if s.last_errors:
        parts.append("<rejected_changes_from_your_last_turn>\n" + "\n".join(s.last_errors) + "\n</rejected_changes_from_your_last_turn>")
    if s.question:
        parts.append(f"<question_just_answered targets=\"{','.join(s.question.targets)}\">\n{s.question.text}\n</question_just_answered>")
    if note:
        parts.append(f"<note_from_system>\n{note}\n</note_from_system>")
    parts.append(guard.wrap_expert(expert_text) if expert_text else "<expert_message/>")
    return "\n\n".join(parts)
