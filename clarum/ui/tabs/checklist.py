"""Checklist: what still blocks the rulebook, found by code."""
from __future__ import annotations

import html

import streamlit as st

from ...interview import Session, blocking_issues
from ..widgets import plain


def render(s: Session) -> None:
    blocking = blocking_issues(s)
    st.caption(f"{len(blocking)} blocking. checked by code, not by the model. the interview ends when nothing blocks.")
    if not s.issues:
        st.markdown("nothing to report." if s.workflow.decisions else "nothing to check yet.")
    for i in s.issues:
        sev = i["severity"]
        st.markdown(f"<div class='cl-issue {sev}'><b>{'blocking' if sev == 'blocking' else 'warning'}</b> &nbsp;"
                    f"{html.escape(i['message'])}</div>", unsafe_allow_html=True)
        if i.get("example"):
            plain(i["example"])
    if s.stats:
        st.caption(f"{s.stats.get('samples', 0)} generated boundary cases per decision.")
