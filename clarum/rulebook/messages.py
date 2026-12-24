"""Message templates: what to send once the rulebook has decided.

Code decides the result; the template, approved by the expert, says what message follows it. Placeholders in
{braces} are filled from the record and the values the rulebook computed, never by a model at run time:

  {any input, derived value or decision id}   its value for this record
  {outcome}                                   the result
  {reasons}                                   the explanations of the rules that decided, in order
"""
from __future__ import annotations

import re

from .ir import MessageTemplate, Workflow

SPECIAL = {"outcome", "reasons"}
_PH = re.compile(r"\{([a-z][a-z0-9_]*)\}")


def placeholders(t: MessageTemplate) -> set[str]:
    return {m for part in (t.to, t.subject, t.body) for m in _PH.findall(part)}


def known_names(wf: Workflow) -> set[str]:
    return wf.value_names() | SPECIAL


def unknown_placeholders(wf: Workflow, t: MessageTemplate) -> list[str]:
    return sorted(placeholders(t) - known_names(wf))


def reasons(result: dict) -> str:
    """Rule explanations from the run, in the order the rules decided, without repeats."""
    seen: list[str] = []
    for t in result.get("trace", []):
        for e in t.get("explanations", []) or []:
            if e and e not in seen:
                seen.append(e)
    return "; ".join(seen)


def render(t: MessageTemplate, result: dict) -> dict[str, str]:
    """Fill a template for one run result (from the compiled module's run())."""
    values = {k: "" if v is None else str(v) for k, v in (result.get("values") or {}).items()}
    values.update(outcome=str(result.get("outcome", "")), reasons=reasons(result))

    def fill(text: str) -> str:
        return _PH.sub(lambda m: values.get(m.group(1), m.group(0)), text)

    return {"to": fill(t.to), "subject": fill(t.subject), "body": fill(t.body)}


def for_result(wf: Workflow, result: dict) -> dict[str, str] | None:
    """The filled message for a run result, or None when its outcome has no approved template."""
    out = result.get("outcome")
    for o in wf.outcomes:
        if o.id == out and o.message is not None and o.certainty in ("stated", "confirmed"):
            return render(o.message, result)
    return None
