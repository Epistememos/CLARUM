"""CLARUM's app.   Run:  streamlit run app.py"""
from __future__ import annotations

import streamlit as st

from clarum import storage
from clarum.ui import components, sidebar, state, theme
from clarum.ui.pages import home, login, workflow, workflows
from clarum.ui.tabs import call

PAGES = {state.HOME: home, state.WORKFLOWS: workflows, state.WORKFLOW: workflow}

st.set_page_config(page_title="clarum", layout="wide", initial_sidebar_state="expanded")
theme.apply()
user = state.me()
components.cookie(state.COOKIE, st.session_state.token if user else "")
if user is None:
    login.render()
    st.stop()
# a workflow without people was made before there were accounts: everyone sees it
sessions = [x for x in storage.list_sessions() if not x["people"] or user.id in x["people"]]
state.restore(sessions)
state.refresh()
sidebar.render(sessions)
state.sync_address()
st.session_state.mine = {x["id"] for x in sessions}
call.banner(state.current())
PAGES[state.page()].render(sessions)
st.session_state.outdated = False  # a window opened on this run shows the latest version
