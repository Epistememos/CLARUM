"""Graph: the rulebook's elements and the business assets they are about."""
from __future__ import annotations

import streamlit as st

from ...interview import Session
from ...ontology import graph, store
from ...ontology.mapping import map_session
from .. import state
from ..graph_view import explore
from ..widgets import legend


def render(s: Session, titles: dict[str, str]) -> None:
    o = store.load()
    mapped = bool(o.links_for(s.id))
    g1, g2 = st.columns([3, 2])
    scope = g1.segmented_control("view", ["this rulebook", "all rulebooks"], default="this rulebook", key="graph_scope",
                                 label_visibility="collapsed") or "this rulebook"
    if s.workflow.decisions and s.id in titles:
        if g2.button("re-map to ontology" if mapped else "map to ontology", width="stretch",
                     help="one model call: link each element of this rulebook to the business assets it is about, reusing assets other rulebooks already defined"):
            state.act(_map, spinner="mapping assets...")
    titles = {l.session_id: "a colleague's rulebook" for l in o.links} | titles
    if scope == "this rulebook":
        data = graph.graph_for_session(s, o)
        if s.workflow.decisions and not mapped:
            st.caption("not mapped yet: map this rulebook to see the assets it talks about.")
    else:
        data = graph.graph_all(o, titles)
        used = o.in_use()
        ncat = sum(1 for e in used if o.is_category(e))
        st.caption(f"{len(used) - ncat} assets in {ncat} categories, across {len({l.session_id for l in o.links})} rulebook(s).")
    if not data["nodes"]:
        st.caption("nothing to show yet.")
        return
    legend("category", "asset", "rulebook", "confirmed", "stated", "inferred", "suggested")
    explore(data, o, s, titles, key=f"graph_{scope.replace(' ', '_')}", remember="graph_sel",
            hint="click a node to focus it: a flat map of what it connects to, each line named by its relationship, and its "
                 "details below. click a neighbour to move on; esc, a click on empty space or back to 3d returns. "
                 "drag to turn, drag a node to move it, shift-drag to pan, scroll to zoom, double-click to reset.")


def _map(s: Session) -> None:
    notes = map_session(s)
    o = store.load()
    mine = o.links_for(s.id)
    ents = sorted({l.entity_id for l in mine})
    shared = [e for e in ents if len(o.rulebooks_for(e)) > 1]
    msg = f"Mapped {len({l.element_id for l in mine})} elements to {len(ents)} assets: {', '.join(ents)}."
    if shared:
        msg += f" Shared with other rulebooks: {', '.join(shared)}."
    if notes:
        msg += f" Ignored: {'; '.join(notes[:5])}."
    s.say(msg, "system")
