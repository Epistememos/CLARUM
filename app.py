"""CLARUM: bare-minimum test UI.   Run:  streamlit run app.py"""
from __future__ import annotations

import io
import json

import pandas as pd
import streamlit as st

from clarum import compiler, engine, export, storage, testing
from clarum.config import PRICES
from clarum.ir import CERTAINTY_HELP
from clarum.llm import BudgetExceeded, LLMError
from clarum.render import rulebook_markdown

st.set_page_config(page_title="CLARUM", page_icon="📘", layout="wide")

PHASES = ["intake", "clarify", "best_practices", "testing", "test_review", "complete"]
PHASE_LABEL = {"intake": "1 · Describe", "clarify": "2 · Clarify", "best_practices": "3 · Best practices",
               "testing": "4 · Test round", "test_review": "4b · Review tests", "complete": "5 · Done"}
CERT_COLOR = {"confirmed": "#2E9E5B", "stated": "#3B82F6", "inferred": "#F59E0B", "suggested": "#DC2626"}


# ---- session handling ----------------------------------------------------------------

def current() -> engine.Session:
    if "session" not in st.session_state:
        st.session_state.session = engine.Session()
    return st.session_state.session


def act(fn, *args, spinner="Thinking..."):
    """Run an engine action with error handling, then save and refresh."""
    s = current()
    try:
        with st.spinner(spinner):
            fn(*args)
    except BudgetExceeded as e:
        s.say(str(e), "system")
    except LLMError as e:
        s.say(f"Error: {e}", "system")
    storage.save(s)
    st.rerun()


# ---- sidebar ---------------------------------------------------------------------------

with st.sidebar:
    st.title("📘 CLARUM")
    sessions = storage.list_sessions()
    labels = ["➕ New workflow"] + [f"{t} · {p} · {i}" for i, t, p in sessions]
    s = current()
    idx = next((k + 1 for k, (i, _, _) in enumerate(sessions) if i == s.id), 0)
    choice = st.selectbox("Session", labels, index=idx)
    if choice == labels[0] and idx != 0:
        st.session_state.session = engine.Session()
        st.rerun()
    elif choice != labels[0] and sessions[labels.index(choice) - 1][0] != s.id:
        st.session_state.session = storage.load(sessions[labels.index(choice) - 1][0])
        st.rerun()
    s = current()

    st.caption(" → ".join(f"**{PHASE_LABEL[p]}**" if p == s.phase else PHASE_LABEL[p] for p in PHASES if p != "test_review"))

    spent, budget = s.ledger.total, s.settings.budget_usd
    st.progress(min(spent / budget, 1.0) if budget else 1.0, text=f"Cost: ${spent:.3f} / ${budget:.2f}")

    with st.expander("Settings", expanded=s.phase == "intake"):
        cfg = s.settings
        cfg.user_mode = st.radio("Expert profile", ["non_technical", "technical"], index=["non_technical", "technical"].index(cfg.user_mode),
                                 format_func=lambda v: "Non-technical (plain language)" if v == "non_technical" else "Technical (ids, formulas)")
        cfg.domain = st.selectbox("Domain", ["compliance", "operations"], index=["compliance", "operations"].index(cfg.domain))
        models = list(PRICES)
        cfg.model = st.selectbox("Interviewer model", models, index=models.index(cfg.model) if cfg.model in models else 0)
        cfg.tester_model = st.selectbox("Tester model (independent reader)", models, index=models.index(cfg.tester_model) if cfg.tester_model in models else 0)
        cfg.effort = st.select_slider("Effort", ["low", "medium", "high"], value=cfg.effort)
        cfg.budget_usd = st.number_input("Budget per interview (USD)", min_value=0.05, value=float(cfg.budget_usd), step=0.25)
        cfg.max_suggestions = st.slider("Max best-practice suggestions", 0, 10, cfg.max_suggestions)
        cfg.mask_pii = st.checkbox("Mask personal data before sending to the LLM", cfg.mask_pii)
        cfg.web_search = st.checkbox("Use web search for best practices", cfg.web_search)
        cfg.use_fallbacks = st.checkbox("Server-side refusal fallback", cfg.use_fallbacks)
    if s.transcript:
        storage.save(s)  # keep settings changes

    c1, c2 = st.columns(2)
    if c1.button("Re-run checks", width="stretch"):
        engine.refresh_analysis(s)
        storage.save(s)
        st.rerun()
    if c2.button("Skip phase", width="stretch", disabled=s.phase == "complete"):
        engine.skip_phase(s)
        storage.save(s)
        st.rerun()

    st.divider()
    if st.button("📦 Export rulebook, code & graph", width="stretch", disabled=not s.workflow.decisions):
        try:
            st.session_state.exports = export.export_all(s)
        except Exception as e:
            st.error(f"Export failed: {e}")
    files = st.session_state.get("exports")
    if files and str(files["zip"]).find(s.id) >= 0:
        st.download_button("⬇ Everything (zip)", files["zip"].read_bytes(), files["zip"].name, width="stretch")
        st.download_button("⬇ Rulebook (PDF)", files["rulebook_pdf"].read_bytes(), "rulebook.pdf", width="stretch")
        st.caption(f"Obsidian vault: `{files['vault']}`")


# ---- main area -------------------------------------------------------------------------

left, right = st.columns([5, 6], gap="large")

with left:
    st.subheader(s.title if s.title != "New workflow" else "New workflow")
    box = st.container(height=560)
    with box:
        if not s.transcript:
            st.info("Describe the workflow in your own words: what triggers it, what you check, the thresholds, "
                    "what you decide and what happens in each case. Write everything you know, even if it is messy. "
                    "I will ask questions one at a time until nothing is ambiguous.")
        for m in s.transcript:
            avatar = {"expert": "🧑‍💼", "clarum": "📘", "system": "⚙️"}[m.role]
            with st.chat_message("user" if m.role == "expert" else "assistant", avatar=avatar):
                st.markdown(m.text)

    q = s.question
    if q:
        if q.why:
            st.caption(f"Why I ask: {q.why}")
        if q.options:
            cols = st.columns(min(len(q.options), 3))
            for k, opt in enumerate(q.options):
                if cols[k % len(cols)].button(opt, key=f"opt_{s.turn}_{k}", width="stretch"):
                    act(engine.handle_expert_message, s, opt)

    if s.phase == "best_practices" and q is None:
        if st.button("🔎 Find best practices I did not mention", type="primary", width="stretch"):
            act(engine.start_best_practices, s, spinner="Searching for best practices...")
    if s.phase in ("testing", "complete") and q is None:
        b1, b2 = st.columns(2)
        if b1.button("🧪 Run a test round", type="primary" if s.phase == "testing" else "secondary", width="stretch"):
            act(testing.run_test_round, s, spinner="Tester writes cases, code runs them, judge compares...")
        if s.test_runs and s.phase == "testing" and b2.button("✅ Approve round as regression suite", width="stretch"):
            testing.approve_round(s)
            storage.save(s)
            st.rerun()

    placeholder = {"intake": "Describe your workflow and all its rules...",
                   "complete": "Anything to change? (this reopens the workflow)"}.get(s.phase, "Your answer...")
    text = st.chat_input(placeholder)
    if text:
        act(engine.handle_expert_message, s, text)


def graph_dot(wf) -> str:
    from clarum.export import _refs
    lines = ["digraph G {", 'rankdir=LR; node [style="filled,rounded", shape=box, fontname="Helvetica", fontsize=10, fontcolor=white];']
    shapes = {"input": "ellipse", "term": "note", "derived": "box", "decision": "hexagon", "rule": "box", "judgment": "diamond", "outcome": "doubleoctagon"}
    for kind, e in wf.elements():
        nid = f"outcome_{e.id}" if kind == "outcome" else e.id
        lines.append(f'"{nid}" [label="{nid}", shape={shapes[kind]}, fillcolor="{CERT_COLOR[e.certainty]}"];')
    known = {(f"outcome_{e.id}" if k == "outcome" else e.id) for k, e in wf.elements()}
    for src, dsts in _refs(wf).items():
        for d in dsts:
            if d in known:
                lines.append(f'"{src}" -> "{d}";')
    for _, e in wf.elements():
        for d in e.derived_from:
            if d in known:
                lines.append(f'"{e.id}" -> "{d}" [style=dashed, color=gray];')
    lines.append("}")
    return "\n".join(lines)


with right:
    wf = s.workflow
    blocking = engine.blocking_issues(s)
    tabs = st.tabs(["📘 Rulebook", f"✅ Checklist ({len(blocking)})", "🧪 Tests", "🕸 Graph", "🐍 Code & run", "📜 Changes", "💰 Cost"])

    with tabs[0]:
        if not wf.decisions and not wf.inputs:
            st.caption("The rulebook appears here as the interview progresses.")
        else:
            st.markdown(rulebook_markdown(wf))
            if s.settings.user_mode == "technical":
                with st.expander("Formal model (JSON)"):
                    st.json(json.loads(wf.model_dump_json()))

    with tabs[1]:
        st.caption("Computed by code, not by the LLM. The interview ends only when there is no blocking issue.")
        if not s.issues:
            st.success("No issues." if wf.decisions else "Nothing to check yet.")
        for i in s.issues:
            (st.error if i["severity"] == "blocking" else st.warning)(f"**{i['code']}** · {i['message']}")
            if i.get("example"):
                st.json(i["example"], expanded=False)
        if s.stats:
            st.caption(f"Coverage check ran {s.stats.get('samples', 0)} generated boundary cases per decision.")

    with tabs[2]:
        if wf.tests:
            st.success(f"Regression suite: {len(wf.tests)} approved tests (model version {wf.version}).")
        if not s.test_runs:
            st.caption("No test round yet.")
        else:
            run = s.test_runs[-1]
            st.markdown(f"**Round {run.round}.** {run.summary}")
            df = pd.DataFrame([{"case": c["name"], "kind": c["kind"], "tester predicted": c["predicted_outcome"],
                                "code result": c.get("actual_outcome"), "verdict": c.get("verdict"), "review": c.get("review"),
                                "rules fired": ", ".join(c.get("fired", []))} for c in run.cases])
            st.dataframe(df, width="stretch", hide_index=True)
            fired, untested = testing.coverage_of(s, run.cases)
            (st.warning if untested else st.success)(
                f"Branch coverage: {len(fired)}/{len(fired) + len(untested)} rules exercised." + (f" Not covered: {', '.join(untested)}" if untested else ""))
            for c in run.cases:
                with st.expander(f"{c['name']} · {c.get('verdict', '')}"):
                    st.json({k: c.get(k) for k in ("record", "judgment_values", "predicted_outcome", "reasoning", "ambiguity",
                                                   "actual_outcome", "actual_reason", "intended_outcome", "explanation",
                                                   "fix_suggestion", "expert_answer")})

    with tabs[3]:
        if wf.decisions or wf.inputs:
            st.caption(" · ".join(f"<span style='color:{c}'>■</span> {k}" for k, c in CERT_COLOR.items()), unsafe_allow_html=True)
            st.graphviz_chart(graph_dot(wf), width="stretch")
            st.caption("Arrows: element → what it uses. Dashed: stems from. Export to get the full Obsidian vault.")

    with tabs[4]:
        if wf.decisions:
            try:
                source = compiler.compile_workflow(wf)
                module = compiler.load(source)
            except Exception as e:
                st.error(f"Cannot compile yet: {e}")
                module = None
            if module is not None:
                st.markdown("**Try one record**")
                example = {i.id: i.example or "" for i in wf.inputs}
                raw = st.text_area("Record (JSON)", json.dumps(example, indent=1), height=160)
                if st.button("Run"):
                    try:
                        st.json(module.run(json.loads(raw)))
                    except json.JSONDecodeError as e:
                        st.error(f"Invalid JSON: {e}")
                st.markdown("**Run a file** (CSV or Excel, one row per case, columns = input fields)")
                up = st.file_uploader("Data file", type=["csv", "xlsx", "xls"])
                if up is not None:
                    data = pd.read_csv(up, dtype=str) if up.name.endswith(".csv") else pd.read_excel(up, dtype=str)
                    results = [module.run(row) for row in data.to_dict("records")]
                    data["outcome"] = [r["outcome"] if isinstance(r["outcome"], str) else json.dumps(r["outcome"]) for r in results]
                    data["status"] = [r["status"] for r in results]
                    data["explanation"] = [r["reason"] for r in results]
                    st.dataframe(data, width="stretch", hide_index=True)
                    buf = io.StringIO()
                    data.to_csv(buf, index=False)
                    st.download_button("⬇ Results (CSV)", buf.getvalue(), "results.csv")
                with st.expander("Generated Python code"):
                    st.code(source, language="python")

    with tabs[5]:
        if s.changelog:
            st.dataframe(pd.DataFrame([{"turn": c.turn, "version": c.version, "by": c.by, "op": c.op, "kind": c.kind,
                                        "id": c.id, "reason": c.reason} for c in reversed(s.changelog)]),
                         width="stretch", hide_index=True)
        if s.last_errors:
            st.warning("Changes refused by the guardrails on the last turn:\n\n" + "\n".join(f"- {e}" for e in s.last_errors))
        st.caption("Certainty levels: " + " · ".join(f"**{k}**: {v}" for k, v in CERTAINTY_HELP.items()))

    with tabs[6]:
        if s.ledger.calls:
            st.dataframe(pd.DataFrame([c.model_dump() for c in s.ledger.calls]), width="stretch", hide_index=True)
        st.metric("Total", f"${s.ledger.total:.4f}")
