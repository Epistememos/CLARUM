"""The first page: who is working?"""
from __future__ import annotations

import streamlit as st

from ... import users
from .. import state, theme
from ..widgets import drawing, markup


def render() -> None:
    _, middle, side = st.columns([0.6, 3, 2], vertical_alignment="center")
    with side:
        drawing(theme.svg("rose_vine", "62%"))
    with middle:
        everyone = users.everyone()
        markup("<h1 class='cl-title'>who is working?</h1><div class='cl-lede cl-login'>what you say in an interview is recorded "
               "under your name, so colleagues know whose rule it is.</div>")
        if everyone:
            _sign_in(everyone)
        with st.expander("new account", expanded=not everyone):
            _create()


def _sign_in(everyone: list[users.User]) -> None:
    by_id = {u.id: u for u in everyone}
    chosen = st.pills("account", list(by_id), format_func=lambda i: by_id[i].name, key="login_user", label_visibility="collapsed")
    if not chosen:
        return
    user = by_id[chosen]
    with st.form("sign_in", border=False):
        password = st.text_input("password", type="password") if user.password else ""
        if st.form_submit_button(f"sign in as {user.name}", type="primary"):
            token = users.sign_in(user.id, password)
            if token:
                state.signed_in(token)
            st.error("wrong password.")


def _create() -> None:
    with st.form("create", border=False):
        name = st.text_input("name")
        area = st.text_input("what you know best (optional)", placeholder="travel policy, payroll, supplier contracts...")
        password = st.text_input("password (optional)", type="password")
        if st.form_submit_button("create account", type="primary"):
            try:
                user = users.create(name, area, password)
            except ValueError as e:
                st.error(f"{e}.")
                return
            state.signed_in(users.sign_in(user.id, password))
