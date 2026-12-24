"""Working together: who is on the open workflow, what they disagree about, and seeing each other's changes."""
from __future__ import annotations

import html

import streamlit as st

from .. import storage, users
from ..interview import Session, add_expert, deciders, differences, pass_question, remove_expert, settle, withdraw
from . import state
from .widgets import markup


def watch(s: Session) -> None:
    """Look every few seconds whether a colleague saved something, and show it."""
    if s.transcript and len(s.people) != 1:
        _watch(s.id, s.revision)


@st.fragment(run_every=3)
def _watch(session_id: str, shown: int) -> None:
    if storage.revision(session_id) > shown:
        st.rerun(scope="app")
    if name := storage.editor(session_id):
        markup(f"<div class='cl-people'>{html.escape(name)} is working on this workflow...</div>")


# ---- people ---------------------------------------------------------------------------------------

def row(s: Session) -> None:
    if not s.transcript:
        return
    with st.container(key="people_row", horizontal=True, vertical_alignment="center"):
        if not s.people:
            text = "open to everyone: made before there were accounts."
        else:
            me = state.me().id
            text = "with " + ", ".join(f"<b>{html.escape('you' if p.id == me else p.name)}</b>"
                                       + (f" ({html.escape(p.area)})" if p.area else "") for p in s.people)
        markup(f"<div class='cl-people'>{text}</div>")
        if st.button("people", key="people"):
            _dialog()


@st.dialog("people on this workflow")
def _dialog() -> None:
    s, me = state.current(), state.me()
    for p in s.people:
        left, right = st.columns([4, 1], vertical_alignment="center")
        left.markdown(f"{html.escape(p.name)}" + (f", {html.escape(p.area)}" if p.area else "")
                      + (" · owner: has the last word" if p.id == s.owner else ""))
        if p.id != s.owner and me.id in (s.owner, p.id) and right.button("leave" if p.id == me.id else "remove", key=f"rm_{p.id}"):
            state.change(remove_expert, p.id)
            state.go(state.HOME) if p.id == me.id else st.rerun()
    others = {u.id: u for u in users.everyone() if u.id not in {p.id for p in s.people} | {me.id}}
    if not others:
        st.caption("nobody else to add. a colleague creates an account on the sign-in page first.")
        return
    chosen = st.multiselect("add", list(others), format_func=lambda i: others[i].name + (f", {others[i].area}" if others[i].area else ""))
    if not s.owner:
        st.caption("this workflow is open to everyone. adding someone makes you its owner and keeps it between you.")
    if st.button("add", type="primary", disabled=not chosen):
        state.change(lambda work: [add_expert(work, state.as_expert(others[i]), state.as_expert(me)) for i in chosen] and None)
        st.rerun()


# ---- the question -------------------------------------------------------------------------------------

def asked_to(s: Session) -> None:
    to = s.question.asked_to
    if to:
        mine = to == state.me().id
        markup("<div class='cl-people'>" + ("this question was passed to <b>you</b>." if mine else
               f"waiting for <b>{html.escape(s.name_of(to))}</b>. you can still answer it yourself.") + "</div>")


def pass_on(s: Session) -> None:
    others = [p for p in s.people if p.id not in (state.me().id, s.question.asked_to)]
    if not others:
        return
    with st.container(key="pass_on", horizontal=True, vertical_alignment="center"):
        markup("<div class='cl-people'>not your area? ask</div>")
        for p in others:
            if st.button(p.name, key=f"pass_{p.id}", help=p.area or None):
                state.act(pass_question, p.id, spinner="passing it on...")


# ---- disagreements ----------------------------------------------------------------------------------------

def disagreements(s: Session) -> None:
    me = state.me().id
    for d in s.workflow.disagreements:
        by, who = s.name_of(d.by), " and ".join(s.name_of(a) for a in d.against)
        with st.container(key=f"dis_{d.id}"):
            changes = "<br>".join(html.escape(x) for x in differences(d.before, d.after))
            markup(f"<div class='cl-dis'><b>{html.escape(by)}</b> wants to change what <b>{html.escape(who)}</b> settled in {d.element}."
                   f"<div class='chg'>{changes}</div><q>{html.escape(d.words)}</q></div>")
            if me in deciders(s, d):
                a, b, _ = st.columns([1.4, 1.4, 2])
                if a.button("accept the change", key=f"yes_{d.id}", type="primary", width="stretch"):
                    state.act(settle, d.id, True, spinner="applying...")
                if b.button("keep it as it is", key=f"no_{d.id}", width="stretch"):
                    state.act(settle, d.id, False, spinner="saving...")
            elif me == d.by:
                if st.button("withdraw it", key=f"back_{d.id}"):
                    state.act(withdraw, d.id, spinner="saving...")
            if me not in deciders(s, d):
                st.caption("waiting for " + " or ".join(s.name_of(x) for x in sorted(deciders(s, d))) + ".")
