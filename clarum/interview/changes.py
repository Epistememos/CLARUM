"""Changes to the rulebook, with the guardrails code enforces on every one of them.

The model only proposes changes. Each is checked here: valid model and expressions, a certainty backed by what the
expert really wrote, no change to a confirmed rule the expert was not asked about, no made-up column or result name,
and no change to what another expert settled without their agreement.
"""
from __future__ import annotations

import json

from pydantic import ValidationError

from ..rulebook import expr as X
from ..rulebook.ir import MODEL_CLASSES, Disagreement, Element, Meta, Workflow
from . import guard
from .session import ChangeLog, Session, expert_corpus, latest_expert, who_said

LOCKED = {"input": "column", "outcome": "result"}  # kinds whose id is a name the expert's own systems use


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


def _enforce_certainty(s: Session, e: Element, old: Element | None, targets: set[str], parent: str | None, mode: str) -> str | None:
    """Fix up certainty/source of one element. Returns an error to reject the change, or None."""
    error = _check_certainty(s, e, old, targets, parent, mode)
    if error is None and (old is None or e.source is not old.source):  # not simply kept: say whose it is now
        if e.certainty == "stated":
            e.source.expert = who_said(s, lambda text: guard.quote_found(e.source.quote, text)) or s.speaker
        else:
            e.source.expert = s.speaker if e.certainty == "confirmed" else ""
    return error


def _check_certainty(s: Session, e: Element, old: Element | None, targets: set[str], parent: str | None, mode: str) -> str | None:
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

    if mode == "settle":  # an expert agreed to exactly this change
        e.certainty, e.source.origin = "confirmed", "expert"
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


def _settled_by_others(s: Session, old: Element | None, new: Element | None) -> list[Element]:
    """What this change (None: a removal) would alter among the things another expert stated or confirmed."""
    if old is None or not s.speaker:
        return []
    old_rules, new_rules = getattr(old, "rules", []), getattr(new, "rules", [])
    after = {r.id: r for r in new_rules}
    kept_old, kept_new = [r.id for r in old_rules if r.id in after], [r.id for r in new_rules if r.id in {x.id for x in old_rules}]
    altered = [old] if new is None or _content(old) != _content(new) else []
    altered += [r for r in old_rules if kept_old != kept_new or r.id not in after or _content(r) != _content(after[r.id])]
    return [e for e in altered if e.certainty in ("stated", "confirmed") and e.source.expert not in ("", s.speaker)]


def _hold(s: Session, ch: dict, old: Element, new: Element | None, theirs: list[Element]) -> None:
    """Keep the current rule and the change side by side until the experts decide. Asking again replaces the earlier ask."""
    d = Disagreement(kind=ch["kind"], element=old.id, contested=[e.id for e in theirs], by=s.speaker, turn=s.turn,
                     against=sorted({e.source.expert for e in theirs}), words=latest_expert(s), before=old.model_dump(),
                     after=new.model_dump() if new else None, change=ch)
    s.workflow.disagreements = [x for x in s.workflow.disagreements if (x.element, x.by) != (d.element, d.by)] + [d]
    s.say(f"{s.name_of(d.by)} wants to change {', '.join(f'`{i}`' for i in d.contested)}, which "
          f"{' and '.join(s.name_of(a) for a in d.against)} settled. The current version stays until they decide.", "system")


def _name_given(s: Session, e: Element, old: Element | None, targets: set[str]) -> bool:
    """Column and result lock: an input is a column of the expert's data and an outcome is a result their
    systems receive, so the id must be a name the expert gave.

    It counts as named when the expert wrote it, or when the question just answered showed that exact
    name and targeted it. An input that already passed keeps its name.
    """
    if old is not None and old.certainty in ("stated", "confirmed"):
        return True
    if guard.mentions(expert_corpus(s), e.id):
        return True
    q = s.question
    return q is not None and e.id in targets and guard.mentions(q.text, e.id) and not guard.says_no(latest_expert(s))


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
            s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op=op, kind=kind, id="workflow", reason=reason, by=by, who=s.speaker, before=before, after=wf.meta.model_dump()))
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
            if mode != "settle" and (theirs := _settled_by_others(s, old, None)):
                _hold(s, ch, old, None, theirs)
                continue
            coll.pop(idx)
            s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op=op, kind=kind, id=cid, reason=reason, by=by, who=s.speaker, before=old.model_dump()))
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
        if mode not in ("settle", "expert_edit") and (theirs := _settled_by_others(s, old, new)):
            _hold(s, ch, old, new, theirs)
            continue
        if kind in LOCKED and new.certainty in ("stated", "confirmed") and not _name_given(s, new, old, targets):
            new.certainty = "inferred"  # applied, but blocks completion until the expert confirms the exact name
            locked.append((kind, cid))

        if idx is None:
            coll.append(new)
        else:
            coll[idx] = new
        s.changelog.append(ChangeLog(turn=s.turn, version=wf.version + 1, op=op, kind=kind, id=cid, reason=reason, by=by, who=s.speaker,
                                     before=old.model_dump() if old else None, after=new.model_dump()))
        applied += 1

    if applied:
        wf.version += 1
    for kind, what in LOCKED.items():
        ids = [c for k, c in locked if k == kind]
        if ids:
            s.trace("check", f"{what} lock", [f"{c}: not a {what} name the expert gave, kept as inferred" for c in ids])
    return applied, errors
