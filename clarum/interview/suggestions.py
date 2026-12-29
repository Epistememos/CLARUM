"""Best practices the expert did not mention: found by the model, accepted or rejected by the expert one by one."""
from __future__ import annotations

import json

from pydantic import ValidationError

from ..llm import prompts
from ..rulebook.ir import Rejection
from .changes import apply_changes
from .context import ask, model_json
from .guardrails import SUGGESTION
from .interviewer import interviewer_turn
from .phases import move
from .session import Question, Session, Suggestion, blocking_issues, refresh_analysis
from .traces import trace_changes, trace_checks


def start_best_practices(s: Session) -> None:
    rejected = "\n".join(f"- {r.summary}" for r in s.workflow.rejected) or "none"
    user = f"<workflow_model>\n{model_json(s.workflow)}\n</workflow_model>\n<rejected_by_expert>\n{rejected}\n</rejected_by_expert>"
    out = ask(s, "search best practices", purpose="best_practices",
              system=prompts.best_practice_system(s.settings.domain, s.settings.max_suggestions), user=user, web_search=s.settings.web_search)
    s.suggestions = []
    for sg in out.get("suggestions", [])[: s.settings.max_suggestions]:
        try:
            s.suggestions.append(Suggestion(**{k: sg.get(k, "") for k in ("title", "rationale", "url", "question")}, changes=sg.get("changes", [])))
        except ValidationError:
            continue
    s.suggestion_index = 0
    s.trace("action", "collect suggestions", [f"{len(s.suggestions)} practice(s) not in your rulebook"]
            + [f"· {x.title}" for x in s.suggestions[:5]])
    if not s.suggestions:
        s.say("I found no relevant best practice missing from your workflow.", "system")
        after_suggestions(s)
        return
    s.say(f"I found {len(s.suggestions)} practice(s) you did not mention. I will ask about each one; nothing is added unless you accept it.", "system")
    ask_suggestion(s)


def ask_suggestion(s: Session) -> None:
    sg = s.suggestions[s.suggestion_index]
    ids = [c.get("id", "") for c in sg.changes]
    src = f" (source: {sg.url})" if sg.url else ""
    text = f"Best practice {s.suggestion_index + 1}/{len(s.suggestions)}: *{sg.title}*. {sg.rationale}{src}\n\n{sg.question}"
    have = {i.id for i in s.workflow.inputs}
    new_cols = [c.get("id", "") for c in sg.changes if c.get("kind") == "input" and c.get("id") not in have]
    if new_cols:  # column lock: accepting this confirms the exact names, so show them
        text += ("\n\nYour data would need " + ("a new column" if len(new_cols) == 1 else "new columns") + ": "
                 + ", ".join(f"`{c}`" for c in new_cols) + ".")
    s.question = Question(text=text, options=["Accept", "Reject", "Not applicable here"], targets=ids, kind="suggestion", ref=str(s.suggestion_index))
    s.say(text)


def _reject(s: Session, sg: Suggestion, reason: str) -> None:
    sg.status = "rejected"
    s.workflow.rejected.append(Rejection(summary=sg.title, reason=reason, turn=s.turn))


def _accept(s: Session, sg: Suggestion) -> None:
    for c in sg.changes:  # say where it comes from, whatever the model wrote
        try:
            d = json.loads(c.get("data_json") or "{}")
            d.setdefault("source", {})
            d["source"].update({"origin": "best_practice", "url": d["source"].get("url") or sg.url, "quote": sg.title, "turn": s.turn})
            c["data_json"] = json.dumps(d)
        except (json.JSONDecodeError, AttributeError):
            pass
    n0, v0 = len(s.changelog), s.workflow.version
    _, errors = apply_changes(s, sg.changes, {c.get("id", "") for c in sg.changes}, SUGGESTION)
    sg.status = "accepted"
    trace_changes(s, n0, v0)
    refresh_analysis(s)
    trace_checks(s)
    s.say(f"Added: {sg.title}." + (f" Some parts could not be applied: {'; '.join(errors)}" if errors else ""), "system")


def _discuss(s: Session, sg: Suggestion, text: str) -> bool:
    """The expert answered in their own words. False while the model still has to ask what they mean."""
    if sg.discussed_from is None:
        sg.discussed_from = s.workflow.version
    note = (f"The expert is answering best-practice suggestion '{sg.title}' ({sg.rationale}, source {sg.url}). "
            f"Proposed changes were: {json.dumps(sg.changes)}. Apply it as the expert wants (certainty 'confirmed' "
            f"for the targeted ids, source.origin 'best_practice', source.url set), or apply nothing if the expert "
            f"rejects it. Do not ask a new question unless the expert's answer is unclear.")
    interviewer_turn(s, text, note)
    if s.workflow.version != sg.discussed_from:
        sg.status = "modified"
    elif s.question is None:
        _reject(s, sg, text)
    else:  # nothing decided: the answer to this question is about the same suggestion
        q = s.question
        q.kind, q.ref = "suggestion", str(s.suggestion_index)
        q.options = [*q.options, *(o for o in ("Accept", "Reject") if o not in q.options)]
        return False
    return True


def answer_suggestion(s: Session, text: str) -> None:
    sg = s.suggestions[s.suggestion_index]
    answer = text.strip().lower()
    if answer == "accept":
        _accept(s, sg)
    elif answer in ("reject", "not applicable here"):
        _reject(s, sg, text)
        s.say(f"Noted: '{sg.title}' is not part of this workflow.", "system")
    else:
        if not _discuss(s, sg, text):
            return
        if s.question is not None:  # decided, but the model asks about something else: the queue resumes after it
            s.suggestion_index += 1
            return
    s.suggestion_index += 1
    next_suggestion(s)


def next_suggestion(s: Session) -> None:
    if s.suggestion_index < len(s.suggestions):
        ask_suggestion(s)
    else:
        after_suggestions(s)


def after_suggestions(s: Session) -> None:
    s.question = None
    refresh_analysis(s)
    if blocking_issues(s):
        move(s, "reopened")
        interviewer_turn(s, "", "Best-practice review is finished. Resolve the remaining blocking checklist issues with the expert.")
    else:
        move(s, "practices_done")
        s.say("Rulebook ready for testing. Next: an independent model will read only the rulebook and write test cases "
              "(including trick cases); I will compare its predictions with the compiled code.", "system")
