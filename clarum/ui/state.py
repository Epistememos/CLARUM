"""What the page remembers between reruns: the open workflow, the current page, one-time notices."""
from __future__ import annotations

import streamlit as st

from .. import storage, users
from ..actions import google
from ..deployment.checks import Checks, run_checks
from ..interview import Expert, Session
from ..llm.client import BudgetExceeded, LLMError

HOME, WORKFLOWS, WORKFLOW = "home", "workflows", "workflow"  # the pages


# ---- who is using it ----------------------------------------------------------------------------

COOKIE = "clarum"


def me() -> users.User | None:
    """The signed-in user: from this page, or from the browser's cookie after a reload."""
    if "token" not in st.session_state:
        st.session_state.token = st.context.cookies.get(COOKIE, "")
    return users.by_token(st.session_state.token)


def signed_in(token: str) -> None:
    st.session_state.token = token
    st.rerun()


def sign_out() -> None:
    users.sign_out(st.session_state.token)
    st.session_state.clear()
    st.session_state.token = ""  # the cookie this page was opened with is no longer valid
    st.rerun()


def as_expert(user: users.User) -> Expert:
    return Expert(id=user.id, name=user.name, area=user.area)


# ---- the open workflow ------------------------------------------------------------------------

def _blank() -> Session:
    user = as_expert(me())
    return Session(owner=user.id, people=[user])


def current() -> Session:
    s = st.session_state.get("session")
    if not isinstance(s, Session):  # none yet, or made by the code from before an update of the running app
        try:
            s = storage.load(s.id) if s is not None else _blank()
        except FileNotFoundError:  # it was never saved: nothing was said yet
            s = _blank()
        st.session_state.session = s
    return s


def open_session(session_id: str) -> Session:
    if current().id != session_id:
        st.session_state.session = storage.load(session_id)
        st.session_state.pop("graph_sel", None)
    return current()


def close_session() -> None:
    """Leave the open workflow. A blank one stays, with the settings already chosen for it."""
    if current().transcript:
        st.session_state.session = _blank()


def refresh() -> None:
    """Start of every run: show what colleagues saved meanwhile. What was clicked or typed on the outdated page
    is then not applied (see change), because it may answer a question that is no longer asked."""
    s = current()
    st.session_state.outdated = bool(s.transcript) and storage.revision(s.id) > s.revision
    if st.session_state.outdated:
        st.session_state.session = storage.load(s.id)


def change(fn, *args, spinner: str = "working...", said: str = ""):
    """Do one step on the open workflow and save it. Returns what fn returns: the reasons, when it refuses.

    The step works on a copy that replaces the open workflow only once it is saved, so a step that is interrupted, or
    that a colleague's change overtakes, leaves nothing half done. `said` is what the user typed, given back if so.
    """
    s = current()
    try:
        with storage.editing(s.id, me().name), st.spinner(spinner):
            if st.session_state.get("outdated"):
                raise storage.Stale("a colleague changed this workflow just now")
            work = s.model_copy(deep=True)
            work.speaker = me().id
            refused = None
            try:
                refused = fn(work, *args)
            except BudgetExceeded as e:
                work.say(str(e), "system")
            except LLMError as e:
                work.say(f"Error: {e}", "system")
            if isinstance(refused, list) and refused:
                return refused
            if work.transcript:
                storage.save(work)
            st.session_state.session = work
            return refused
    except storage.Busy as e:
        why = f"{e} is working on this workflow right now"
    except storage.Stale as e:
        why = str(e)
    notify(f"{why}: nothing was sent. " + (f"you had written: {said}" if said else "have a look, then try again."))
    return []


def act(fn, *args, spinner: str = "thinking...", said: str = "") -> None:
    """change(), then show the result."""
    change(fn, *args, spinner=spinner, said=said)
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
    """Shown once, at the top of the page, on the next run."""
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
