"""Connections: Google, and the local API other programs can call."""
from __future__ import annotations

import streamlit as st

from ...actions import google
from ...deployment import api, registry
from .. import state
from ..widgets import markup, section


def render() -> None:
    section("google")
    with st.container(key="cl_google"):
        if google.signed_in():
            _google_connected()
        elif google.has_client():
            _google_sign_in()
        else:
            _google_setup()
    st.caption("through google's own mcp servers, with your sign-in. reports become docs in your drive, messages "
               "become gmail drafts; sending and changing a sheet wait for your confirm in the outbox.")
    section("local api")
    with st.container(key="cl_api"):
        _local_api()
    st.caption("for other programs: each live workflow answers POST /workflows/<id>/run. see use the api in its menu.")


def _status(on: bool, text: str) -> None:
    markup(f"<span class='cl-dot{' on' if on else ''}'></span>{text}")


def _google_connected() -> None:
    left, check, out = st.columns([4, 1, 1], vertical_alignment="center")
    with left:
        _status(True, "google connected: gmail, drive, docs and sheets.")
    if check.button("check tools", width="stretch"):
        state.notify(" · ".join(_tool_count(p) for p in google.SERVERS))
        st.rerun()
    if out.button("sign out", width="stretch"):
        state.google_sign_out()
        st.rerun()


def _tool_count(product: str) -> str:
    try:
        return f"{product}: {len(state.google_tools().list_tools(product))} tools"
    except Exception as e:
        return f"{product}: {type(e).__name__}: {str(e)[:120]}"


def _google_sign_in() -> None:
    left, button = st.columns([5, 1], vertical_alignment="center")
    with left:
        _status(False, "google not connected. signing in opens your browser once; the token stays on this computer.")
    if button.button("sign in with google", type="primary", width="stretch"):
        try:
            with st.spinner("waiting for you to finish in the browser..."):
                google.sign_in()
            state.notify("google connected.")
        except Exception as e:
            state.notify(f"google sign-in failed: {e}")
        st.rerun()


def _google_setup() -> None:
    _status(False, "google not set up. once: open google's "
                   f"<a href='{google.QUICK_SETUP}' target='_blank'>quick setup</a>, create a desktop oauth client "
                   "for an ai agent, download its json and add it here.")
    up = st.file_uploader("oauth client json", type=["json"], key="gclient", label_visibility="collapsed")
    if up is not None:
        try:
            google.save_client(up.getvalue())
        except ValueError as e:
            st.error(str(e))
        else:
            state.notify("oauth client saved. now sign in with google.")
            st.rerun()


def _local_api() -> None:
    running = api.status()
    left, button = st.columns([5, 1], vertical_alignment="center")
    with left:
        if running:
            _status(True, f"api running at <code>{api.url(running['port'])}</code>"
                          f" &nbsp;·&nbsp; {len(registry.live_workflows())} live workflow(s) answer there")
        else:
            _status(False, "api stopped. while it runs, other programs on this computer can send "
                           f"records to live workflows (port {api.DEFAULT_PORT}).")
    if running and button.button("stop api", width="stretch"):
        api.stop()
        st.rerun()
    if not running and button.button("start api", type="primary", width="stretch"):
        try:
            api.start()
        except registry.DeployError as e:
            state.notify(str(e))
        st.rerun()
