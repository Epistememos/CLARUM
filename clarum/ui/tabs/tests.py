"""Tests: the approved suite and the last test round."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from ...interview import Session, coverage_of
from ..theme import ACCENT
from ..widgets import plain, section, table


def render(s: Session) -> None:
    wf = s.workflow
    if wf.tests:
        st.markdown(f"regression suite: {len(wf.tests)} approved tests, model version {wf.version}.")
    if not s.test_runs:
        st.caption("no test round yet.")
    else:
        run = s.test_runs[-1]
        section(f"round {run.round}")
        st.markdown(run.summary)
        table(pd.DataFrame([{"case": c["name"], "kind": c["kind"], "tester": c["predicted_outcome"],
                             "code": c.get("actual_outcome"), "verdict": c.get("verdict"), "review": c.get("review"),
                             "rules": ", ".join(c.get("fired", []))} for c in run.cases]))
        fired, untested = coverage_of(s, run.cases)
        st.markdown(f"coverage: {len(fired)} of {len(fired) + len(untested)} rules exercised."
                    + (f" <span style='color:{ACCENT}'>not covered: {', '.join(untested)}</span>" if untested else ""),
                    unsafe_allow_html=True)
        for c in run.cases:
            with st.expander(f"{c['name']}  ({c.get('verdict', '')})"):
                plain({k: c.get(k) for k in ("record", "judgment_values", "predicted_outcome", "reasoning", "ambiguity",
                                             "actual_outcome", "actual_reason", "intended_outcome", "explanation",
                                             "fix_suggestion", "expert_answer")})
