"""What the model is shown: the rulebook, the checklist, the recent dialogue and the expert's message."""
from __future__ import annotations

import json

from ..llm.client import LLM
from ..rulebook.ir import Workflow
from . import guard
from .session import Session, blocking_issues


def make_llm(s: Session) -> LLM:
    return LLM(s.settings, s.ledger)


def model_json(wf: Workflow) -> str:
    return wf.model_dump_json(exclude={"tests"}, exclude_defaults=False)


def dialogue(s: Session, n: int = 12) -> str:
    lines = []
    for m in [m for m in s.transcript if m.role != "trace"][-n:]:  # traces are for the expert, not the model
        who = {"expert": "EXPERT", "clarum": "CLARUM", "system": "SYSTEM"}[m.role]
        lines.append(f"[turn {m.turn}] {who}: {m.text}")
    return "\n".join(lines)


def interviewer_message(s: Session, expert_text: str, note: str = "") -> str:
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
    parts.append(f"<recent_dialogue>\n{dialogue(s)}\n</recent_dialogue>")
    if s.last_errors:
        parts.append("<rejected_changes_from_your_last_turn>\n" + "\n".join(s.last_errors) + "\n</rejected_changes_from_your_last_turn>")
    if s.question:
        parts.append(f"<question_just_answered targets=\"{','.join(s.question.targets)}\">\n{s.question.text}\n</question_just_answered>")
    if note:
        parts.append(f"<note_from_system>\n{note}\n</note_from_system>")
    parts.append(guard.wrap_expert(expert_text) if expert_text else "<expert_message/>")
    return "\n\n".join(parts)
