"""CLARUM: minimal test UI.   Run:  streamlit run app.py"""
from __future__ import annotations

import html
import io
import json
import re

import pandas as pd
import streamlit as st

from clarum import art, compiler, engine, export, storage, testing
from clarum.config import PRICES
from clarum.ir import CERTAINTY_HELP
from clarum.llm import BudgetExceeded, LLMError
from clarum.render import rulebook_markdown

st.set_page_config(page_title="clarum", layout="wide")

ROSE, WHITE, BG, DARK = art.ROSE, art.INK, art.BG, "#1A1D24"  # no pure black anywhere
SANS = '"Anthropic Sans", "Inter", "Segoe UI", sans-serif'
SERIF = '"Anthropic Serif", "Source Serif 4", Georgia, serif'
QUOTE = ("rose is a rose is a rose is a rose.", "gertrude stein, “sacred emily”, 1913")
PHASES = ["intake", "clarify", "best_practices", "testing", "complete"]
PHASE_LABEL = {"intake": "Describe", "clarify": "Clarify", "best_practices": "Best practices",
               "testing": "Test", "test_review": "Test", "complete": "Done"}

st.markdown(f"""
<style>
@import url("https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500&family=Source+Serif+4:ital,wght@0,400;1,400&display=swap");
html, body, .stApp, p, li, label, input, textarea, button, table, td, th,
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"] {{ font-family: {SANS} !important; }}
h1, h2, h3, h4, h5, h6, .cl-serif {{ font-family: {SERIF} !important; font-weight: 400 !important; letter-spacing: .01em; }}
/* lowercase everywhere (display only: copied text and data keep their case) */
body *, body *::placeholder {{ text-transform: lowercase !important; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{ color: {WHITE} !important; font-style: italic; }}
header[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primary"] * {{ color: {BG} !important; }}
.cl-msg {{ border-left: 1px solid {WHITE}; padding: .1rem 0 .1rem .9rem; margin: .3rem 0 1.1rem 0; line-height: 1.5; }}
.cl-msg.clarum {{ border-left-color: {ROSE}; }}
.cl-msg.system {{ border-left-style: dotted; font-style: italic; }}
.cl-label {{ letter-spacing: .08em; font-size: .85rem; display: block; margin-bottom: .15rem; }}
.cl-label.clarum {{ color: {ROSE}; }}
.cl-phase {{ letter-spacing: .04em; }}
.cl-phase .now {{ color: {ROSE}; }}
.cl-issue {{ border-left: 2px solid {WHITE}; padding: .1rem 0 .1rem .7rem; margin: .4rem 0; }}
.cl-issue.blocking {{ border-left-color: {ROSE}; }}
.cl-issue b {{ letter-spacing: .05em; font-weight: 500; }}
.cl-issue.blocking b {{ color: {ROSE}; }}
.cl-quote {{ font-family: {SERIF} !important; font-style: italic; font-size: 1.05rem; margin: .1rem 0 0 0; }}
.cl-quote span {{ font-style: normal; font-size: .8rem; letter-spacing: .04em; margin-left: .6rem; color: {ROSE}; }}
.cl-art {{ text-align: center; opacity: .95; }}
.cl-swatch {{ display: inline-block; width: .8em; height: .8em; margin: 0 .3em 0 .9em; vertical-align: -.05em; }}
</style>
""", unsafe_allow_html=True)


# ---- helpers -------------------------------------------------------------------------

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


def md_html(text: str) -> str:
    """Tiny Markdown subset (bold, italic, code, line breaks) rendered safely as HTML."""
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    return t.replace("\n", "<br>")


def show(svg: str) -> None:
    st.markdown(f'<div class="cl-art">{svg}</div>', unsafe_allow_html=True)


def table(df: pd.DataFrame) -> None:
    """Tables are drawn on a canvas that ignores CSS, so lowercase their text here."""
    df = df.copy()
    df.columns = [str(c).lower() for c in df.columns]
    for col in df.columns:
        if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
            df[col] = df[col].map(lambda v: v.lower() if isinstance(v, str) else v)
    st.dataframe(df, width="stretch", hide_index=True)


def plain(obj) -> None:
    st.code(json.dumps(obj, indent=1, default=str, ensure_ascii=False), language=None)


# ---- sidebar ---------------------------------------------------------------------------

with st.sidebar:
    st.markdown(f"<h1 style='margin-bottom:0'>clarum</h1>", unsafe_allow_html=True)
    st.caption("From expert knowledge to precise rules.")

    sessions = storage.list_sessions()
    wanted = st.query_params.get("session")  # direct link: ?session=<id>
    if wanted and "session" not in st.session_state and any(i == wanted for i, _, _ in sessions):
        st.session_state.session = storage.load(wanted)
    labels = ["New workflow"] + [f"{t}  ({PHASE_LABEL[p]})" for _, t, p in sessions]
    s = current()
    idx = next((k + 1 for k, (i, _, _) in enumerate(sessions) if i == s.id), 0)
    choice = st.selectbox("Session", range(len(labels)), index=idx, format_func=lambda k: labels[k])
    if choice == 0 and idx != 0:
        st.session_state.session = engine.Session()
        st.rerun()
    elif choice != 0 and sessions[choice - 1][0] != s.id:
        st.session_state.session = storage.load(sessions[choice - 1][0])
        st.rerun()
    s = current()

    now = PHASE_LABEL[s.phase]
    steps = " &nbsp;/&nbsp; ".join(f"<span class='now'>{PHASE_LABEL[p]}</span>" if PHASE_LABEL[p] == now else PHASE_LABEL[p] for p in PHASES)
    st.markdown(f"<div class='cl-phase'>{steps}</div>", unsafe_allow_html=True)

    spent, budget = s.ledger.total, s.settings.budget_usd
    st.progress(min(spent / budget, 1.0) if budget else 1.0, text=f"${spent:.3f} of ${budget:.2f}")

    with st.expander("Settings", expanded=s.phase == "intake"):
        cfg = s.settings
        cfg.user_mode = st.radio("Expert", ["non_technical", "technical"], index=["non_technical", "technical"].index(cfg.user_mode),
                                 format_func=lambda v: "Non-technical" if v == "non_technical" else "Technical")
        cfg.domain = st.selectbox("Domain", ["compliance", "operations"], index=["compliance", "operations"].index(cfg.domain),
                                  format_func=str.capitalize)
        models = list(PRICES)
        cfg.model = st.selectbox("Interviewer model", models, index=models.index(cfg.model) if cfg.model in models else 0)
        cfg.tester_model = st.selectbox("Tester model", models, index=models.index(cfg.tester_model) if cfg.tester_model in models else 0)
        cfg.effort = st.select_slider("Effort", ["low", "medium", "high"], value=cfg.effort)
        cfg.budget_usd = st.number_input("Budget per interview (USD)", min_value=0.05, value=float(cfg.budget_usd), step=0.25)
        cfg.max_suggestions = st.slider("Best-practice suggestions", 0, 10, cfg.max_suggestions)
        cfg.mask_pii = st.checkbox("Mask personal data", cfg.mask_pii)
        cfg.web_search = st.checkbox("Web search for best practices", cfg.web_search)
        cfg.use_fallbacks = st.checkbox("Refusal fallback", cfg.use_fallbacks)
    if s.transcript:
        storage.save(s)  # keep settings changes

    c1, c2 = st.columns(2)
    if c1.button("Re-check", width="stretch"):
        engine.refresh_analysis(s)
        storage.save(s)
        st.rerun()
    if c2.button("Skip phase", width="stretch", disabled=s.phase == "complete"):
        engine.skip_phase(s)
        storage.save(s)
        st.rerun()
    if st.button("Export", width="stretch", disabled=not s.workflow.decisions):
        try:
            st.session_state.exports = export.export_all(s)
        except Exception as e:
            st.error(f"Export failed: {e}")
    files = st.session_state.get("exports")
    if files and s.id in str(files["zip"]):
        st.download_button("Download all (zip)", files["zip"].read_bytes(), files["zip"].name, width="stretch")
        st.download_button("Download rulebook (PDF)", files["rulebook_pdf"].read_bytes(), "rulebook.pdf", width="stretch")
        st.caption(f"Obsidian vault: {files['vault']}")

    show(art.rose_vine("78%"))


# ---- main ------------------------------------------------------------------------------

st.markdown(f"<h2 style='margin:0'>{html.escape(s.title)}</h2>"
            f"<p class='cl-quote'>{QUOTE[0]}<span>{QUOTE[1]}</span></p>", unsafe_allow_html=True)
show(art.divider("100%"))

left, right = st.columns([5, 6], gap="large")

with left:
    box = st.container(height=540, border=False)
    with box:
        if not s.transcript:
            show(art.sprig("90px", "margin:2.5rem 0 1rem 0"))
            st.markdown(
                "<p style='text-align:center;font-style:italic'>Describe the workflow in your own words: what starts it, "
                "what you check, the thresholds, what you decide and what happens next.<br>Write everything you know. "
                "I will ask one question at a time until nothing is left to interpretation.</p>", unsafe_allow_html=True)
        for m in s.transcript:
            label = {"expert": "You", "clarum": "Clarum", "system": "Note"}[m.role]
            st.markdown(f"<div class='cl-msg {m.role}'><span class='cl-label {m.role}'>{label}</span>{md_html(m.text)}</div>",
                        unsafe_allow_html=True)

    q = s.question
    if q:
        if q.why:
            st.caption(q.why)
        if q.options:
            cols = st.columns(min(len(q.options), 3))
            for k, opt in enumerate(q.options):
                if cols[k % len(cols)].button(opt, key=f"opt_{s.turn}_{k}", width="stretch"):
                    act(engine.handle_expert_message, s, opt)

    if s.phase == "best_practices" and q is None:
        if st.button("Look for best practices I did not mention", type="primary", width="stretch"):
            act(engine.start_best_practices, s, spinner="Searching...")
    if s.phase in ("testing", "complete") and q is None:
        b1, b2 = st.columns(2)
        if b1.button("Run a test round", type="primary" if s.phase == "testing" else "secondary", width="stretch"):
            act(testing.run_test_round, s, spinner="Writing cases, running the code, comparing...")
        if s.test_runs and s.phase == "testing" and b2.button("Approve as regression suite", width="stretch"):
            testing.approve_round(s)
            storage.save(s)
            st.rerun()

    placeholder = {"intake": "Describe your workflow...", "complete": "Anything to change?"}.get(s.phase, "Your answer...")
    text = st.chat_input(placeholder)
    if text:
        act(engine.handle_expert_message, s, text)


GRAPH_STYLE = {  # certainty -> graphviz node style: dark grey / white / light rose only
    "confirmed": f'style="filled,rounded", fillcolor="{WHITE}", color="{WHITE}", fontcolor="{BG}"',
    "stated": f'style="filled,rounded", fillcolor="{DARK}", color="{WHITE}", fontcolor="{WHITE}"',
    "inferred": f'style="filled,rounded,dashed", fillcolor="{DARK}", color="{ROSE}", fontcolor="{ROSE}"',
    "suggested": f'style="filled,rounded", fillcolor="{ROSE}", color="{ROSE}", fontcolor="{BG}"',
}
SWATCH = {
    "confirmed": f"background:{WHITE}",
    "stated": f"background:{DARK};border:1px solid {WHITE}",
    "inferred": f"background:{DARK};border:1px dashed {ROSE}",
    "suggested": f"background:{ROSE}",
}


def graph_dot(wf) -> str:
    from clarum.export import _refs
    shapes = {"input": "ellipse", "term": "note", "derived": "box", "decision": "hexagon", "rule": "box", "judgment": "diamond", "outcome": "doubleoctagon"}
    lines = ["digraph G {", 'bgcolor="transparent"; rankdir=LR;',
             'node [fontname="Inter", fontsize=11, penwidth=1];',
             f'edge [color="{WHITE}", arrowsize=.6, penwidth=.8];']
    for kind, e in wf.elements():
        nid = f"outcome_{e.id}" if kind == "outcome" else e.id
        lines.append(f'"{nid}" [label="{nid}", shape={shapes[kind]}, {GRAPH_STYLE[e.certainty]}];')
    known = {(f"outcome_{e.id}" if k == "outcome" else e.id) for k, e in wf.elements()}
    for src, dsts in _refs(wf).items():
        lines += [f'"{src}" -> "{d}";' for d in dsts if d in known]
    for _, e in wf.elements():
        lines += [f'"{e.id}" -> "{d}" [style=dashed];' for d in e.derived_from if d in known]
    lines.append("}")
    return "\n".join(lines)


with right:
    wf = s.workflow
    blocking = engine.blocking_issues(s)
    tabs = st.tabs(["Rulebook", f"Checklist ({len(blocking)})", "Tests", "Graph", "Code", "Log"])

    with tabs[0]:
        if not wf.decisions and not wf.inputs:
            st.caption("The rulebook is written here as the interview goes.")
        else:
            st.markdown(rulebook_markdown(wf))
            if s.settings.user_mode == "technical":
                with st.expander("Formal model"):
                    plain(json.loads(wf.model_dump_json()))

    with tabs[1]:
        st.caption("Checked by code, not by the model. The interview ends when nothing blocks.")
        if not s.issues:
            st.markdown("Nothing to report." if wf.decisions else "Nothing to check yet.")
        for i in s.issues:
            sev = i["severity"]
            st.markdown(f"<div class='cl-issue {sev}'><b>{'blocking' if sev == 'blocking' else 'warning'}</b> &nbsp;"
                        f"{html.escape(i['message'])}</div>", unsafe_allow_html=True)
            if i.get("example"):
                plain(i["example"])
        if s.stats:
            st.caption(f"{s.stats.get('samples', 0)} generated boundary cases per decision.")

    with tabs[2]:
        if wf.tests:
            st.markdown(f"Regression suite: **{len(wf.tests)}** approved tests (model version {wf.version}).")
        if not s.test_runs:
            st.caption("No test round yet.")
        else:
            run = s.test_runs[-1]
            st.markdown(f"**Round {run.round}.** {run.summary}")
            df = pd.DataFrame([{"case": c["name"], "kind": c["kind"], "tester": c["predicted_outcome"],
                                "code": c.get("actual_outcome"), "verdict": c.get("verdict"), "review": c.get("review"),
                                "rules": ", ".join(c.get("fired", []))} for c in run.cases])
            table(df)
            fired, untested = testing.coverage_of(s, run.cases)
            st.markdown(f"Coverage: **{len(fired)} of {len(fired) + len(untested)}** rules exercised."
                        + (f" <span style='color:{ROSE}'>Not covered: {', '.join(untested)}</span>" if untested else ""),
                        unsafe_allow_html=True)
            for c in run.cases:
                with st.expander(f"{c['name']}  ({c.get('verdict', '')})"):
                    plain({k: c.get(k) for k in ("record", "judgment_values", "predicted_outcome", "reasoning", "ambiguity",
                                                 "actual_outcome", "actual_reason", "intended_outcome", "explanation",
                                                 "fix_suggestion", "expert_answer")})

    with tabs[3]:
        if wf.decisions or wf.inputs:
            legend = "".join(f"<span class='cl-swatch' style='{SWATCH[k]}'></span>{k}" for k in CERTAINTY_HELP)
            st.markdown(f"<div style='margin-bottom:.5rem'>{legend}</div>", unsafe_allow_html=True)
            st.graphviz_chart(graph_dot(wf), width="stretch")
            st.caption("Arrows point to what an element uses. Dashed: stems from. Export for the full Obsidian vault.")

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
                        plain(module.run(json.loads(raw)))
                    except json.JSONDecodeError as e:
                        st.error(f"Invalid JSON: {e}")
                st.markdown("**Run a file** (CSV or Excel, one row per case, columns named like the inputs)")
                up = st.file_uploader("Data file", type=["csv", "xlsx", "xls"])
                if up is not None:
                    data = pd.read_csv(up, dtype=str) if up.name.endswith(".csv") else pd.read_excel(up, dtype=str)
                    results = [module.run(row) for row in data.to_dict("records")]
                    data["outcome"] = [r["outcome"] if isinstance(r["outcome"], str) else json.dumps(r["outcome"]) for r in results]
                    data["status"] = [r["status"] for r in results]
                    data["explanation"] = [r["reason"] for r in results]
                    table(data)
                    buf = io.StringIO()
                    data.to_csv(buf, index=False)
                    st.download_button("Download results (CSV)", buf.getvalue(), "results.csv")
                with st.expander("Generated Python code"):
                    st.code(source, language=None)

    with tabs[5]:
        if s.last_errors:
            st.markdown(f"<div class='cl-issue blocking'><b>refused</b> &nbsp;Changes refused by the guardrails on the last turn:<br>"
                        + "<br>".join(html.escape(e) for e in s.last_errors) + "</div>", unsafe_allow_html=True)
        st.markdown("**Changes**")
        if s.changelog:
            table(pd.DataFrame([{"turn": c.turn, "version": c.version, "by": c.by, "op": c.op, "kind": c.kind,
                                 "id": c.id, "reason": c.reason} for c in reversed(s.changelog)]))
        st.markdown(f"**Cost** &nbsp; ${s.ledger.total:.4f}", unsafe_allow_html=True)
        if s.ledger.calls:
            table(pd.DataFrame([c.model_dump() for c in s.ledger.calls]))
        st.caption(" · ".join(f"{k}: {v}" for k, v in CERTAINTY_HELP.items()))
