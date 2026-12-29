"""Changes to the rulebook: each one is read, checked (guardrails.py), then applied and logged, or refused, or held.

The model only proposes. A change to what another expert settled is held: both versions wait side by side until they decide.
"""
from __future__ import annotations

import json

from pydantic import BaseModel, ValidationError

from ..rulebook import expr as X
from ..rulebook.ir import MODEL_CLASSES, Disagreement, Element, Meta
from .guardrails import FROM_MODEL, Authority, Check, Refused, formulas, of_others
from .session import ChangeLog, Session, latest_expert


def apply_changes(s: Session, changes: list[dict], targets: set[str], authority: Authority = FROM_MODEL) -> tuple[int, list[str]]:
    """How many changes were applied, and why the others were refused."""
    check, applied, errors = Check(s, targets, authority), 0, []
    for ch in changes:
        try:
            applied += _apply(s, ch, check)
        except Refused as e:
            errors.append(str(e))
    if applied:
        s.workflow.version += 1
    for title, lines in check.notes.items():
        s.trace("check", title, lines)
    return applied, errors


def log_change(s: Session, op: str, kind: str, cid: str, reason: str, by: str, before: BaseModel | None, after: BaseModel | None) -> None:
    s.changelog.append(ChangeLog(turn=s.turn, version=s.workflow.version + 1, op=op, kind=kind, id=cid, reason=reason, by=by, who=s.speaker,
                                 before=before.model_dump() if before else None, after=after.model_dump() if after else None))


def _apply(s: Session, ch: dict, check: Check) -> bool:
    wf, by = s.workflow, check.authority.by
    op, kind, cid, reason = ch.get("op"), ch.get("kind"), ch.get("id", ""), ch.get("reason", "")
    if op not in ("upsert", "delete"):
        raise Refused(f"{kind} {cid}: unknown op '{op}'")
    data = _data(ch)

    if kind == "meta":
        if op == "delete":
            raise Refused("meta cannot be deleted")
        meta = _build(Meta, "meta", {**wf.meta.model_dump(), **{k: v for k, v in data.items() if k in Meta.model_fields}})
        check.meta(wf.meta, meta, wf)
        log_change(s, op, kind, "workflow", reason, by, wf.meta, meta)
        wf.meta = meta
        return True

    if kind not in MODEL_CLASSES:
        raise Refused(f"unknown kind '{kind}'")
    items = wf.collection(kind)
    at = next((i for i, e in enumerate(items) if e.id == cid), None)
    old = items[at] if at is not None else None
    new = None
    if op == "delete":
        if old is None:
            return False
        check.removal(old)
    else:
        new = _build(MODEL_CLASSES[kind], f"{kind} {cid}", {**data, "id": cid})
        _check_syntax(kind, new)
        if kind == "decision":
            check.rules(new, old, wf)
        check.element(new, old)

    # before the name lock: a held change leaves nothing behind
    if check.authority.asks_others and (theirs := of_others(s, old, new)):
        _hold(s, ch, old, new, theirs)
        return False
    if new is not None:
        check.name(kind, new, old)
    if new is None:
        items.pop(at)
    elif old is None:
        items.append(new)
    else:
        items[at] = new
    log_change(s, op, kind, cid, reason, by, old, new)
    return True


# ---- reading what the model sent ----------------------------------------------------------------------

def _data(ch: dict) -> dict:
    where = f"{ch.get('kind')} {ch.get('id', '')}"
    try:
        data = json.loads(ch.get("data_json") or "{}")
    except json.JSONDecodeError as e:
        raise Refused(f"{where}: data_json is not valid JSON ({e})") from None
    if not isinstance(data, dict):
        raise Refused(f"{where}: data_json must be a JSON object")
    return data


def _build(model: type[BaseModel], where: str, data: dict):
    try:
        return model(**data)
    except ValidationError as e:
        err = e.errors()[0]
        raise Refused(f"{where}: field {'.'.join(map(str, err['loc']))}: {err['msg']}") from None


def _check_syntax(kind: str, e: Element) -> None:
    bad = []
    for text in [f for x in (e, *getattr(e, "rules", [])) for f in formulas(x)]:
        try:
            X.parse(text)
        except X.ExprError as err:
            bad.append(str(err))
    if bad:
        raise Refused(f"{kind} {e.id}: " + "; ".join(bad))


# ---- when experts disagree ------------------------------------------------------------------------------

def _hold(s: Session, ch: dict, old: Element, new: Element | None, theirs: list[Element]) -> None:
    """Asking again for the same element replaces the earlier ask."""
    d = Disagreement(kind=ch["kind"], element=old.id, contested=[e.id for e in theirs], by=s.speaker, turn=s.turn,
                     against=sorted({e.source.expert for e in theirs}), words=latest_expert(s), before=old.model_dump(),
                     after=new.model_dump() if new else None, change=ch)
    s.workflow.disagreements = [x for x in s.workflow.disagreements if (x.element, x.by) != (d.element, d.by)] + [d]
    s.say(f"{s.name_of(d.by)} wants to change {', '.join(f'`{i}`' for i in d.contested)}, which "
          f"{' and '.join(s.name_of(a) for a in d.against)} settled. The current version stays until they decide.", "system")
