"""Your workflows: one card each, from interview to live, with the outbox and the connections."""
from __future__ import annotations

import html

import streamlit as st

from ... import lifecycle, storage
from ...actions import google, outbox
from ...deployment import registry
from ...interview import Session
from .. import state
from ..widgets import markup, notice
from . import connections, outbox as outbox_view
from .dialogs import aip_dialog, api_dialog, delete_dialog, run_dialog


def render(sessions: list[dict]) -> None:
    mine = {x["id"] for x in sessions}
    markup("<div class='cl-steps'><span class='now'>workflows</span></div><h1 class='cl-title'>your workflows</h1>"
           "<div class='cl-lede'>take each workflow from interview to live: answer what is left, approve its tests, "
           "deploy it, then run it. nothing leaves CLARUM until you confirm.</div>")
    notice(state.pop_notice())
    view = _pick_view(sessions, mine)
    if view == "outbox":
        outbox_view.render(mine)
    elif view == "connections":
        connections.render()
    else:
        _cards(sessions)


def _pick_view(sessions: list[dict], mine: set[str]) -> str:
    waiting = len(outbox.pending([r for r in outbox.recent() if r.workflow_id in mine]))
    labels = {"workflows": f"workflows · {len(sessions)}", "outbox": f"outbox · {waiting}" if waiting else "outbox",
              "connections": f"connections · {'google on' if google.signed_in() else 'google off'}"}
    if "wf_tab_next" in st.session_state:  # asked for by the run window: a control's value can only be set before it is drawn
        st.session_state.wf_tab = st.session_state.pop("wf_tab_next")
    return st.segmented_control("view", list(labels), format_func=labels.get, key="wf_tab", default="workflows",
                                label_visibility="collapsed") or "workflows"


def _cards(sessions: list[dict]) -> None:
    if not sessions:
        st.caption("no workflow yet: start one with new workflow in the sidebar.")
    for x in sessions:
        try:
            s = storage.load(x["id"])
        except Exception:  # a damaged file must not hide the others
            continue
        _card(x["title"], s)


def _track(steps: list[lifecycle.Step]) -> str:
    now = next((i for i, step in enumerate(steps) if not step.done), len(steps))
    out = []
    for i, step in enumerate(steps):
        cls = "done" if step.done else "now" if i == now else "todo"
        out.append(f"<span class='st {cls}'><i></i>{step.name}<em>{html.escape(step.detail)}</em></span>")
    return "<div class='cl-track'>" + "<b></b>".join(out) + "</div>"


def _card(title: str, s: Session) -> None:
    p = lifecycle.progress(s, state.checks(s))
    with st.container(key=f"card_{s.id}"):
        left, button, menu = st.columns([6, 1.5, 0.45], vertical_alignment="center")
        with left:
            if st.button(title, key=f"open_{s.id}", type="tertiary", help="open this workflow"):
                state.go_to_session(s.id)
            markup(_track(p.steps))
        if button.button(p.next.label, key=f"next_{s.id}", type="primary", width="stretch"):
            _take_next_step(p.next, s.id, title)
        with menu.popover("", icon=":material/more_horiz:", width="stretch"):
            _menu(p, s.id, title)
        markup(f"<div class='cl-why'>{html.escape(p.next.why)}</div>")


def _take_next_step(step: lifecycle.NextStep, sid: str, title: str) -> None:
    if step.kind == "run":
        run_dialog(sid, title)
    elif step.kind == "deploy":
        try:
            m = lifecycle.deploy(sid)
            state.notify(f"{m['name']} v{m['version']} is live.")
        except registry.DeployError as e:
            state.notify(f"not deployed: {e}")
        st.rerun()
    else:
        state.open_session(sid)
        state.change(lifecycle.reopen_for_open_items)
        state.go(state.WORKFLOW)


def _menu(p: lifecycle.Progress, sid: str, title: str) -> None:
    is_live = p.live is not None
    if st.button("open", key=f"o2_{sid}", width="stretch"):
        state.go_to_session(sid)
    if is_live:
        if p.next.kind != "run" and st.button(f"run v{p.live}", key=f"run_{sid}", width="stretch"):
            run_dialog(sid, title)
        if st.button("use the api", key=f"api_{sid}", width="stretch"):
            api_dialog(sid)
        if st.button("use in palantir aip", key=f"aip_{sid}", width="stretch"):
            aip_dialog(sid)
    for v in reversed(p.versions):
        if v != p.live and st.button(f"make v{v} live", key=f"back_{sid}_{v}", width="stretch"):
            registry.set_live(sid, v)
            state.notify(f"{title}: v{v} is live.")
            st.rerun()
    if is_live and st.button("stop answering", key=f"stop_{sid}", width="stretch"):
        registry.set_live(sid, None)
        state.notify(f"{title} no longer answers requests.")
        st.rerun()
    if st.button("delete workflow", key=f"del_{sid}", width="stretch", disabled=is_live,
                 help="stop answering first" if is_live else None):
        delete_dialog(sid, title)
