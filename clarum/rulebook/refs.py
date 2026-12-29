"""Which elements of a rulebook use which others."""
from __future__ import annotations

from . import expr as X
from .ir import Workflow


def element_refs(wf: Workflow) -> dict[str, set[str]]:
    """element id -> ids it uses (for 'Uses' links)."""
    def safe(t):
        try:
            return X.names(t)
        except X.ExprError:
            return set()

    refs: dict[str, set[str]] = {}
    for i in wf.inputs:
        if i.lookup:
            refs[i.id] = set(i.lookup.given.values())
    for d in wf.derived:
        refs[d.id] = safe(d.expression)
    for j in wf.judgments:
        refs[j.id] = set(j.inputs)
    for dec in wf.decisions:
        refs[dec.id] = {r.id for r in dec.rules}
        for r in dec.rules:
            refs[r.id] = set().union(*[safe(w) for w in r.when]) if r.when else set()
            refs[r.id].add(f"outcome_{r.output}" if dec.id == wf.meta.final_decision else dec.id)
    for t in wf.terms:
        refs[t.id] = set(t.maps_to)
    return refs
