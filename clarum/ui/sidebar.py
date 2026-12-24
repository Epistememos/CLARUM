"""The sidebar: pages, recent workflows and their actions, the budget row, and the settings window."""
from __future__ import annotations

import streamlit as st

from .. import storage
from ..config import PRICES
from ..deployment import registry
from ..export.bundle import export_all
from ..interview import Session, refresh_analysis, skip_phase
from ..lifecycle import PHASE_LABEL
from . import art, state
from .components import session_list


def _recent_items(sessions: list[dict]) -> list[dict]:
    """The sidebar's recents: most recently active first (storage already sorts them)."""
    return [{"id": x["id"], "title": x["title"], "phase": PHASE_LABEL[x["phase"]], "complete": x["phase"] == "complete",
             "live": registry.live_version(x["id"])} for x in sessions]


def _budget_row(s: Session) -> dict:
    """With a workflow open: its cost against its budget. Otherwise: the total."""
    if state.page() != state.WORKFLOW:
        total = storage.usage()
        return {"cost": f"${total['spent']:.3f} spent", "share": 0,
                "sub": f"across {total['workflows']} workflow{'s' if total['workflows'] != 1 else ''}"}
    spent, budget = s.ledger.total, s.settings.budget_usd
    return {"cost": f"${spent:.3f} of ${budget:.2f}", "share": spent / budget if budget else 1.0,
            "sub": f"{s.settings.model.removeprefix('claude-')} · {s.settings.effort} effort"}


def _run_action(session_id: str, action: str) -> None:
    s = state.open_session(session_id)
    if action == "recheck":
        refresh_analysis(s)
        s.say("Checks re-run.", "system")
    elif action == "skip":
        skip_phase(s)
    elif action == "export":
        if not s.workflow.decisions:
            s.say("Nothing to export yet: the rulebook has no decisions.", "system")
        else:
            st.session_state.exports = export_all(s)
            st.session_state.exports_for = s.id
    storage.save(s)


@st.dialog("settings")
def _settings_dialog() -> None:
    s = state.current()
    cfg = s.settings
    before = cfg.model_dump()
    c1, c2 = st.columns(2)
    cfg.user_mode = c1.radio("Expert", ["non_technical", "technical"], index=["non_technical", "technical"].index(cfg.user_mode),
                             format_func=lambda v: "Non-technical" if v == "non_technical" else "Technical")
    cfg.domain = c2.radio("Domain", ["compliance", "operations"], index=["compliance", "operations"].index(cfg.domain),
                          format_func=str.capitalize)
    models = list(PRICES)
    cfg.model = c1.selectbox("Interviewer model", models, index=models.index(cfg.model) if cfg.model in models else 0)
    cfg.tester_model = c2.selectbox("Tester model", models, index=models.index(cfg.tester_model) if cfg.tester_model in models else 0)
    cfg.effort = c1.select_slider("Effort", ["low", "medium", "high"], value=cfg.effort)
    cfg.budget_usd = c2.number_input("Budget per interview (USD)", min_value=0.05, value=float(cfg.budget_usd), step=0.25)
    cfg.max_suggestions = st.slider("Best-practice suggestions", 0, 10, cfg.max_suggestions)
    cfg.mask_pii = st.checkbox("Mask personal data", cfg.mask_pii)
    cfg.web_search = st.checkbox("Web search for best practices", cfg.web_search)
    cfg.use_fallbacks = st.checkbox("Refusal fallback", cfg.use_fallbacks)
    if s.transcript and cfg.model_dump() != before:
        storage.save(s)  # only when a setting really changed: viewing never reorders the list
    st.caption("these settings apply to the next workflow you start." if not s.transcript else
               "these settings belong to the open workflow. a new workflow starts with the defaults.")
    if st.button("done", type="primary"):
        st.rerun()


def render(sessions: list[dict]) -> None:
    s = state.current()
    is_open = state.page() == state.WORKFLOW and any(x["id"] == s.id for x in sessions)
    with st.sidebar:
        # assets/sidebar.js calls the workflows page "manage"
        view = "manage" if state.page() == state.WORKFLOWS else state.page()
        clicked = session_list(_recent_items(sessions), s.id if is_open else None, _budget_row(s), art.ivy_hanging("46%"), view=view)
        if clicked.manage:
            state.go(state.WORKFLOWS)
        if clicked.home:
            state.go(state.HOME)
        if clicked.new:
            state.close_session()
            state.go(state.WORKFLOW)
        if clicked.open:
            state.go_to_session(clicked.open)
        if clicked.action:
            with st.spinner("working..."):
                _run_action(clicked.action["id"], clicked.action["action"])
            state.go(state.WORKFLOW)
        if clicked.settings:
            _settings_dialog()
