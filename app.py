"""CLARUM's app.   Run:  streamlit run app.py"""
from __future__ import annotations


import streamlit as st

from clarum import storage
from clarum.ui import sidebar, state, theme
from clarum.ui.pages import home, workflow, workflows

PAGES = {state.HOME: home, state.WORKFLOWS: workflows, state.WORKFLOW: workflow}

st.set_page_config(page_title="clarum", layout="wide", initial_sidebar_state="expanded")
theme.apply()
sessions = storage.list_sessions()
state.restore(sessions)
sidebar.render(sessions)
state.sync_address()
PAGES[state.page()].render(sessions)
