"""The windows opened from a workflow's card: run it, call it from another program or from Palantir AIP, delete it."""
from __future__ import annotations

import html
import json

import pandas as pd
import streamlit as st

from ... import lifecycle, storage
from ...actions import google, outbox, sheets
from ...deployment import aip, api, registry
from .. import state
from ..widgets import markup, read_table, table


@st.dialog("run")
def run_dialog(sid: str, name: str) -> None:
    st.markdown(f"run **{html.escape(name)}** on a google sheet or a file. each row is decided by the live version; "
                "the results, and what the rulebook asks for, are then in the outbox.")
    url = st.text_input("google sheet (link)", placeholder="https://docs.google.com/spreadsheets/d/...",
                        disabled=not google.signed_in(), help=None if google.signed_in() else "connect google first (connections)")
    up = st.file_uploader("or a file (csv or excel)", type=["csv", "xlsx", "xls"])
    if st.button("run", type="primary", width="stretch"):
        try:
            if url.strip():
                rows, sheet = sheets.read(state.google_tools(), url)
                run, _ = outbox.start(sid, rows, "google sheet", sheet)
            elif up is not None:
                rows = read_table(up).fillna("").to_dict("records")
                run, _ = outbox.start(sid, rows, f"file {up.name}")
            else:
                st.error("give a sheet link or a file.")
                return
        except Exception as e:
            st.error(f"run failed: {e}")
            return
        waiting = f", and {len(run.actions)} action(s) wait for you" if run.actions else ""
        state.notify(f"ran {run.rows} rows ({run.counts_text}). the results are below{waiting}.")
        st.session_state.wf_tab_next = "outbox"
        st.rerun()


def _example_record(wf) -> dict:
    """A record to try: the first approved test case, otherwise the inputs' examples."""
    if wf.tests:
        return {k: v for k, v in wf.tests[0].record.items() if k not in {i.id for i in wf.inputs if i.lookup}}
    return {i.id: (i.example or (i.allowed_values[0] if i.allowed_values else "")) for i in wf.inputs if i.lookup is None}


@st.dialog("use the api", width="large")
def api_dialog(sid: str) -> None:
    s, info = storage.load(sid), registry.summary(sid)
    m = registry.manifest(sid, info["live"])
    running = api.status()
    url = f"{api.url(running['port'] if running else api.DEFAULT_PORT)}/workflows/{sid}/run"
    body = json.dumps(_example_record(s.workflow), ensure_ascii=False)
    markup(f"<div class='cl-why'>live v{info['live']} · deployed {html.escape(m['deployed'].replace('T', ' '))} · "
           f"{m['tests_passed']} tests passed · code sha256 {m['sha256'][:12]}"
           + ("" if running else " · the api is stopped: start it under connections") + "</div>")
    st.code(f"curl -X POST {url} -H \"Content-Type: application/json\" -d '{body}'", language="bash")
    st.code(f"Invoke-RestMethod -Method Post -Uri {url} -ContentType application/json -Body '{body}'", language="powershell")
    st.caption("several records at once: send {\"records\": [ ... ]}. the answer has the outcome, the reason, the computed "
               "values, and the message to send when a template is saved for that outcome.")
    recent = registry.runs(sid, last=8)
    if recent:
        table(pd.DataFrame([{**{k: v for k, v in r.items() if k != "looked_up"}, "at": r["at"].replace("T", " ")} for r in reversed(recent)]))


@st.dialog("use in palantir aip", width="large")
def aip_dialog(sid: str) -> None:
    version = registry.live_version(sid)
    try:
        _, wf = registry.load_version(sid, version)
        data = aip.package(sid, version)
    except registry.DeployError as e:
        st.error(str(e))
        return
    st.markdown(f"v{version} as a function an aip agent can call: the agent collects the facts, the rulebook decides. "
                "nothing is sent from here, you add the file to foundry yourself.")
    st.markdown("1. in foundry: new, repository, python functions\n"
                f"2. add `{aip.function_name(wf)}.py` from the download, and try it in live preview\n"
                "3. commit, then tag and release\n"
                "4. in aip chatbot studio or aip logic, add it as a function tool with this description:")
    st.code(aip.description(wf), language=None, wrap_lines=True)
    st.download_button("download for aip", data, f"aip_{aip.function_name(wf)}_v{version}.zip", "application/zip",
                       type="primary", width="stretch", on_click="ignore")


@st.dialog("delete workflow")
def delete_dialog(sid: str, title: str) -> None:
    st.markdown(f"delete **{html.escape(title)}**? its rulebook, chat, tests and deployed versions are removed. "
                "this cannot be undone.")
    c1, c2 = st.columns(2)
    if c1.button("delete", type="primary", width="stretch"):
        try:
            lifecycle.delete(sid)
            state.notify(f"deleted {title}.")
        except registry.DeployError as e:
            state.notify(f"not deleted: {e}")
        st.rerun()
    if c2.button("cancel", width="stretch"):
        st.rerun()
