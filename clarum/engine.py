"""Interview session: phases, LLM turns, and code-enforced guardrails on every change.

Phases:
  intake -> clarify -> best_practices -> testing -> test_review -> complete
Any new expert message after "complete" reopens the workflow (clarify) and bumps the version.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from . import analysis, guard, prompts
from . import expr as X
from .config import Settings
from .ir import MODEL_CLASSES, Element, Meta, Rejection, Workflow
from .llm import LLM, Ledger

Phase = Literal["intake", "clarify", "best_practices", "testing", "test_review", "complete"]


class Message(BaseModel):
    role: Literal["expert", "clarum", "system", "trace"]
    text: str
    turn: int = 0
    kind: str = ""  # traces: thought | action | check | error
    detail: list[str] = Field(default_factory=list)


class Question(BaseModel):
    text: str
    why: str = ""
    options: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)
    kind: Literal["interview", "suggestion", "test_review"] = "interview"
    ref: str = ""


class ChangeLog(BaseModel):
    turn: int
    version: int
    op: str
    kind: str
    id: str
    reason: str = ""
    by: str = "llm"
    before: dict | None = None
    after: dict | None = None


class Suggestion(BaseModel):
    title: str
    rationale: str = ""
    url: str = ""
    question: str = ""
    changes: list[dict] = Field(default_factory=list)
    status: Literal["pending", "accepted", "rejected", "modified"] = "pending"


class TestRun(BaseModel):
    round: int
    cases: list[dict] = Field(default_factory=list)
    summary: str = ""


class Session(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    created: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    title: str = "New workflow"
    settings: Settings = Field(default_factory=Settings)
    phase: Phase = "intake"
    turn: int = 0
    workflow: Workflow = Field(default_factory=Workflow)
    transcript: list[Message] = Field(default_factory=list)
    question: Question | None = None
    changelog: list[ChangeLog] = Field(default_factory=list)
    ledger: Ledger = Field(default_factory=Ledger)
    suggestions: list[Suggestion] = Field(default_factory=list)
    suggestion_index: int = 0
    test_runs: list[TestRun] = Field(default_factory=list)
    review_queue: list[str] = Field(default_factory=list)
    issues: list[dict] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
    last_errors: list[str] = Field(default_factory=list)
    message_drafts: dict[str, dict] = Field(default_factory=dict)  # outcome id -> draft template, not yet approved
    report_drafts: dict[str, dict] = Field(default_factory=dict)  # report id -> draft report template, not yet approved

    def trace(self, kind: str, title: str, detail: list[str] | None = None) -> None:
        """A process step shown in the chat: thought (grey), action/check (green), error (rose)."""
        self.transcript.append(Message(role="trace", text=title, kind=kind, detail=detail or [], turn=self.turn))

    def say(self, text: str, role: str = "clarum") -> None:
        if text.strip():
            self.transcript.append(Message(role=role, text=text.strip(), turn=self.turn))


# ---------------------------------------------------------------------------------------
# helpers

def expert_corpus(s: Session) -> str:
    return "\n".join(m.text for m in s.transcript if m.role == "expert")


def latest_expert(s: Session) -> str:
    for m in reversed(s.transcript):
        if m.role == "expert":
            return m.text
    return ""


def refresh_analysis(s: Session) -> None:
    issues, stats = analysis.analyze(s.workflow)
    s.issues = [i.to_dict() for i in issues]
    s.stats = stats


def blocking_issues(s: Session) -> list[dict]:
    return [i for i in s.issues if i["severity"] == "blocking"]


def _model_json(wf: Workflow) -> str:
    return wf.model_dump_json(exclude={"tests"}, exclude_defaults=False)


def _dialogue(s: Session, n: int = 12) -> str:
    lines = []
    for m in [m for m in s.transcript if m.role != "trace"][-n:]:  # traces are for the expert, not the model
        who = {"expert": "EXPERT", "clarum": "CLARUM", "system": "SYSTEM"}[m.role]
        lines.append(f"[turn {m.turn}] {who}: {m.text}")
    return "\n".join(lines)


def _content(e: Element) -> dict:
    """Element content without traceability metadata (to detect real changes).

    A decision's rules are excluded: each rule is checked on its own.
    """
    return e.model_dump(exclude={"certainty", "source", "derived_from", "rules"})


def _find_rule(wf: Workflow, rule_id: str):
    for d in wf.decisions:
        for r in d.rules:
            if r.id == rule_id:
                return d, r
    return None, None


# ---------------------------------------------------------------------------------------
# applying changes with guardrails

def _enforce_certainty(s: Session, e: Element, old: Element | None, targets: set[str], parent: str | None, mode: str) -> str | None:
    """Fix up certainty/source of one element. Returns an error to reject the change, or None."""
    corpus, latest = expert_corpus(s), latest_expert(s)
    targeted = e.id in targets or (parent is not None and parent in targets)
    if e.source.turn is None:
        e.source.turn = s.turn

    if mode == "expert_edit":  # the expert wrote or approved it in the app, not through the chat
        e.certainty = "confirmed"
        e.source.origin, e.source.quote = "expert", "edited and saved by the expert"
        return None

    if mode == "accept_suggestion":  # the expert explicitly accepted this best practice
        e.certainty = "confirmed"
        e.source.origin = "best_practice"
        return None

    if old is not None and _content(old) == _content(e):
        # unchanged content: keep the old traceability unless legitimately upgraded. An expert who said "no"
        # did not confirm it: the element must change to what they said instead.
        said_no = guard.says_no(latest)
        if e.certainty == "confirmed" and targeted and said_no and old.certainty != "confirmed":
            s.trace("check", "not confirmed", [f"{e.id}: the expert said no, so it stays {old.certainty} until it is changed"])
        upgraded = (e.certainty == "confirmed" and targeted and not said_no) or (
            e.certainty == "stated" and old.certainty == "inferred" and guard.quote_found(e.source.quote, corpus))
        if not upgraded:
            e.certainty, e.source = old.certainty, old.source
        e.derived_from = sorted(set(e.derived_from) | set(old.derived_from))
        return None

    if old is not None and old.certainty in ("confirmed", "stated"):
        fresh = e.source.origin == "expert" and guard.quote_found(e.source.quote, latest)
        if not (targeted or fresh):
            return (f"'{e.id}' is {old.certainty} by the expert; you cannot change it unless the expert just asked "
                    f"for the change. Ask the expert first (put '{e.id}' in question.targets).")

    if e.certainty == "confirmed" and not targeted:
        e.certainty = "stated"
    if e.certainty == "stated" and not (e.source.origin == "expert" and guard.quote_found(e.source.quote, corpus)):
        e.certainty = "inferred"
        e.source.origin = "llm_inference"
    if e.certainty == "suggested" and e.source.origin != "best_practice":
        e.certainty = "inferred"
    return None


def _names(text: str, name: str) -> bool:
    """True if `name` appears in `text` as a whole word (underscores count as part of the word)."""
    return re.search(rf"(?<![a-z0-9_]){re.escape(name)}(?![a-z0-9_])", text.lower()) is not None


LOCKED = {"input": "column", "outcome": "result"}  # kinds whose id is a name the expert's own systems use


def _name_given(s: Session, e: Element, old: Element | None, targets: set[str]) -> bool:
    """Column and result lock: an input is a column of the expert's data and an outcome is a result their
    systems receive, so the id must be a name the expert gave.

    It counts as named when the expert wrote it, or when the question just answered showed that exact
    name and targeted it. An input that already passed keeps its name.
    """
    if old is not None and old.certainty in ("stated", "confirmed"):
        return True
    if _names(expert_corpus(s), e.id):
        return True
    q = s.question
    return q is not None and e.id in targets and _names(q.text, e.id) and not guard.says_no(latest_expert(s))


def apply_changes(s: Session, changes: list[dict], targets: set[str], by: str = "llm", mode: str = "normal") -> tuple[int, list[str]]:
    wf = s.workflow
    applied, errors, locked = 0, [], []
    for ch in changes:
        op, kind, cid, reason = ch.get("op"), ch.get("kind"), ch.get("id", ""), ch.get("reason", "")
        try:
            data = json.loads(ch.get("data_json") or "{}")
        except json.JSONDecodeError as e:
            errors.append(f"{kind} {cid}: data_json is not valid JSON ({e})")
            continue

        if kind == "meta":
            if op != "upsert":
                errors.append("meta cannot be deleted")
                continue
            before = wf.meta.model_dump()
            try:
                wf.meta = Meta(**{**before, **{k: v for k, v in data.items() if k in Meta.model_fields}})
            except ValidationError as e:
                errors.append(f"meta: {e.errors()[0]['msg']}")
                continue
            s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op=op, kind=kind, id="workflow", reason=reason, by=by, before=before, after=wf.meta.model_dump()))
            applied += 1
            continue

        if kind not in MODEL_CLASSES:
            errors.append(f"unknown kind '{kind}'")
            continue
        coll = wf.collection(kind)
        idx = next((i for i, e in enumerate(coll) if e.id == cid), None)
        old = coll[idx] if idx is not None else None

        if op == "delete":
            if old is None:
                continue
            if old.certainty in ("confirmed", "stated") and cid not in targets and mode != "accept_suggestion":
                errors.append(f"cannot delete {old.certainty} element '{cid}' without asking the expert (put it in question.targets)")
                continue
            coll.pop(idx)
            s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op=op, kind=kind, id=cid, reason=reason, by=by, before=old.model_dump()))
            applied += 1
            continue

        data["id"] = cid
        try:
            new = MODEL_CLASSES[kind](**data)
        except ValidationError as e:
            err = e.errors()[0]
            errors.append(f"{kind} {cid}: field {'.'.join(map(str, err['loc']))}: {err['msg']}")
            continue

        # expression syntax is checked before anything is accepted
        exprs = [new.expression] if kind == "derived" else [w for r in getattr(new, "rules", []) for w in r.when]
        bad = []
        for t in exprs:
            try:
                X.parse(t)
            except X.ExprError as err:
                bad.append(str(err))
        if bad:
            errors.append(f"{kind} {cid}: " + "; ".join(bad))
            continue

        err = _enforce_certainty(s, new, old, targets, None, mode)
        if kind == "decision" and err is None:
            old_rules = {r.id: r for r in (old.rules if old is not None else [])}
            for r in new.rules:
                prev = old_rules.get(r.id)
                if prev is None:
                    _, prev = _find_rule(wf, r.id)
                err = err or _enforce_certainty(s, r, prev, targets, cid, mode)
            removed = [rid for rid, r in old_rules.items() if rid not in {r.id for r in new.rules}
                       and r.certainty in ("confirmed", "stated") and rid not in targets and cid not in targets]
            if removed and mode != "accept_suggestion":
                err = err or f"decision {cid}: cannot remove stated/confirmed rules {removed} without asking the expert"
        if err:
            errors.append(err)
            continue
        if kind in LOCKED and new.certainty in ("stated", "confirmed") and not _name_given(s, new, old, targets):
            new.certainty = "inferred"  # applied, but blocks completion until the expert confirms the exact name
            locked.append((kind, cid))

        if idx is None:
            coll.append(new)
        else:
            coll[idx] = new
        s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op=op, kind=kind, id=cid, reason=reason, by=by,
                                     before=old.model_dump() if old else None, after=new.model_dump()))
        applied += 1

    if applied:
        wf.version += 1
    for kind, what in LOCKED.items():
        ids = [c for k, c in locked if k == kind]
        if ids:
            s.trace("check", f"{what} lock", [f"{c}: not a {what} name the expert gave, kept as inferred" for c in ids])
    return applied, errors


# ---------------------------------------------------------------------------------------
# interviewer turns

def _interviewer_user(s: Session, expert_text: str, note: str = "") -> str:
    issues = blocking_issues(s)[:10]
    warn = [i for i in s.issues if i["severity"] == "warning"][:5]

    def fmt(i):
        ex = f" | example case: {json.dumps(i['example'])}" if i.get("example") else ""
        return f"- [{i['code']}] {i['message']} (ids: {', '.join(i['element_ids'])}){ex}"

    parts = [
        f"<phase>{s.phase}</phase>\n<turn>{s.turn}</turn>",
        f"<workflow_model>\n{_model_json(s.workflow)}\n</workflow_model>",
        "<checklist>\nBLOCKING ({}):\n{}\nWARNINGS:\n{}\n</checklist>".format(
            len(blocking_issues(s)), "\n".join(map(fmt, issues)) or "none", "\n".join(map(fmt, warn)) or "none"),
    ]
    if s.workflow.rejected:
        parts.append("<rejected_by_expert>\n" + "\n".join(f"- {r.summary}: {r.reason}" for r in s.workflow.rejected) + "\n</rejected_by_expert>")
    parts.append(f"<recent_dialogue>\n{_dialogue(s)}\n</recent_dialogue>")
    if s.last_errors:
        parts.append("<rejected_changes_from_your_last_turn>\n" + "\n".join(s.last_errors) + "\n</rejected_changes_from_your_last_turn>")
    if s.question:
        parts.append(f"<question_just_answered targets=\"{','.join(s.question.targets)}\">\n{s.question.text}\n</question_just_answered>")
    if note:
        parts.append(f"<note_from_system>\n{note}\n</note_from_system>")
    parts.append(guard.wrap_expert(expert_text) if expert_text else "<expert_message/>")
    return "\n\n".join(parts)


def _llm(s: Session) -> LLM:
    return LLM(s.settings, s.ledger)


def short_model(model: str) -> str:
    """claude-opus-5-5 -> opus 5.5"""
    parts = model.replace("claude-", "").split("-")
    return parts[0] + (" " + ".".join(parts[1:]) if len(parts) > 1 else "")


def trace_call(s: Session, llm: LLM, label: str, extra: list[str] | None = None) -> None:
    """Grey 'thought' trace: the model's reasoning summary (when it gave one) and what the call cost."""
    lines = [ln.strip(" -*#") for ln in (getattr(llm, "last_thinking", "") or "").splitlines() if ln.strip(" -*#")]
    lines = [ln if len(ln) <= 170 else ln[:167] + "..." for ln in lines[:3]]
    if s.ledger.calls:
        c = s.ledger.calls[-1]
        meta = (f"{short_model(c.model)} · {c.input_tokens + c.cache_read + c.cache_write:,} in · {c.output_tokens:,} out"
                + (f" · {c.searches} search" + ("es" if c.searches != 1 else "") if c.searches else "")
                + f" · ${c.cost:.3f} · {c.seconds}s")
        lines.append(meta)
    s.trace("thought", label, lines + (extra or []))


def trace_changes(s: Session, start: int, v0: int) -> None:
    """Green 'action' trace listing what changed in the rulebook since changelog index `start`."""
    entries = s.changelog[start:]
    if not entries:
        return
    sym = lambda c: "-" if c.op == "delete" else ("+" if c.before is None else "~")  # noqa: E731
    lines = [f"v{v0} -> v{s.workflow.version} · {len(entries)} change" + ("s" if len(entries) > 1 else "")]
    lines += [f"{sym(c)} {c.kind} {c.id}" for c in entries[:6]]
    if len(entries) > 6:
        lines.append(f"... {len(entries) - 6} more")
    s.trace("action", "update rulebook", lines)


def trace_checks(s: Session) -> None:
    nb = len(blocking_issues(s))
    nw = len(s.issues) - nb
    samples = s.stats.get("samples")
    line = f"{nb} blocking · {nw} warning" + ("s" if nw != 1 else "") + (f" · {samples} boundary cases per decision" if samples else "")
    first = [i["message"] for i in blocking_issues(s)[:2]]
    s.trace("check", "run checks", [line] + first)


def interviewer_turn(s: Session, expert_text: str, note: str = "") -> None:
    llm = _llm(s)
    system = prompts.interviewer_system(s.settings.user_mode, s.settings.domain)
    targets = set(s.question.targets) if s.question else set()
    n0, v0 = len(s.changelog), s.workflow.version
    out = llm.call(purpose="interview", system=system, user=_interviewer_user(s, expert_text, note), schema=prompts.TURN_SCHEMA)
    trace_call(s, llm, "thinking")
    _, errors = apply_changes(s, out.get("changes", []), targets)

    if errors:  # one repair attempt: the model sees exactly why its changes were refused
        s.trace("error", f"guardrails refused {len(errors)} change" + ("s" if len(errors) > 1 else ""), errors[:3])
        refresh_analysis(s)
        s.last_errors = errors
        repair_note = ("Some of your changes were rejected (see rejected_changes_from_your_last_turn). Re-send corrected "
                       "versions of ONLY those changes, keep message_to_expert empty, and re-send your question.")
        out2 = llm.call(purpose="repair", system=system, user=_interviewer_user(s, expert_text, repair_note), schema=prompts.TURN_SCHEMA)
        trace_call(s, llm, "repair refused changes")
        _, errors = apply_changes(s, out2.get("changes", []), targets)
        if errors:
            s.trace("error", f"still refused: {len(errors)}", errors[:3])
        if out2.get("question", {}).get("text"):
            out["question"], out["phase_signal"] = out2["question"], out2.get("phase_signal", "continue")
    s.last_errors = errors

    trace_changes(s, n0, v0)
    refresh_analysis(s)
    trace_checks(s)
    s.say(out.get("message_to_expert", ""))
    q = out.get("question") or {}
    if q.get("text"):
        s.question = Question(text=q["text"], why=q.get("why", ""), options=q.get("options", []), targets=q.get("targets", []))
        s.say(q["text"])
    else:
        s.question = None

    if s.phase in ("intake", "clarify"):
        s.phase = "clarify"
        if not blocking_issues(s) and (out.get("phase_signal") == "core_complete" or s.question is None):
            s.question = None
            s.phase = "best_practices"
            s.say("The core rulebook is complete: no gaps, overlaps or unconfirmed rules remain. "
                  "Next step: I can look for general best practices you did not mention (web search).", "system")


def handle_expert_message(s: Session, text: str) -> None:
    """Main entry point for anything the expert types or clicks."""
    if s.settings.mask_pii:
        text = guard.mask_pii(text)
    s.turn += 1
    if s.title == "New workflow" and s.phase == "intake":
        s.title = text.strip().split("\n")[0][:60]
    s.transcript.append(Message(role="expert", text=text, turn=s.turn))

    if s.phase == "complete":
        s.phase = "clarify"
        s.say("Reopening the workflow: the next approved version will replace the current one.", "system")

    from .testing import _ask_next_review, answer_review

    q = s.question
    if q and q.kind == "suggestion":
        _answer_suggestion(s, text)
    elif q and q.kind == "test_review":
        answer_review(s, text)
    else:
        interviewer_turn(s, text)
        # a clarification inside a queue is answered: resume the queue
        if s.question is None and s.phase == "best_practices" and s.suggestions:
            if s.suggestion_index < len(s.suggestions):
                _ask_suggestion(s)
            else:
                _after_suggestions(s)
        elif s.question is None and s.phase == "test_review":
            _ask_next_review(s)


# ---------------------------------------------------------------------------------------
# best practices

def start_best_practices(s: Session) -> None:
    llm = _llm(s)
    rejected = "\n".join(f"- {r.summary}" for r in s.workflow.rejected) or "none"
    user = f"<workflow_model>\n{_model_json(s.workflow)}\n</workflow_model>\n<rejected_by_expert>\n{rejected}\n</rejected_by_expert>"
    out = llm.call(purpose="best_practices", system=prompts.best_practice_system(s.settings.domain, s.settings.max_suggestions),
                   user=user, web_search=s.settings.web_search)
    trace_call(s, llm, "search best practices")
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
        _after_suggestions(s)
        return
    s.say(f"I found {len(s.suggestions)} practice(s) you did not mention. I will ask about each one; nothing is added unless you accept it.", "system")
    _ask_suggestion(s)


def _ask_suggestion(s: Session) -> None:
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


def _answer_suggestion(s: Session, text: str) -> None:
    sg = s.suggestions[s.suggestion_index]
    answer = text.strip().lower()
    if answer == "accept":
        for c in sg.changes:  # make traceability explicit regardless of what the model wrote
            try:
                d = json.loads(c.get("data_json") or "{}")
                d.setdefault("source", {})
                d["source"].update({"origin": "best_practice", "url": d["source"].get("url") or sg.url, "quote": sg.title, "turn": s.turn})
                c["data_json"] = json.dumps(d)
            except (json.JSONDecodeError, AttributeError):
                pass
        n0, v0 = len(s.changelog), s.workflow.version
        _, errors = apply_changes(s, sg.changes, {c.get("id", "") for c in sg.changes}, by="expert", mode="accept_suggestion")
        sg.status = "accepted"
        trace_changes(s, n0, v0)
        refresh_analysis(s)
        trace_checks(s)
        s.say(f"Added: {sg.title}." + (f" Some parts could not be applied: {'; '.join(errors)}" if errors else ""), "system")
    elif answer in ("reject", "not applicable here"):
        sg.status = "rejected"
        s.workflow.rejected.append(Rejection(summary=sg.title, reason=text, turn=s.turn))
        s.say(f"Noted: '{sg.title}' is not part of this workflow.", "system")
    else:  # free-text answer: accept with modifications, or a reasoned rejection
        sg.status = "modified"
        note = (f"The expert is answering best-practice suggestion '{sg.title}' ({sg.rationale}, source {sg.url}). "
                f"Proposed changes were: {json.dumps(sg.changes)}. Apply it as the expert wants (certainty 'confirmed' "
                f"for the targeted ids, source.origin 'best_practice', source.url set), or apply nothing if the expert "
                f"rejects it. Do not ask a new question unless the expert's answer is unclear.")
        before = s.workflow.version
        interviewer_turn(s, text, note)
        if s.workflow.version == before:
            sg.status = "rejected"
            s.workflow.rejected.append(Rejection(summary=sg.title, reason=text, turn=s.turn))
        if s.question is not None:  # the model needs a clarification; the queue resumes afterwards
            s.suggestion_index += 1
            return

    s.suggestion_index += 1
    if s.suggestion_index < len(s.suggestions):
        _ask_suggestion(s)
    else:
        _after_suggestions(s)


def _after_suggestions(s: Session) -> None:
    s.question = None
    refresh_analysis(s)
    if blocking_issues(s):
        s.phase = "clarify"
        interviewer_turn(s, "", "Best-practice review is finished. Resolve the remaining blocking checklist issues with the expert.")
    else:
        s.phase = "testing"
        s.say("Rulebook ready for testing. Next: an independent model will read only the rulebook and write test cases "
              "(including trick cases); I will compare its predictions with the compiled code.", "system")


# ---------------------------------------------------------------------------------------
# message templates (what to send once a result is decided)

def draft_messages(s: Session) -> None:
    """One model call drafts a template per final result; nothing enters the rulebook until the expert saves it."""
    from .messages import known_names
    wf = s.workflow
    finals = set(wf.final_outcomes())
    if not finals:
        return
    llm = _llm(s)
    names = sorted(known_names(wf) - {"outcome", "reasons"})
    user = (f"<workflow_model>\n{_model_json(wf)}\n</workflow_model>\n<placeholders>{', '.join(names)}</placeholders>\n"
            f"<final_results>{', '.join(sorted(finals))}</final_results>\n<recent_dialogue>\n{_dialogue(s)}\n</recent_dialogue>")
    out = llm.call(purpose="messages", system=prompts.MESSAGES_SYSTEM, user=user, schema=prompts.MESSAGES_SCHEMA)
    trace_call(s, llm, "draft messages")
    for m in out.get("messages", []):
        if m.get("outcome") in finals:
            s.message_drafts[m["outcome"]] = {k: m.get(k, "") for k in ("to", "subject", "body", "why")}
    s.trace("action", "draft messages", [f"{len(s.message_drafts)} draft(s) to review: " + ", ".join(sorted(s.message_drafts))])


def save_message(s: Session, outcome_id: str, to: str, subject: str, body: str) -> list[str]:
    """The expert saves (or, with an empty body, removes) the message for one result. Returns refusals."""
    from .ir import MessageTemplate
    from .messages import unknown_placeholders
    o = next((x for x in s.workflow.outcomes if x.id == outcome_id), None)
    if o is None:
        return [f"no result named {outcome_id}"]
    msg = MessageTemplate(to=to.strip(), subject=subject.strip(), body=body.strip()) if body.strip() else None
    if msg is not None:
        bad = unknown_placeholders(s.workflow, msg)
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
    from .messages import known_names
    wf = s.workflow
    if not wf.decisions:
        return
    llm = _llm(s)
    names = sorted(known_names(wf) - {"outcome", "reasons"})
    user = (f"<workflow_model>\n{_model_json(wf)}\n</workflow_model>\n<values>{', '.join(names)}</values>\n"
            f"<results>{', '.join(sorted({o.id for o in wf.outcomes}))}</results>\n"
            f"<recent_dialogue>\n{_dialogue(s, 30)}\n</recent_dialogue>")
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
    from .ir import ReportTemplate
    from .reports import unknown_placeholders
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
        if bad := unknown_placeholders(wf, new):
            return [f"unknown placeholder(s): {', '.join(bad)}"]
    if old is None and new is None:
        return []
    wf.reports = [r for r in wf.reports if r.id != rid] + ([new] if new else [])
    s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op="upsert" if new else "delete", kind="report", id=rid,
                                 reason="report saved by the expert" if new else "report removed by the expert", by="expert",
                                 before=old.model_dump() if old else None, after=new.model_dump() if new else None))
    wf.version += 1
    s.report_drafts.pop(rid, None)
    refresh_analysis(s)
    return []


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
