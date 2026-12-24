"""Rulebook: the readable text, and the message and report templates the expert saves."""
from __future__ import annotations

import json

import streamlit as st

from ... import storage
from ...interview import Session, draft_messages, draft_reports, save_message, save_report
from ...rulebook.render import rulebook_markdown
from .. import state
from ..widgets import plain, section


def render(s: Session) -> None:
    wf = s.workflow
    if not wf.decisions and not wf.inputs:
        st.caption("the rulebook is written here as the interview goes.")
        return
    st.markdown(rulebook_markdown(wf))
    if s.settings.user_mode == "technical":
        with st.expander("formal model"):
            plain(json.loads(wf.model_dump_json()))
    _messages(s)
    if wf.decisions:
        _reports(s)


def _messages(s: Session) -> None:
    wf = s.workflow
    finals = wf.final_outcomes()
    if not finals:
        return
    section("messages")
    st.caption("what to send once a result is decided. the rules decide; the message only follows. "
               "use {column} for a value of the case, {reasons} for why it was decided.")
    if st.button("draft messages with claude", disabled=s.question is not None):
        state.act(draft_messages, spinner="drafting...")
    by_id = {o.id: o for o in wf.outcomes}
    for oid in finals:
        o = by_id.get(oid)
        if o is None:
            continue
        draft = s.message_drafts.get(oid)
        saved = o.message
        cur = draft or (saved.model_dump() if saved else {"to": "", "subject": "", "body": ""})
        status = "draft, not saved" if draft else ("saved" if saved else "no message")
        with st.expander(f"{oid} · {status}", expanded=bool(draft)):
            if draft and draft.get("why"):
                st.caption(draft["why"])
            with st.form(f"msg_{oid}"):
                to = st.text_input("to", cur.get("to", ""))
                subject = st.text_input("subject", cur.get("subject", ""))
                body = st.text_area("body", cur.get("body", ""), height=160)
                if st.form_submit_button("save message"):
                    errs = save_message(s, oid, to, subject, body)
                    if errs:
                        st.error("; ".join(errs))
                    else:
                        storage.save(s)
                        st.rerun()


def _reports(s: Session) -> None:
    wf = s.workflow
    section("reports")
    st.caption("the reports this workflow produces, if any: one per run of a sheet or file, or one per case. "
               "code fills every figure. run reports: {total}, {count:result}, {percent:result}, {sum:value}, "
               "{cases:result}, {outcomes}. case reports: any value, {outcome}, {reasons}. both: {date}, {workflow}.")
    if st.button("draft reports with claude", disabled=s.question is not None):
        state.act(draft_reports, spinner="drafting...")
    results = [o.id for o in wf.outcomes]
    shown = {r.id: ("saved", r.model_dump()) for r in wf.reports}
    shown.update({rid: ("draft, not saved", d) for rid, d in s.report_drafts.items()})
    for rid, (status, cur) in list(shown.items()) + [("", ("new", {}))]:
        with st.expander(f"{rid} · {status}" if rid else "add a report", expanded=status.startswith("draft")):
            if cur.get("why"):
                st.caption(cur["why"])
            with st.form(f"rep_{rid or 'new'}"):
                f1, f2 = st.columns([1, 2])
                name = f1.text_input("name", rid, disabled=bool(rid))
                title = f2.text_input("title", cur.get("title") or "")
                f3, f4, f5 = st.columns([1, 2, 2])
                scope = f3.radio("one per", ["run", "case"], index=1 if cur.get("scope") == "case" else 0, horizontal=True)
                outs = f4.multiselect("for results (case reports)", results, [o for o in (cur.get("outcomes") or []) if o in results])
                audience = f5.text_input("for whom", cur.get("audience") or "")
                body = st.text_area("body (markdown)", cur.get("body") or "", height=180)
                if st.form_submit_button("save report"):
                    errs = save_report(s, rid or name, title, scope, outs, audience, body)
                    if errs:
                        st.error("; ".join(errs))
                    else:
                        storage.save(s)
                        st.rerun()
