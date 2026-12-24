"""Log: refused changes, every change to the rulebook, and every model call."""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from ...interview import Session
from ...rulebook.ir import CERTAINTY_HELP
from ..widgets import section, table


def render(s: Session) -> None:
    if s.last_errors:
        st.markdown("<div class='cl-issue blocking'><b>refused</b> &nbsp;changes refused by the guardrails on the last turn:<br>"
                    + "<br>".join(html.escape(e) for e in s.last_errors) + "</div>", unsafe_allow_html=True)
    section("changes")
    if s.changelog:
        table(pd.DataFrame([{"turn": c.turn, "version": c.version, "by": s.name_of(c.who) if c.who and c.by == "expert" else c.by, "op": c.op, "kind": c.kind,
                             "id": c.id, "reason": c.reason} for c in reversed(s.changelog)]))
    section(f"cost &nbsp; ${s.ledger.total:.4f}")
    if s.ledger.calls:
        table(pd.DataFrame([c.model_dump() for c in s.ledger.calls]))
    st.caption(" · ".join(f"{k}: {v}" for k, v in CERTAINTY_HELP.items()))
