"""The outbox: the results of each run, and what it asks for, waiting for a person."""
from __future__ import annotations

import html
from pathlib import Path

import pandas as pd
import streamlit as st

from ...actions import outbox
from ...actions.google import Tools
from ...actions.outbox import Action, Run
from .. import state
from ..widgets import markup, table

SHOWN = 500  # rows of a run shown on the page; the download has them all
KIND = {"report": "report", "draft": "draft", "send": "send", "writeback": "write back"}


def render(mine: set[str]) -> None:
    runs = [r for r in outbox.recent() if r.workflow_id in mine and (r.actions or outbox.results_file(r.id).exists())]
    if not runs:
        st.caption("no run yet. each run puts its results here, and what its rulebook asks for: reports, drafts, sending, writing "
                   "results back. nothing leaves until you click.")
        return
    tools = state.google_tools()
    for i, run in enumerate(runs):
        _run(run, tools, newest=i == 0)


def _needs_google(a: Action, tools: Tools | None) -> bool:
    return a.kind == "draft" and tools is None  # a report falls back to a file here


def _run(run: Run, tools: Tools | None, newest: bool) -> None:
    waiting = [a for a in run.actions if a.status == "pending"]
    head = f"{run.workflow} v{run.version} · {run.source} · {run.started.replace('T', ' ')} · {run.rows} rows ({run.counts_text})"
    with st.expander(head + (f" · {len(waiting)} waiting" if waiting else " · done" if run.actions else ""), expanded=bool(waiting) or newest):
        _results(run)
        free = [a for a in waiting if not a.needs_confirm and not _needs_google(a, tools)]
        if free and st.button(f"create all {len(free)} reports and drafts", key=f"all_{run.id}"):
            for a in free:
                outbox.do(run, a.id, tools)
            st.rerun()
        for a in run.actions:
            with st.container(key=f"act_{a.id}"):
                _action(run, a, tools)


@st.cache_data(max_entries=24, show_spinner=False)
def _table(path: str) -> pd.DataFrame:
    """A run's results never change once written."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, nrows=SHOWN)


def _results(run: Run) -> None:
    path = outbox.results_file(run.id)
    if not path.exists():
        return
    table(_table(str(path)))
    note, button = st.columns([5, 1.4], vertical_alignment="center")
    if run.rows > SHOWN:
        note.caption(f"the first {SHOWN} of {run.rows} rows. the download has all of them.")
    button.download_button("download csv", lambda: b"\xef\xbb\xbf" + path.read_bytes(),  # the mark makes Excel read accents
                           f"results_{run.id}.csv", "text/csv", key=f"csv_{run.id}", width="stretch", on_click="ignore")


def _action(run: Run, a: Action, tools: Tools | None) -> None:
    kind, title, status, button = st.columns([0.8, 4.2, 2.6, 1.4], vertical_alignment="center")
    with kind:
        markup(f"<span class='cl-tag {'confirm' if a.needs_confirm else ''}'>{KIND[a.kind]}</span>")
    title.markdown(html.escape(a.title))
    with status:
        _status(a)
    if a.status == "pending":
        with button:
            _confirm(run, a, tools) if a.needs_confirm else _create(run, a, tools)
    if a.kind == "report" and a.status != "cancelled":
        with st.expander("preview"):
            st.markdown(a.preview["body"])


def _status(a: Action) -> None:
    if a.status == "cancelled":
        st.markdown("cancelled")
    elif a.status != "done":
        markup(f"<span class='cl-why'>{html.escape(a.error) if a.error else 'waiting'}</span>")
    elif a.result.startswith("http"):
        markup(f"<a href='{html.escape(a.result)}' target='_blank'>open</a> · done")
    elif a.result.endswith(".md") and Path(a.result).exists():
        st.download_button("download .md", Path(a.result).read_bytes(), Path(a.result).name, key=f"dl_{a.id}")
    else:
        st.markdown(f"done · {html.escape(a.result[:40])}")


def _create(run: Run, a: Action, tools: Tools | None) -> None:
    blocked = _needs_google(a, tools)
    if st.button("create", key=f"do_{a.id}", type="primary", width="stretch", disabled=blocked,
                 help="connect google first" if blocked else None):
        outbox.do(run, a.id, tools)
        st.rerun()


def _confirm(run: Run, a: Action, tools: Tools | None) -> None:
    """Sending and writing back: show exactly what will happen, then ask."""
    with st.popover("confirm", width="stretch"):
        p = a.preview
        if a.kind == "send":
            st.markdown(f"send to **{html.escape(p.get('to', ''))}**: *{html.escape(p['subject'])}*")
            st.text(p["body"])
        else:
            st.markdown(f"write {p.get('results', len(p['values']) - 1)} results into range **{p['range']}** of the sheet "
                        "(two new columns to the right of the data).")
            st.dataframe(pd.DataFrame(p["values"][1:6], columns=p["values"][0]), hide_index=True)
        if st.button("confirm: " + KIND[a.kind], key=f"ok_{a.id}", type="primary", width="stretch"):
            outbox.do(run, a.id, tools, confirmed=True)
            st.rerun()
        if st.button("cancel", key=f"no_{a.id}", width="stretch"):
            outbox.cancel(run, a.id)
            st.rerun()
