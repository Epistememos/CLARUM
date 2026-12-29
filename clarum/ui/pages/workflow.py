"""An open workflow: its header, the exported files if any, and its tabs."""
from __future__ import annotations

import html

import streamlit as st

from ... import storage
from ...call import live
from ...config import ROOT
from ...deployment import registry
from ...interview import Session
from ...lifecycle import PHASE_LABEL, PHASES
from .. import people, state, theme
from ..components import rotating_quote
from ..quotes import QUOTES
from ..tabs import call, chat, checklist, code, graph, log, rulebook, tests
from ..widgets import drawing, markup, notice


def render(sessions: list[dict]) -> None:
    s = state.current()
    people.watch(s)
    notice(state.pop_notice())
    _header(s)
    people.row(s)
    _exports(s)
    names = ["chat", "call", "rulebook", "checklist", "tests", "graph", "code", "log"]
    tab = dict(zip(names, st.tabs(names, key="workflow_tab", default="call" if live.running() and live.running().call.session_id == s.id else None)))
    for name, module in [("chat", chat), ("call", call), ("rulebook", rulebook), ("checklist", checklist), ("tests", tests)]:
        with tab[name]:
            module.render(s)
    with tab["graph"]:
        graph.render(s, {x["id"]: x["title"] for x in sessions})
    for name, module in [("code", code), ("log", log)]:
        with tab[name]:
            module.render(s)


def _header(s: Session) -> None:
    title = storage.display_title(s) if s.transcript else "new workflow"
    now = PHASE_LABEL[s.phase]
    trail = "".join(f"<span class='{'now' if PHASE_LABEL[p] == now else ''}'><i>/{k}</i>{PHASE_LABEL[p]}</span>"
                    for k, p in enumerate(PHASES, 1))
    if (live := registry.live_version(s.id)) is not None:
        trail += f"<span class='live'>live v{live}</span>"
    with st.container(key="cl_head"):
        left, right = st.columns([5, 2], vertical_alignment="bottom")
        with left:
            markup(f"<div class='cl-steps'>{trail}</div><h1 class='cl-title'>{html.escape(title)}</h1>")
            rotating_quote(QUOTES)  # a random line from a poet, erased and rewritten every 10 seconds
        with right:
            drawing(theme.svg("ivy_divider", "100%"), "right")


def _exports(s: Session) -> None:
    files = st.session_state.get("exports")
    if not files or st.session_state.get("exports_for") != s.id:
        return
    with st.container(key="exports"):
        e1, e2, e3, e4 = st.columns([2, 2, 4, 1])
        e1.download_button("download all (zip)", files["zip"].read_bytes(), files["zip"].name, width="stretch")
        e2.download_button("rulebook (pdf)", files["rulebook_pdf"].read_bytes(), "rulebook.pdf", width="stretch")
        folder = files["vault"].parent
        folder = folder.relative_to(ROOT).as_posix() if folder.is_relative_to(ROOT) else folder
        e3.caption(f"saved in {folder}/ with two obsidian vaults: this rulebook, and the shared ontology of all rulebooks.")
        if e4.button("close", width="stretch"):
            st.session_state.pop("exports", None)
            st.rerun()
