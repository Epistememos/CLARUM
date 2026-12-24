"""Message and report templates: drafted by the model, saved by the expert, filled later by code."""
from __future__ import annotations

import json
import re

from ..llm import prompts
from ..rulebook import messages, reports
from ..rulebook.ir import MessageTemplate, ReportTemplate
from .changes import apply_changes
from .context import dialogue, make_llm, model_json
from .session import ChangeLog, Session, refresh_analysis
from .traces import trace_call


def draft_messages(s: Session) -> None:
    """One model call drafts a template per final result; nothing enters the rulebook until the expert saves it."""
    wf = s.workflow
    finals = set(wf.final_outcomes())
    if not finals:
        return
    llm = make_llm(s)
    names = sorted(messages.known_names(wf) - messages.SPECIAL)
    user = (f"<workflow_model>\n{model_json(wf)}\n</workflow_model>\n<placeholders>{', '.join(names)}</placeholders>\n"
            f"<final_results>{', '.join(sorted(finals))}</final_results>\n<recent_dialogue>\n{dialogue(s)}\n</recent_dialogue>")
    out = llm.call(purpose="messages", system=prompts.MESSAGES_SYSTEM, user=user, schema=prompts.MESSAGES_SCHEMA)
    trace_call(s, llm, "draft messages")
    for m in out.get("messages", []):
        if m.get("outcome") in finals:
            s.message_drafts[m["outcome"]] = {k: m.get(k, "") for k in ("to", "subject", "body", "why")}
    s.trace("action", "draft messages", [f"{len(s.message_drafts)} draft(s) to review: " + ", ".join(sorted(s.message_drafts))])


def save_message(s: Session, outcome_id: str, to: str, subject: str, body: str) -> list[str]:
    """The expert saves (or, with an empty body, removes) the message for one result. Returns refusals."""
    o = next((x for x in s.workflow.outcomes if x.id == outcome_id), None)
    if o is None:
        return [f"no result named {outcome_id}"]
    msg = MessageTemplate(to=to.strip(), subject=subject.strip(), body=body.strip()) if body.strip() else None
    if msg is not None:
        bad = messages.unknown_placeholders(s.workflow, msg)
        if bad:
            return [f"unknown placeholder(s): {', '.join('{' + b + '}' for b in bad)}"]
    data = {**o.model_dump(exclude={"id"}), "message": msg.model_dump() if msg else None}
    change = {"op": "upsert", "kind": "outcome", "id": outcome_id, "data_json": json.dumps(data),
              "reason": "message saved by the expert" if msg else "message removed by the expert"}
    _, errors = apply_changes(s, [change], {outcome_id}, by="expert", mode="expert_edit")
    if not errors:
        s.message_drafts.pop(outcome_id, None)
        refresh_analysis(s)
    return errors


def draft_reports(s: Session) -> None:
    """One model call drafts the reports this workflow produces, if any; nothing is used until the expert saves it."""
    wf = s.workflow
    if not wf.decisions:
        return
    llm = make_llm(s)
    names = sorted(messages.known_names(wf) - messages.SPECIAL)
    user = (f"<workflow_model>\n{model_json(wf)}\n</workflow_model>\n<values>{', '.join(names)}</values>\n"
            f"<results>{', '.join(sorted({o.id for o in wf.outcomes}))}</results>\n"
            f"<recent_dialogue>\n{dialogue(s, 30)}\n</recent_dialogue>")
    out = llm.call(purpose="reports", system=prompts.REPORTS_SYSTEM, user=user, schema=prompts.REPORTS_SCHEMA)
    trace_call(s, llm, "draft reports")
    for r in out.get("reports", []):
        rid = re.sub(r"[^a-z0-9_]", "_", str(r.get("id", "")).lower()).strip("_")
        if rid:
            s.report_drafts[rid] = {k: r.get(k) for k in ("title", "scope", "outcomes", "audience", "body", "why")}
    s.trace("action", "draft reports", [f"{len(s.report_drafts)} draft(s) to review: " + ", ".join(sorted(s.report_drafts))]
            if s.report_drafts else ["the workflow does not seem to produce reports"])


def save_report(s: Session, report_id: str, title: str, scope: str, outcomes: list[str], audience: str, body: str) -> list[str]:
    """The expert saves (or, with an empty body, removes) one report template. Returns refusals."""
    wf = s.workflow
    rid = re.sub(r"[^a-z0-9_]", "_", report_id.lower()).strip("_")
    if not rid:
        return ["the report needs a name"]
    old = next((r for r in wf.reports if r.id == rid), None)
    new = None
    if body.strip():
        known = {o.id for o in wf.outcomes}
        if bad := [o for o in outcomes if o not in known]:
            return [f"unknown result(s): {', '.join(bad)}"]
        new = ReportTemplate(id=rid, title=title.strip(), scope="case" if scope == "case" else "run",
                             outcomes=outcomes if scope == "case" else [], audience=audience.strip(), body=body.strip())
        if bad := reports.unknown_placeholders(wf, new):
            return [f"unknown placeholder(s): {', '.join(bad)}"]
    if old is None and new is None:
        return []
    wf.reports = [r for r in wf.reports if r.id != rid] + ([new] if new else [])
    s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op="upsert" if new else "delete", kind="report", id=rid,
                                 reason="report saved by the expert" if new else "report removed by the expert", by="expert", who=s.speaker,
                                 before=old.model_dump() if old else None, after=new.model_dump() if new else None))
    wf.version += 1
    s.report_drafts.pop(rid, None)
    refresh_analysis(s)
    return []
