"""Map one rulebook to the shared assets: the model proposes (one call), code validates and merges."""
from __future__ import annotations

import json

from ..interview.context import make_llm
from ..interview.traces import trace_call
from ..llm import prompts
from .store import changing, load, merge


def workflow_elements(wf) -> dict[str, str]:
    return {e.id: kind for kind, e in wf.elements()}


def _element_brief(wf) -> list[dict]:
    out = []
    for kind, e in wf.elements():
        text = getattr(e, "name", "") or getattr(e, "question", "") or e.description or getattr(e, "explanation", "")
        extra = getattr(e, "definition", "") or getattr(e, "expression", "") or " AND ".join(getattr(e, "when", []) or [])
        out.append({"id": e.id, "kind": kind, "text": text[:160], "detail": extra[:160]})
    return out


def map_session(s) -> list[str]:
    """One model call: map this rulebook's elements to (existing or new) entities, then merge by code."""
    o = load()
    used = o.in_use()  # leftovers from older mappings are not offered for reuse
    known = [{"id": e.id, "name": e.name, "aliases": e.aliases, "description": e.description[:120], "kind_of": e.kind_of,
              "category": o.is_category(e.id)} for e in o.entities.values() if e.id in used]
    user = (f"<existing_entities>\n{json.dumps(known)}\n</existing_entities>\n\n"
            f"<workflow name=\"{s.workflow.meta.name}\">\n{s.workflow.meta.purpose}\n</workflow>\n\n"
            f"<elements>\n{json.dumps(_element_brief(s.workflow))}\n</elements>")
    llm = make_llm(s)
    out = llm.call(purpose="ontology", system=prompts.ONTOLOGY_SYSTEM, user=user, schema=prompts.ONTOLOGY_SCHEMA)
    trace_call(s, llm, "map rulebook to business assets")
    with changing() as o:  # read again: a colleague may have mapped theirs while the model was thinking
        before = set(o.entities)
        notes = merge(o, s.id, s.workflow.meta.name, workflow_elements(s.workflow), out)
    mine = o.links_for(s.id)
    ents = sorted({l.entity_id for l in mine})
    s.trace("action", "update shared ontology", [f"{len(mine)} links to {len(ents)} assets"]
            + [f"{'+' if e not in before else '='} asset {e}" + (f" (shared by {len(o.rulebooks_for(e))} rulebooks)" if len(o.rulebooks_for(e)) > 1 else "")
               for e in ents[:6]] + ([f"{len(notes)} refused" ] if notes else []))
    return notes
