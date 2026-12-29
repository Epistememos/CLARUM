"""Home: a poem, usage over every workflow, and the graph of all rulebooks."""
from __future__ import annotations

import html

import streamlit as st

from ... import storage
from ...ontology import graph, store
from .. import state, theme
from ..graph_view import explore
from ..widgets import drawing, legend, markup, section

POEM = [  # "mimesis", written for clarum. the last stanza is set in blue.
    ["the child learns a word by watching a mouth.",
     "the hand learns a knot by watching a hand.",
     "the moth puts on the bark, the hoverfly the wasp,",
     "and half the meadow is pretending to be the other half."],
    ["we want what we see wanted.",
     "a thing is worth the eyes upon it;",
     "a fashion is one wish, copied until it runs,",
     "a market is a rumour that came to believe itself."],
    ["every craft is a copy that learned to stand:",
     "the apprentice at the elbow, the clerk at the ledger,",
     "the rule that began as one person's habit",
     "and outlived the person."],
    ["so we copy with care.",
     "we write the habit down, word by word,",
     "until the copy can stand without the hand,",
     "and the world, still imitating, turns."],
]


def render(sessions: list[dict]) -> None:
    usage, o = storage.usage({x["id"] for x in sessions}), store.load()
    assets = [e for e in o.in_use() if not o.is_category(e)]
    _poem()
    _usage(usage, o, assets)
    _rulebooks(sessions, usage, o, assets)


def _poem() -> None:
    left, right = st.columns([3, 1], vertical_alignment="center")
    with left:
        stanzas = "".join(f"<p class='{'blue' if i == len(POEM) - 1 else ''}'>" + "<br>".join(html.escape(l) for l in lines) + "</p>"
                          for i, lines in enumerate(POEM))
        markup(f"<div class='cl-steps'><span class='now'>mimesis</span></div><div class='cl-poem'>{stanzas}</div>")
    with right:
        drawing(theme.svg("rose_vine", "62%"))


def _usage(u: dict, o: store.Ontology, assets: list[str]) -> None:
    shared = [e for e in assets if len(o.rulebooks_for(e)) > 1]
    tiles = [(u["workflows"], f"rulebooks, {u['done']} done"), (u["rules"], "rules written down"),
             (u["answers"], "answers from experts"), (u["tests"], "approved regression tests"),
             (len(shared), f"shared assets, of {len(assets)}"), (f"${u['spent']:.2f}", f"spent over {u['calls']} model calls")]
    markup("<p class='cl-section'>usage</p><div class='cl-tiles'>"
           + "".join(f"<div class='cl-tile'><div class='num'>{html.escape(str(n))}</div><div class='cap'>{html.escape(c)}</div></div>"
                     for n, c in tiles) + "</div>")


def _rulebooks(sessions: list[dict], u: dict, o: store.Ontology, assets: list[str]) -> None:
    titles = {l.session_id: "a colleague's rulebook" for l in o.links} | {x["id"]: x["title"] for x in sessions}
    data = graph.graph_all(o, titles)
    section("all rulebooks")
    if not data["nodes"]:
        st.caption("no rulebook is mapped to the ontology yet. open one, then map it from its graph tab.")
        return
    mapped = len({l.session_id for l in o.links} & {x["id"] for x in sessions})
    legend("rulebook", "asset", "category", note=f" &nbsp;·&nbsp; {len(assets)} assets, {mapped} of {u['workflows']} rulebooks mapped")
    explore(data, o, state.current(), titles, key="graph_home", remember="home_sel", height=520, openable={x["id"] for x in sessions},
            hint="click a node to focus it: a flat map of what it connects to, each line named by its relationship. "
                 "click a neighbour to move on; esc, a click on empty space or back to 3d returns. drag to turn, scroll to zoom.")
