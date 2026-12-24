"""What the page remembers between reruns: the open workflow, the current page, one-time notices."""
from __future__ import annotations

import streamlit as st

from .. import storage
from ..actions import google
from ..deployment.checks import Checks, run_checks
from ..interview import Session
from ..llm.client import BudgetExceeded, LLMError

HOME, WORKFLOWS, WORKFLOW = "home", "workflows", "workflow"  # the pages


# ---- the open workflow ------------------------------------------------------------------------

def current() -> Session:
    if "session" not in st.session_state:
        st.session_state.session = Session()
    return st.session_state.session


def open_session(session_id: str) -> Session:
    if current().id != session_id:
        st.session_state.session = storage.load(session_id)
        st.session_state.pop("graph_sel", None)
    return current()


def close_session() -> None:
    """Leave the open workflow. A blank one stays, with the settings already chosen for it."""
    if current().transcript:
        st.session_state.session = Session()


def act(fn, *args, spinner="thinking..."):
    """Run an interview step with error handling, then save and refresh."""
    s = current()
    try:
        with st.spinner(spinner):
            fn(s, *args)
    except BudgetExceeded as e:
        s.say(str(e), "system")
    except LLMError as e:
        s.say(f"Error: {e}", "system")
    storage.save(s)
    st.rerun()


# ---- which page ---------------------------------------------------------------------------------

def restore(sessions: list[dict]) -> None:
    """On the first run, open what the address asks for: ?session=<id> or ?view=workflows."""
    if "page" in st.session_state:
        return
    wanted = st.query_params.get("session")
    if wanted and any(x["id"] == wanted for x in sessions):
        st.session_state.session = storage.load(wanted)
        st.session_state.page = WORKFLOW
    else:
        st.session_state.page = WORKFLOWS if st.query_params.get("view") == "workflows" else HOME


def page() -> str:
    return st.session_state.page


def go(to: str) -> None:
    """Show another page now."""
    if to != WORKFLOW:
        close_session()
    st.session_state.page = to
    st.session_state.pop("graph_sel", None)
    st.rerun()


def go_to_session(session_id: str) -> None:
    open_session(session_id)
    go(WORKFLOW)


def sync_address() -> None:
    """The address follows the page, so a reload stays where you are."""
    s = current()
    want = {HOME: {}, WORKFLOWS: {"view": "workflows"}, WORKFLOW: {"session": s.id} if s.transcript else {}}[page()]
    if dict(st.query_params) != want:
        st.query_params.from_dict(want)


# ---- notices, and things worth keeping between reruns ----------------------------------------------

def notify(message: str) -> None:
    """Shown once, at the top of the workflows page, on the next run."""
    st.session_state.flash = message


def pop_notice() -> str:
    return st.session_state.pop("flash", "")


def checks(s: Session) -> Checks:
    """The deploy checks, run once per version of a workflow: they generate thousands of cases."""
    cache = st.session_state.setdefault("checks", {})
    key = (s.id, s.workflow.version)
    if key not in cache:
        cache[key] = run_checks(s.workflow)
    return cache[key]


def google_tools() -> google.Tools | None:
    """Google's MCP servers with the signed-in account, or None when Google is not connected."""
    if not google.signed_in():
        return None
    if "gtools" not in st.session_state:
        st.session_state.gtools = google.Tools()
    return st.session_state.gtools


def google_sign_out() -> None:
    google.sign_out()
    st.session_state.pop("gtools", None)
