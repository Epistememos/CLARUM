"""The interactive graph with the details of the focused node under it."""
from __future__ import annotations

import html

import streamlit as st

from ..interview import Session
from ..ontology.store import Ontology
from . import state
from .components import force_graph
from .widgets import card, md_html


def explore(data: dict, o: Ontology, s: Session, titles: dict[str, str], *, key: str, remember: str, hint: str,
            height: int = 560, openable: set[str] = frozenset()) -> None:
    """Draw the graph; `remember` is where the focused node is kept between reruns."""
    event = force_graph(data, height=height, key=key)
    if event.select == "-":
        st.session_state.pop(remember, None)
    elif event.select:
        st.session_state[remember] = event.select
    st.caption(hint)
    if st.session_state.get(remember):
        _details(st.session_state[remember], s, o, titles, openable)


def _details(sel: str, s: Session, o: Ontology, titles: dict[str, str], openable: set[str]) -> None:
    if sel.startswith("entity:"):
        eid = sel.split(":", 1)[1]
        ent = o.entities.get(eid)
        if not ent:
            return
        # a category is used through its kinds, an asset directly
        cat = o.is_category(eid)
        books = o.rulebooks_under(eid) if cat else o.rulebooks_for(eid)
        lines = [ent.description]
        if ent.aliases:
            lines.append("also called: " + ", ".join(ent.aliases))
        if ent.kind_of in o.entities:
            lines.append(f"a kind of: {o.entities[ent.kind_of].name}")
        if cat:
            lines.append("kinds: " + ", ".join(o.entities[k].name for k in o.kinds(eid) if k in o.in_use()))
        lines.append(f"used by {len(books)} rulebook(s){' through its kinds' if cat else ''}: "
                     + ", ".join(titles.get(k, v) for k, v in books.items()))
        mine = [l for l in o.links_for(s.id) if l.entity_id == eid]
        if mine:
            lines.append("in this rulebook: " + ", ".join(f"`{l.element_id}` ({l.role.replace('_', ' ')})" for l in mine))
        card(f"{html.escape(ent.name)} <code>{'category' if cat else 'asset'}</code>", "<br>".join(md_html(x) for x in lines if x))
    elif sel.startswith("rulebook:"):
        sid = sel.split(":", 1)[1]
        ents = sorted({l.entity_id for l in o.links if l.session_id == sid})
        card(f"{html.escape(titles.get(sid, sid))} <code>rulebook</code>", f"maps to: {html.escape(', '.join(ents))}")
        if sid in openable and st.button("open this rulebook", type="primary", key=f"open_{sid}"):
            state.go_to_session(sid)
    else:
        # an element of this rulebook; results carry a prefix in the graph
        found = s.workflow.find(sel.removeprefix("outcome_")) or s.workflow.find(sel)
        if not found:
            return
        kind, e = found
        ents = [f"{l.entity_id} ({l.role.replace('_', ' ')})" for l in o.links_for(s.id) if l.element_id == e.id]
        lines = [f"{e.certainty}", e.description or getattr(e, "explanation", "") or getattr(e, "question", "")]
        if e.source.quote:
            who = f", {s.name_of(e.source.expert)}" if e.source.expert else ""
            lines.append(f"source ({e.source.origin}{who}): “{e.source.quote}”")
        if ents:
            lines.append("about: " + ", ".join(ents))
        card(f"{html.escape(e.id)} <code>{kind}</code>", "<br>".join(md_html(x) for x in lines if x))
