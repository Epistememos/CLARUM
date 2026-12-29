"""Code: the compiled rulebook, tried on one record or on a file."""
from __future__ import annotations

import html
import json

import streamlit as st

from ... import lookups
from ...interview import Session
from ...rulebook import compiler, messages
from ...rulebook.ir import Workflow
from ..widgets import card, plain, read_table, section, table


def render(s: Session) -> None:
    wf = s.workflow
    if not wf.decisions:
        st.caption("the code appears once the rulebook has a decision.")
        return
    try:
        source = compiler.compile_workflow(wf)
        module = compiler.load(source)
    except Exception as e:
        st.error(f"cannot compile yet: {e}")
        return
    _one_record(wf, module)
    _file(wf, module)
    with st.expander("generated python code"):
        st.code(source, language=None)


def _one_record(wf: Workflow, module) -> None:
    section("try one record")
    example = {i.id: i.example or "" for i in wf.inputs if i.lookup is None}
    raw = st.text_area("Record (JSON)", json.dumps(example, indent=1), height=160)
    if st.button("Run"):
        try:
            record, found = lookups.fill(wf, json.loads(raw))
            plain(module.run(record) | ({"looked_up": found} if found else {}))
        except json.JSONDecodeError as e:
            st.error(f"invalid json: {e}")


def _file(wf: Workflow, module) -> None:
    section("run a file")
    st.caption("csv or excel, one row per case, columns named like the inputs.")
    up = st.file_uploader("Data file", type=["csv", "xlsx", "xls"])
    if up is None:
        return
    df = read_table(up)
    rows, found = map(list, zip(*(lookups.fill(wf, row) for row in df.to_dict("records")))) if len(df) else ([], [])
    results = [module.run(row) for row in rows]
    for i in wf.inputs:
        if i.lookup:
            df[i.id] = [row[i.id] for row in rows]
    if any(found):
        df["looked_up"] = [lookups.in_words(f) for f in found]
    df["outcome"] = [r["outcome"] if isinstance(r["outcome"], str) else json.dumps(r["outcome"]) for r in results]
    df["status"] = [r["status"] for r in results]
    df["explanation"] = [r["reason"] for r in results]
    table(df)
    filled = [messages.for_result(wf, r) for r in results]
    if any(filled):
        for part in ("to", "subject", "body"):
            df[f"message_{part}"] = [m[part] if m else "" for m in filled]
    st.download_button("download results (csv)", df.to_csv(index=False), "results.csv")
    if any(filled):
        section(f"messages to send &nbsp; {sum(1 for m in filled if m)}")
        st.caption("drafts from the templates you saved. review them before sending; the csv above has them too.")
        for k, m in enumerate(filled, 1):
            if m:
                body = html.escape(m["body"]).replace("\n", "<br>")
                card(f"row {k} · to {html.escape(m['to'])}", f"{html.escape(m['subject'])}<br><br>{body}")
