"""Chat: the interview as a transcript, the question's options, and the step buttons."""
from __future__ import annotations

import html

import streamlit as st

from ...interview import Message, Session, approve_round, handle_expert_message, run_test_round, start_best_practices
from ...interview.traces import change_lines
from .. import people, state, theme
from ..components import autoscroll
from ..widgets import drawing, md_html


def render(s: Session) -> None:
    _, mid, _ = st.columns([1, 14, 1])
    with mid:
        box = st.container(height=520, border=False, key="cc_log")
        with box:
            if not s.transcript:
                drawing(theme.svg("flame_lily", "84px", "margin:1.2rem 0 .6rem 0"))
                st.markdown(
                    "<div class='cc-empty'>describe the workflow in your own words: what starts it, "
                    "what you check, the thresholds, what you decide and what happens next.<br>write everything you know. "
                    "i will ask one question at a time until nothing is left to interpretation.<br>or talk with an expert in the call tab.</div>", unsafe_allow_html=True)
            else:
                st.markdown(transcript_html(s), unsafe_allow_html=True)
        autoscroll("cc_log", len(s.transcript))
        people.disagreements(s)
        q = s.question
        if q:
            people.asked_to(s)
            if q.why:
                st.markdown(f"<div class='cc-why'><span>⎿</span>{html.escape(q.why)}</div>", unsafe_allow_html=True)
            if q.options:
                with st.container(key="cc_opts"):
                    for k, opt in enumerate(q.options):
                        if st.button(f"{k + 1}. {opt}", key=f"opt_{s.turn}_{k}", width="stretch"):
                            state.act(handle_expert_message, opt, said=opt)
            people.pass_on(s)
        # the step buttons wait until the open question is answered
        if s.phase == "best_practices" and q is None:
            if st.button("look for best practices i did not mention", type="primary", width="stretch"):
                state.act(start_best_practices, spinner="searching...")
        if s.phase in ("testing", "complete") and q is None:
            b1, b2 = st.columns(2)
            if b1.button("run a test round", type="primary" if s.phase == "testing" else "secondary", width="stretch"):
                state.act(run_test_round, spinner="writing cases, running the code, comparing...")
            if s.test_runs and s.phase == "testing" and b2.button("approve as regression suite", width="stretch"):
                state.act(approve_round)
        placeholder = {"intake": "describe your workflow...", "complete": "anything to change?"}.get(s.phase, "your answer...")
        text = st.chat_input(placeholder)
        if text:
            state.act(handle_expert_message, text, said=text)


def _legacy_traces(s: Session) -> list:
    """Sessions recorded before traces existed: rebuild the rulebook-update steps from the change log."""
    by_turn: dict[int, list] = {}
    for c in s.changelog:
        by_turn.setdefault(c.turn, []).append(c)
    out, done = [], set()
    for m in s.transcript:
        t = m.turn
        if m.role != "expert" and t in by_turn and t not in done:
            done.add(t)
            lines = change_lines(by_turn[t], by_turn[t][0].version - 1, by_turn[t][-1].version)
            out.append(Message(role="trace", kind="action", text="update rulebook", detail=lines, turn=t))
        out.append(m)
    return out


def transcript_html(s: Session) -> str:
    msgs = s.transcript if any(m.role == "trace" for m in s.transcript) else _legacy_traces(s)
    rows, several = [], len({m.author for m in msgs if m.author}) > 1 or len(s.people) > 1
    for m in msgs:
        if m.role == "expert":
            who = f"<span class='cc-who'>{html.escape(s.name_of(m.author))}</span>" if several and m.author else ""
            rows.append(f"<div class='cc-row cc-user'><span class='cc-gt'>&gt;</span><div class='cc-body'>{who}{md_html(m.text)}</div></div>")
        elif m.role == "clarum":
            rows.append(f"<div class='cc-row'><span class='cc-dot say'>●</span><div class='cc-body'>{md_html(m.text)}</div></div>")
        elif m.role == "system":
            rows.append(f"<div class='cc-row'><span class='cc-dot note'>●</span><div class='cc-body cc-note'>{md_html(m.text)}</div></div>")
        else:
            kind = m.kind or "action"
            out = "".join(f"<div class='cc-out {kind}'>{'⎿' if i == 0 else '&nbsp;'}&nbsp; {html.escape(line)}</div>"
                          for i, line in enumerate(m.detail))
            rows.append(f"<div class='cc-row'><span class='cc-dot {kind}'>●</span><div class='cc-body'>"
                        f"<span class='cc-title {kind}'>{html.escape(m.text)}</span>{out}</div></div>")
    return "<div class='cc-log'>" + "".join(rows) + "</div>"
