"""CLARUM: test UI.   Run:  streamlit run app.py"""
from __future__ import annotations

import datetime as dt
import html
import io
import json
import re

import pandas as pd
import streamlit as st

from clarum import art, compiler, engine, export, messages, ontology, storage, testing
from clarum.config import PRICES, ROOT
from clarum.ir import CERTAINTY_HELP
from clarum.llm import BudgetExceeded, LLMError
from clarum.render import rulebook_markdown
from clarum.quotes import QUOTES
from clarum.ui_components import autoscroll, force_graph, rotating_quote, session_list

st.set_page_config(page_title="clarum", layout="wide", initial_sidebar_state="expanded")

INK, BG, ACCENT = art.INK, art.BG, art.ACCENT  # paper white, near-black ink, one ultramarine accent
CARD, PANEL, LINE = "#0B0B0A", "#F3F3F0", "#E4E3DE"  # black cards, light panels, hairline rules
DIM, GREY, SOFT, RED = "#6F6E69", "#8A8984", "#A3A1E8", "#C0392B"
SANS = '"Inter Tight", "Inter", "Segoe UI", sans-serif'
MONO = '"Cascadia Mono", "Cascadia Code", Consolas, "JetBrains Mono", monospace'
TABS = ["chat", "rulebook", "checklist", "tests", "graph", "code", "log"]
PHASES = ["intake", "clarify", "best_practices", "testing", "complete"]
PHASE_LABEL = {"intake": "describe", "clarify": "clarify", "best_practices": "best practices",
               "testing": "test", "test_review": "test", "complete": "done"}

st.markdown(f"""
<style>
@import url("https://fonts.googleapis.com/css2?family=Inter+Tight:ital,wght@0,400;0,500;1,400&display=swap");
html, body, .stApp, p, li, label, input, textarea, button, table, td, th, h1, h2, h3, h4, h5, h6,
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"] {{ font-family: {SANS} !important; }}
.stApp {{ font-size: 14px; letter-spacing: -.005em; }}
/* type scale: 400 regular, 500 medium for headings and rare emphasis; headings big, tight and close-set */
h1, h2, h3, h4, h5, h6 {{ font-weight: 500 !important; color: #000 !important; letter-spacing: -.035em !important; line-height: 1.05 !important; }}
b, strong, th {{ font-weight: 500 !important; }}
/* lowercase everywhere (display only: copied text and data keep their case); small labels are upper case */
body *, body *::placeholder {{ text-transform: lowercase !important; }}
.cl-section, .cl-steps, .cl-steps *, .cl-brand, .cl-issue b, .cl-card-title code, [data-testid="stMarkdownContainer"] th,
[data-testid="stTab"] p {{ text-transform: uppercase !important; }}

/* density: small gaps and paddings everywhere */
.block-container {{ padding: 1rem 2rem 1.5rem 2rem !important; max-width: 1280px; }}
[data-testid="stVerticalBlock"] {{ gap: .5rem; }}
[data-testid="stHorizontalBlock"] {{ gap: .75rem; }}
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"] {{ margin-bottom: 0 !important; }}
[data-testid="stMarkdownContainer"] p {{ margin-bottom: .3rem; line-height: 1.45; }}
[data-testid="stMarkdownContainer"] p:last-child, [data-testid="stCaptionContainer"] p:last-child {{ margin-bottom: 0; }}
[data-testid="stMarkdownContainer"] ul, [data-testid="stMarkdownContainer"] ol {{ margin: 0 0 .4rem 0; padding-left: 1.2rem; }}
[data-testid="stMarkdownContainer"] li {{ margin: 0 0 .1rem 0; line-height: 1.45; }}
[data-testid="stSidebarUserContent"] {{ padding: .9rem 1rem 1rem 1rem !important; }}
[data-testid="stSidebarHeader"] {{ height: .6rem; padding: 0; }}
header[data-testid="stHeader"] {{ background: transparent; height: 2rem; }}

/* the header: eyebrow trail, big tight title, the poem in blue, then a hairline rule */
.cl-steps {{ font-size: .7rem; letter-spacing: .01em; color: {GREY}; margin: 0 0 .45rem 0; font-weight: 500; }}
.cl-steps span {{ margin-right: .9rem; white-space: nowrap; }}
.cl-steps i {{ font-style: normal; margin-right: .2rem; }}
.cl-steps .now {{ color: {INK}; }}
.cl-steps .now::before {{ content: ""; display: inline-block; width: .5rem; height: .5rem; border-radius: 50%;
  background: {ACCENT}; margin-right: .35rem; vertical-align: .02rem; }}
.cl-title {{ font-size: 2.3rem !important; margin: 0 !important; padding: 0 !important; }}
.st-key-cl_head {{ border-bottom: 1px solid {INK}; padding-bottom: .55rem; }}
.cl-art {{ text-align: center; line-height: 0; }}
.cl-art.right {{ text-align: right; }}

/* eyebrow section labels: a dot, then small upper-case words */
p.cl-section {{ font-size: .72rem !important; font-weight: 500; letter-spacing: .01em; color: {INK}; margin: .7rem 0 .1rem 0 !important; line-height: 1.3; }}
.cl-section::before {{ content: ""; display: inline-block; width: .45rem; height: .45rem; border-radius: 50%;
  background: {INK}; margin-right: .4rem; vertical-align: .05rem; }}
.cl-section.accent::before {{ background: {ACCENT}; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{ color: {DIM} !important; font-size: .78rem !important; }}
[data-testid="stCaptionContainer"] p {{ margin-bottom: .1rem; line-height: 1.4; }}

/* tabs: small upper-case words, a black underline under the open one */
[data-testid="stTabs"] [role="tablist"] {{ gap: 1.3rem; border-bottom: 1px solid {LINE}; }}
[data-testid="stTabs"] [role="tablist"]::after {{ display: none; }}
[data-testid="stTab"] {{ height: 2rem !important; }}
[data-testid="stTab"] p {{ font-size: .72rem !important; font-weight: 500 !important; letter-spacing: .01em; color: {GREY}; }}
[data-testid="stTab"][aria-selected="true"] p, [data-testid="stTab"]:hover p {{ color: #000 !important; }}
[data-testid="stTab"] .react-aria-SelectionIndicator {{ background: #000 !important; height: 2px !important; }}
[data-testid="stTabs"] [role="tabpanel"] {{ padding-top: .55rem; }}

/* buttons: pills. primary black, secondary light grey; the accent on hover */
[data-testid^="stBaseButton"] {{ border-radius: 999px !important; min-height: 2rem !important; padding: .2rem .95rem !important;
  border: none !important; box-shadow: none !important; }}
[data-testid^="stBaseButton"] p {{ font-size: .82rem !important; font-weight: 500 !important; letter-spacing: -.01em; }}
[data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"] {{ background: #000 !important; }}
[data-testid="stBaseButton-primary"] *, [data-testid="stBaseButton-primaryFormSubmit"] * {{ color: #fff !important; }}
[data-testid="stBaseButton-primary"]:hover, [data-testid="stBaseButton-primaryFormSubmit"]:hover {{ background: {ACCENT} !important; }}
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-secondaryFormSubmit"] {{ background: #DEDDD8 !important; color: #000 !important; }}
[data-testid="stBaseButton-secondary"]:hover, [data-testid="stBaseButton-secondaryFormSubmit"]:hover {{ background: #000 !important; }}
[data-testid="stBaseButton-secondary"]:hover *, [data-testid="stBaseButton-secondaryFormSubmit"]:hover * {{ color: #fff !important; }}
[data-testid="stBaseButton-secondary"]:disabled {{ background: {PANEL} !important; }}

/* inputs: white fields, hairline border, square corners */
[data-baseweb="input"], [data-baseweb="textarea"], [data-baseweb="select"] > div {{ background: #fff !important; border-radius: 3px !important; }}
[data-testid="stWidgetLabel"] p {{ font-size: .76rem !important; color: {DIM}; }}
[data-baseweb="select"] > div, [data-baseweb="input"], [data-testid="stNumberInputContainer"] {{ min-height: 2rem !important; }}
[data-baseweb="select"] > div > div {{ padding-top: .1rem !important; padding-bottom: .1rem !important; font-size: .85rem; }}
[data-baseweb="input"] input {{ padding-top: .3rem !important; padding-bottom: .3rem !important; font-size: .85rem; }}
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {{ gap: .4rem; }}
[data-testid="stFileUploaderDropzone"] {{ background: #fff; border: 1px dashed #CFCEC8; border-radius: 3px; padding: .6rem .8rem; }}

/* expanders: a hairline above, no box */
[data-testid="stExpander"] details {{ border: none !important; border-top: 1px solid {LINE} !important; border-radius: 0 !important; background: transparent !important; }}
[data-testid="stExpander"] summary {{ padding: .3rem 0 !important; min-height: 0 !important; }}
[data-testid="stExpander"] {{ margin: 0 !important; }}
[data-testid="stExpander"] summary p {{ font-size: .85rem; }}
[data-testid="stExpander"] summary:hover p, [data-testid="stExpander"] summary:hover svg {{ color: {ACCENT} !important; fill: {ACCENT}; }}
[data-testid="stExpanderDetails"] {{ padding: 0 0 .6rem 0 !important; }}

/* markdown (the rulebook): a rule above each section, compact tables with horizontal hairlines only */
[data-testid="stMarkdownContainer"] h1 {{ font-size: 1.75rem !important; margin: .2rem 0 .35rem 0 !important; padding: 0 !important; }}
[data-testid="stMarkdownContainer"] h2 {{ font-size: 1.2rem !important; margin: 1rem 0 .35rem 0 !important; padding: .45rem 0 0 0 !important;
  border-top: 1px solid {INK}; }}
[data-testid="stMarkdownContainer"] h3 {{ font-size: 1rem !important; margin: .7rem 0 .25rem 0 !important; padding: 0 !important; }}
[data-testid="stMarkdownContainer"] h4 {{ font-size: .9rem !important; margin: .5rem 0 .2rem 0 !important; padding: 0 !important; }}
[data-testid="stMarkdownContainer"] table {{ border-collapse: collapse; width: 100%; margin: .2rem 0 .6rem 0; font-size: .82rem; }}
[data-testid="stMarkdownContainer"] th, [data-testid="stMarkdownContainer"] td {{ border: none !important;
  border-bottom: 1px solid {LINE} !important; padding: .3rem .6rem .3rem 0 !important; line-height: 1.35; vertical-align: top; text-align: left; }}
[data-testid="stMarkdownContainer"] th {{ font-size: .68rem; color: {DIM}; border-bottom: 1px solid {INK} !important; }}
[data-testid="stMarkdownContainer"] code {{ font-family: {MONO} !important; font-size: .8em; background: {PANEL}; color: {INK};
  padding: .05em .3em; border-radius: 2px; }}
[data-testid="stMarkdownContainer"] blockquote {{ border-left: 2px solid {ACCENT}; margin: .3rem 0; padding: .1rem 0 .1rem .7rem; color: {DIM}; }}
[data-testid="stCode"] pre, [data-testid="stCode"] code {{ font-family: {MONO} !important; font-size: .78rem !important; }}

/* chat as a terminal transcript: > prompt, dots for replies, thoughts and actions, ⎿ results in mono */
.cc-log {{ font-size: .88rem; }}
.cc-row {{ display: flex; gap: .6rem; margin: 0 0 .55rem 0; line-height: 1.5; color: {INK}; }}
.cc-dot {{ flex: 0 0 .7rem; font-size: .62rem; padding-top: .2rem; }}
.cc-dot.say {{ color: {INK}; }} .cc-dot.thought, .cc-dot.note {{ color: {GREY}; }}
.cc-dot.action, .cc-dot.check {{ color: {ACCENT}; }} .cc-dot.error {{ color: {RED}; }}
.cc-body {{ flex: 1; min-width: 0; overflow-wrap: anywhere; }}
.cc-user {{ background: {PANEL}; border-left: 2px solid #000; padding: .4rem .7rem; color: {INK}; }}
.cc-user .cc-gt {{ flex: 0 0 .7rem; color: {GREY}; font-family: {MONO}; }}
.cc-title {{ font-weight: 500; }}
.cc-title.thought {{ color: {GREY}; font-style: italic; font-weight: 400; }}
.cc-out {{ color: {DIM}; white-space: pre-wrap; font-family: {MONO}; font-size: .74rem; line-height: 1.5; }}
.cc-out.thought {{ font-style: italic; }}
.cc-note {{ color: {DIM}; }}
.cc-log code {{ font-family: {MONO} !important; background: transparent !important; color: {ACCENT} !important; padding: 0 !important; font-size: .8rem !important; }}
.cc-empty {{ text-align: center; color: {DIM}; font-size: .88rem; line-height: 1.5; max-width: 34rem; margin: 0 auto; }}
.cc-why {{ font-size: .78rem; color: {DIM}; margin: 0 0 .2rem 1.3rem; }}
.cc-why span {{ font-family: {MONO}; margin-right: .4rem; }}
/* answer options: a numbered list with hairlines, black on hover */
.st-key-cc_opts {{ gap: 0 !important; margin-left: 1.3rem; border-top: 1px solid {LINE}; }}
.st-key-cc_opts button {{ justify-content: flex-start !important; background: transparent !important; border: none !important;
  border-bottom: 1px solid {LINE} !important; border-radius: 0 !important; padding: .3rem .1rem !important; min-height: 0 !important; }}
.st-key-cc_opts button > div, .st-key-cc_opts button [data-testid="stMarkdownContainer"] {{ justify-content: flex-start !important;
  width: 100%; text-align: left !important; }}
.st-key-cc_opts button p {{ font-size: .88rem !important; font-weight: 400 !important; color: {INK} !important; }}
.st-key-cc_opts button:hover {{ background: transparent !important; }}
.st-key-cc_opts button:hover p {{ color: {ACCENT} !important; }}
[data-testid="stChatInput"] {{ background: #fff !important; border: 1px solid {INK} !important; border-radius: 3px !important; }}
[data-testid="stChatInput"] > div {{ border: none !important; background: transparent !important; }}
[data-testid="stChatInput"] textarea {{ font-size: .9rem !important; }}
[data-testid="stChatInputSubmitButton"] {{ background: #000 !important; border-radius: 999px !important; }}
[data-testid="stChatInputSubmitButton"] svg {{ fill: #fff !important; color: #fff !important; }}

/* checklist issues: rows divided by hairlines, an upper-case tag */
.cl-issue {{ border-bottom: 1px solid {LINE}; padding: .35rem 0; margin: 0; font-size: .86rem; line-height: 1.45; }}
.cl-issue b {{ font-size: .66rem; letter-spacing: .02em; color: {GREY}; margin-right: .5rem; }}
.cl-issue.blocking b {{ color: {ACCENT}; }}
.cl-issue.blocking b::before {{ content: ""; display: inline-block; width: .4rem; height: .4rem; border-radius: 50%;
  background: {ACCENT}; margin-right: .3rem; vertical-align: .05rem; }}

/* cards: black, square, a small blue square in the top-right corner */
.cl-card {{ position: relative; background: {CARD}; color: #F7F7F7; padding: .7rem 2rem .75rem .9rem; margin-top: .5rem;
  font-size: .86rem; line-height: 1.45; }}
.cl-card::after {{ content: ""; position: absolute; top: 0; right: 0; width: .7rem; height: .7rem; background: {ACCENT}; }}
.cl-card * {{ color: #F7F7F7 !important; }}
.cl-card code {{ background: transparent !important; color: {SOFT} !important; font-family: {MONO} !important; }}
.cl-card-title {{ font-size: 1.05rem; font-weight: 500; letter-spacing: -.02em; display: block; margin-bottom: .25rem; }}
.cl-card-title code {{ font-size: .68rem; margin-left: .3rem; color: {SOFT} !important; }}

/* sidebar */
.cl-brand {{ font-size: 1.35rem !important; font-weight: 500; letter-spacing: -.04em; color: #000; margin: 0 0 .15rem 0 !important; line-height: 1; }}
[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p {{ font-size: .78rem; color: {DIM}; }}
[data-testid="stProgressBarTrack"] {{ height: 3px !important; }}
.cl-swatch {{ display: inline-block; width: .7em; height: .7em; border-radius: 50%; margin: 0 .3em 0 .9em; vertical-align: -.02em; }}
.cl-legend {{ font-size: .76rem; color: {DIM}; }}
.st-key-exports {{ background: {PANEL}; padding: .5rem .7rem; border-left: 2px solid #000; }}
[data-testid="stSegmentedControl"] button p {{ font-size: .78rem !important; }}
</style>
""", unsafe_allow_html=True)


# ---- helpers ---------------------------------------------------------------------------------

def current() -> engine.Session:
    if "session" not in st.session_state:
        st.session_state.session = engine.Session()
    return st.session_state.session


def act(fn, *args, spinner="thinking..."):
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


def show(svg: str, align: str = "") -> None:
    st.markdown(f'<div class="cl-art {align}">{svg}</div>', unsafe_allow_html=True)


def plain(obj) -> None:
    st.code(json.dumps(obj, indent=1, default=str, ensure_ascii=False), language=None)


def table(df: pd.DataFrame) -> None:
    """Tables are drawn on a canvas that ignores CSS, so lowercase their text here."""
    df = df.copy()
    df.columns = [str(c).lower() for c in df.columns]
    for col in df.columns:
        if df[col].dtype == object or pd.api.types.is_string_dtype(df[col]):
            df[col] = df[col].map(lambda v: v.lower() if isinstance(v, str) else v)
    st.dataframe(df, width="stretch", hide_index=True, row_height=27)


def group_sessions(sessions: list[dict]) -> list[dict]:
    today = dt.date.today()
    buckets: dict[str, list] = {}
    for x in sessions:
        age = (today - dt.date.fromtimestamp(x["modified"])).days
        label = "today" if age <= 0 else "yesterday" if age == 1 else "previous 7 days" if age < 7 else "previous 30 days" if age < 30 else "older"
        buckets.setdefault(label, []).append({"id": x["id"], "title": x["title"], "phase": PHASE_LABEL[x["phase"]],
                                              "complete": x["phase"] == "complete"})
    order = ["today", "yesterday", "previous 7 days", "previous 30 days", "older"]
    return [{"label": k, "items": buckets[k]} for k in order if k in buckets]


def open_session(session_id: str) -> engine.Session:
    s = current()
    if s.id != session_id:
        st.session_state.session = storage.load(session_id)
        st.session_state.pop("graph_sel", None)
    return current()


def run_action(session_id: str, action: str) -> None:
    s = open_session(session_id)
    if action == "recheck":
        engine.refresh_analysis(s)
        s.say("Checks re-run.", "system")
    elif action == "skip":
        engine.skip_phase(s)
    elif action == "export":
        if not s.workflow.decisions:
            s.say("Nothing to export yet: the rulebook has no decisions.", "system")
        else:
            st.session_state.exports = export.export_all(s)
            st.session_state.exports_for = s.id
    storage.save(s)


def map_ontology(s: engine.Session) -> None:
    notes = ontology.map_session(s)
    o = ontology.load()
    mine = o.links_for(s.id)
    ents = sorted({l.entity_id for l in mine})
    shared = [e for e in ents if len(o.rulebooks_for(e)) > 1]
    msg = f"Mapped {len({l.element_id for l in mine})} elements to {len(ents)} assets: {', '.join(ents)}."
    if shared:
        msg += f" Shared with other rulebooks: {', '.join(shared)}."
    if notes:
        msg += f" Ignored: {'; '.join(notes[:5])}."
    s.say(msg, "system")


# ---- sidebar ---------------------------------------------------------------------------------

sessions = storage.list_sessions()
wanted = st.query_params.get("session")  # direct link: ?session=<id>
if wanted and "session" not in st.session_state and any(x["id"] == wanted for x in sessions):
    st.session_state.session = storage.load(wanted)

with st.sidebar:
    st.markdown("<p class='cl-brand'>clarum</p>", unsafe_allow_html=True)
    st.caption("from expert knowledge to precise rules.")
    s = current()
    saved_ids = {x["id"] for x in sessions}
    res = session_list(group_sessions(sessions), s.id if s.id in saved_ids else None)
    if res.new:
        st.session_state.session = engine.Session()
        st.session_state.pop("graph_sel", None)
        st.rerun()
    if res.open:
        open_session(res.open)
        st.rerun()
    if res.action:
        with st.spinner("working..."):
            run_action(res.action["id"], res.action["action"])
        st.rerun()
    s = current()

    spent, budget = s.ledger.total, s.settings.budget_usd
    st.progress(min(spent / budget, 1.0) if budget else 1.0, text=f"${spent:.3f} of ${budget:.2f}")
    with st.expander("settings", expanded=s.phase == "intake" and not s.transcript):
        cfg = s.settings
        before = cfg.model_dump()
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
        if s.transcript and cfg.model_dump() != before:
            storage.save(s)  # only when a setting really changed: viewing never reorders the list
    st.caption("right-click a workflow for re-check, skip phase and export.")
    show(art.ivy_hanging("52%"))


# ---- header ----------------------------------------------------------------------------------

title = storage.display_title(s) if s.transcript else "new workflow"
now = PHASE_LABEL[s.phase]
trail = "".join(f"<span class='{'now' if PHASE_LABEL[p] == now else ''}'><i>/{k}</i>{PHASE_LABEL[p]}</span>"
                for k, p in enumerate(PHASES, 1))
with st.container(key="cl_head"):
    h1, h2 = st.columns([5, 2], vertical_alignment="bottom")
    with h1:
        st.markdown(f"<div class='cl-steps'>{trail}</div><h1 class='cl-title'>{html.escape(title)}</h1>", unsafe_allow_html=True)
        rotating_quote(QUOTES)  # a random line from a poet, erased and rewritten every 10 seconds
    with h2:
        show(art.ivy_divider("100%"), "right")

files = st.session_state.get("exports")
if files and st.session_state.get("exports_for") == s.id:
    with st.container(key="exports"):
        e1, e2, e3, e4 = st.columns([2, 2, 4, 1])
        e1.download_button("download all (zip)", files["zip"].read_bytes(), files["zip"].name, width="stretch")
        e2.download_button("rulebook (pdf)", files["rulebook_pdf"].read_bytes(), "rulebook.pdf", width="stretch")
        folder = files["vault"].parent.relative_to(ROOT).as_posix()
        e3.caption(f"saved in {folder}/ with two obsidian vaults: this rulebook, and the shared ontology of all rulebooks.")
        if e4.button("close", width="stretch"):
            st.session_state.pop("exports", None)
            st.rerun()


# ---- transcript --------------------------------------------------------------------------------

def legacy_traces(s: engine.Session) -> list:
    """Sessions recorded before traces existed: rebuild the rulebook-update steps from the change log."""
    by_turn: dict[int, list] = {}
    for c in s.changelog:
        by_turn.setdefault(c.turn, []).append(c)
    out, done = [], set()
    for m in s.transcript:
        t = m.turn
        if m.role != "expert" and t in by_turn and t not in done:
            done.add(t)
            entries = by_turn[t]
            sym = lambda c: "-" if c.op == "delete" else ("+" if c.before is None else "~")  # noqa: E731
            lines = [f"v{entries[0].version - 1} -> v{entries[-1].version} · {len(entries)} change" + ("s" if len(entries) > 1 else "")]
            lines += [f"{sym(c)} {c.kind} {c.id}" for c in entries[:6]] + ([f"... {len(entries) - 6} more"] if len(entries) > 6 else [])
            out.append(engine.Message(role="trace", kind="action", text="update rulebook", detail=lines, turn=t))
        out.append(m)
    return out


def transcript_html(s: engine.Session) -> str:
    msgs = s.transcript if any(m.role == "trace" for m in s.transcript) else legacy_traces(s)
    rows = []
    for m in msgs:
        if m.role == "expert":
            rows.append(f"<div class='cc-row cc-user'><span class='cc-gt'>&gt;</span><div class='cc-body'>{md_html(m.text)}</div></div>")
        elif m.role == "clarum":
            rows.append(f"<div class='cc-row'><span class='cc-dot say'>●</span><div class='cc-body'>{md_html(m.text)}</div></div>")
        elif m.role == "system":
            rows.append(f"<div class='cc-row'><span class='cc-dot note'>●</span><div class='cc-body cc-note'>{md_html(m.text)}</div></div>")
        else:
            kind = m.kind or "action"
            out = "".join(f"<div class='cc-out {kind}'>{'⎿' if i == 0 else '&nbsp;'}&nbsp; {html.escape(line)}</div>"
                          for i, line in enumerate(m.detail))
            rows.append(f"<div class='cc-row'><span class='cc-dot {kind}'>●</span><div class='cc-body'>"
                        f"<span class='cc-title {kind}'>{html.escape(m.text)}</span>{out}</div></div>")
    return "<div class='cc-log'>" + "".join(rows) + "</div>"


# ---- graph helpers ---------------------------------------------------------------------------

def graph_details(sel: str, s: engine.Session, o: ontology.Ontology, titles: dict[str, str]) -> None:
    if sel.startswith("entity:"):
        eid = sel.split(":", 1)[1]
        ent = o.entities.get(eid)
        if not ent:
            return
        cat = o.is_category(eid)
        books = o.rulebooks_under(eid) if cat else o.rulebooks_for(eid)
        lines = [ent.description]
        if ent.aliases:
            lines.append("also called: " + ", ".join(ent.aliases))
        if ent.kind_of in o.entities:
            lines.append(f"a kind of: {o.entities[ent.kind_of].name}")
        if cat:
            lines.append("kinds: " + ", ".join(o.entities[k].name for k in o.kinds(eid) if k in o.in_use()))
        lines.append(f"used by {len(books)} rulebook(s){' through its kinds' if cat else ''}: "
                     + ", ".join(titles.get(k, v) for k, v in books.items()))
        mine = [l for l in o.links_for(s.id) if l.entity_id == eid]
        if mine:
            lines.append("in this rulebook: " + ", ".join(f"`{l.element_id}` ({l.role.replace('_', ' ')})" for l in mine))
        head = f"<span class='cl-card-title'>{html.escape(ent.name)} <code>{'category' if cat else 'asset'}</code></span>"
        st.markdown("<div class='cl-card'>" + head + "<br>".join(md_html(x) for x in lines if x) + "</div>", unsafe_allow_html=True)
    elif sel.startswith("rulebook:"):
        sid = sel.split(":", 1)[1]
        ents = sorted({l.entity_id for l in o.links if l.session_id == sid})
        st.markdown(f"<div class='cl-card'><span class='cl-card-title'>{html.escape(titles.get(sid, sid))} <code>rulebook</code></span>"
                    f"maps to: {html.escape(', '.join(ents))}</div>", unsafe_allow_html=True)
    else:
        found = s.workflow.find(sel.removeprefix("outcome_")) or s.workflow.find(sel)
        if not found:
            return
        kind, e = found
        ents = [f"{l.entity_id} ({l.role.replace('_', ' ')})" for l in o.links_for(s.id) if l.element_id == e.id]
        lines = [f"{e.certainty}", e.description or getattr(e, "explanation", "") or getattr(e, "question", "")]
        if e.source.quote:
            lines.append(f"source ({e.source.origin}): “{e.source.quote}”")
        if ents:
            lines.append("about: " + ", ".join(ents))
        head = f"<span class='cl-card-title'>{html.escape(e.id)} <code>{kind}</code></span>"
        st.markdown("<div class='cl-card'>" + head + "<br>".join(md_html(x) for x in lines if x) + "</div>", unsafe_allow_html=True)


# ---- tabs ------------------------------------------------------------------------------------

wf = s.workflow
tabs = st.tabs(TABS, key="view")

with tabs[0]:  # chat
    _, mid, _ = st.columns([1, 14, 1])
    with mid:
        box = st.container(height=520, border=False, key="cc_log")
        with box:
            if not s.transcript:
                show(art.flame_lily("84px", "margin:1.2rem 0 .6rem 0"))
                st.markdown(
                    "<div class='cc-empty'>describe the workflow in your own words: what starts it, "
                    "what you check, the thresholds, what you decide and what happens next.<br>write everything you know. "
                    "i will ask one question at a time until nothing is left to interpretation.</div>", unsafe_allow_html=True)
            else:
                st.markdown(transcript_html(s), unsafe_allow_html=True)
        autoscroll("cc_log", len(s.transcript))
        q = s.question
        if q:
            if q.why:
                st.markdown(f"<div class='cc-why'><span>⎿</span>{html.escape(q.why)}</div>", unsafe_allow_html=True)
            if q.options:
                with st.container(key="cc_opts"):
                    for k, opt in enumerate(q.options):
                        if st.button(f"{k + 1}. {opt}", key=f"opt_{s.turn}_{k}", width="stretch"):
                            act(engine.handle_expert_message, s, opt)
        if s.phase == "best_practices" and q is None:
            if st.button("look for best practices i did not mention", type="primary", width="stretch"):
                act(engine.start_best_practices, s, spinner="searching...")
        if s.phase in ("testing", "complete") and q is None:
            b1, b2 = st.columns(2)
            if b1.button("run a test round", type="primary" if s.phase == "testing" else "secondary", width="stretch"):
                act(testing.run_test_round, s, spinner="writing cases, running the code, comparing...")
            if s.test_runs and s.phase == "testing" and b2.button("approve as regression suite", width="stretch"):
                testing.approve_round(s)
                storage.save(s)
                st.rerun()
        placeholder = {"intake": "describe your workflow...", "complete": "anything to change?"}.get(s.phase, "your answer...")
        text = st.chat_input(placeholder)
        if text:
            act(engine.handle_expert_message, s, text)

with tabs[1]:  # rulebook
    if not wf.decisions and not wf.inputs:
        st.caption("the rulebook is written here as the interview goes.")
    else:
        st.markdown(rulebook_markdown(wf))
        if s.settings.user_mode == "technical":
            with st.expander("formal model"):
                plain(json.loads(wf.model_dump_json()))
        finals = wf.final_outcomes()
        if finals:
            st.markdown("<p class='cl-section'>messages</p>", unsafe_allow_html=True)
            st.caption("what to send once a result is decided. the rules decide; the message only follows. "
                       "use {column} for a value of the case, {reasons} for why it was decided.")
            if st.button("draft messages with claude", disabled=s.question is not None):
                act(engine.draft_messages, s, spinner="drafting...")
            by_id = {o.id: o for o in wf.outcomes}
            for oid in finals:
                o = by_id.get(oid)
                if o is None:
                    continue
                draft = s.message_drafts.get(oid)
                saved = o.message
                cur = draft or (saved.model_dump() if saved else {"to": "", "subject": "", "body": ""})
                state = "draft, not saved" if draft else ("saved" if saved else "no message")
                with st.expander(f"{oid} · {state}", expanded=bool(draft)):
                    if draft and draft.get("why"):
                        st.caption(draft["why"])
                    with st.form(f"msg_{oid}"):
                        to = st.text_input("to", cur.get("to", ""))
                        subject = st.text_input("subject", cur.get("subject", ""))
                        body = st.text_area("body", cur.get("body", ""), height=160)
                        if st.form_submit_button("save message"):
                            errs = engine.save_message(s, oid, to, subject, body)
                            if errs:
                                st.error("; ".join(errs))
                            else:
                                storage.save(s)
                                st.rerun()

with tabs[2]:  # checklist
    blocking = engine.blocking_issues(s)
    st.caption(f"{len(blocking)} blocking. checked by code, not by the model. the interview ends when nothing blocks.")
    if not s.issues:
        st.markdown("nothing to report." if wf.decisions else "nothing to check yet.")
    for i in s.issues:
        sev = i["severity"]
        st.markdown(f"<div class='cl-issue {sev}'><b>{'blocking' if sev == 'blocking' else 'warning'}</b> &nbsp;"
                    f"{html.escape(i['message'])}</div>", unsafe_allow_html=True)
        if i.get("example"):
            plain(i["example"])
    if s.stats:
        st.caption(f"{s.stats.get('samples', 0)} generated boundary cases per decision.")

with tabs[3]:  # tests
    if wf.tests:
        st.markdown(f"regression suite: {len(wf.tests)} approved tests, model version {wf.version}.")
    if not s.test_runs:
        st.caption("no test round yet.")
    else:
        run = s.test_runs[-1]
        st.markdown(f"<p class='cl-section'>round {run.round}</p>", unsafe_allow_html=True)
        st.markdown(run.summary)
        table(pd.DataFrame([{"case": c["name"], "kind": c["kind"], "tester": c["predicted_outcome"],
                             "code": c.get("actual_outcome"), "verdict": c.get("verdict"), "review": c.get("review"),
                             "rules": ", ".join(c.get("fired", []))} for c in run.cases]))
        fired, untested = testing.coverage_of(s, run.cases)
        st.markdown(f"coverage: {len(fired)} of {len(fired) + len(untested)} rules exercised."
                    + (f" <span style='color:{ACCENT}'>not covered: {', '.join(untested)}</span>" if untested else ""),
                    unsafe_allow_html=True)
        for c in run.cases:
            with st.expander(f"{c['name']}  ({c.get('verdict', '')})"):
                plain({k: c.get(k) for k in ("record", "judgment_values", "predicted_outcome", "reasoning", "ambiguity",
                                             "actual_outcome", "actual_reason", "intended_outcome", "explanation",
                                             "fix_suggestion", "expert_answer")})

with tabs[4]:  # graph: ontology of business assets
    o = ontology.load()
    titles = {x["id"]: x["title"] for x in sessions}
    mapped = bool(o.links_for(s.id))
    g1, g2 = st.columns([3, 2])
    scope = g1.segmented_control("view", ["this rulebook", "all rulebooks"], default="this rulebook", key="graph_scope",
                                 label_visibility="collapsed") or "this rulebook"
    if wf.decisions and s.id in titles:
        if g2.button("re-map to ontology" if mapped else "map to ontology", width="stretch",
                     help="one model call: link each element of this rulebook to the business assets it is about, reusing assets other rulebooks already defined"):
            act(map_ontology, s, spinner="mapping assets...")
    if scope == "this rulebook":
        data = ontology.graph_for_session(s, o)
        if wf.decisions and not mapped:
            st.caption("not mapped yet: map this rulebook to see the assets it talks about.")
    else:
        data = ontology.graph_all(o, titles)
        used = o.in_use()
        ncat = sum(1 for e in used if o.is_category(e))
        st.caption(f"{len(used) - ncat} assets in {ncat} categories, across {len({l.session_id for l in o.links})} rulebook(s).")
    legend = (f"<div class='cl-legend'><span class='cl-swatch' style='background:{ACCENT};box-shadow:0 0 6px 3px rgba(34,31,195,.3);margin-left:0'></span>category"
              f"<span class='cl-swatch' style='background:{ACCENT}'></span>asset"
              f"<span class='cl-swatch' style='background:{BG};border:1px solid {INK}'></span>rulebook"
              f"<span class='cl-swatch' style='background:{INK}'></span>confirmed"
              f"<span class='cl-swatch' style='background:{INK};opacity:.6'></span>stated"
              f"<span class='cl-swatch' style='background:{BG};border:1px dashed {ACCENT}'></span>inferred"
              f"<span class='cl-swatch' style='background:{BG};border:1px solid {ACCENT}'></span>suggested</div>")
    if data["nodes"]:
        st.markdown(legend, unsafe_allow_html=True)
        gres = force_graph(data, key=f"graph_{scope.replace(' ', '_')}")
        if gres.select:
            st.session_state.graph_sel = gres.select
        st.caption("drag to turn the graph, drag a node to move it, shift-drag to pan, scroll to zoom, double-click to reset, "
                   "click for details. blue lines join each asset to its category; a ring around an asset means several "
                   "rulebooks map to it.")
        if st.session_state.get("graph_sel"):
            graph_details(st.session_state.graph_sel, s, o, titles)
    else:
        st.caption("nothing to show yet.")

with tabs[5]:  # code
    if wf.decisions:
        try:
            source = compiler.compile_workflow(wf)
            module = compiler.load(source)
        except Exception as e:
            st.error(f"cannot compile yet: {e}")
            module = None
        if module is not None:
            st.markdown("<p class='cl-section'>try one record</p>", unsafe_allow_html=True)
            example = {i.id: i.example or "" for i in wf.inputs}
            raw = st.text_area("Record (JSON)", json.dumps(example, indent=1), height=160)
            if st.button("Run"):
                try:
                    plain(module.run(json.loads(raw)))
                except json.JSONDecodeError as e:
                    st.error(f"invalid json: {e}")
            st.markdown("<p class='cl-section'>run a file</p>", unsafe_allow_html=True)
            st.caption("csv or excel, one row per case, columns named like the inputs.")
            up = st.file_uploader("Data file", type=["csv", "xlsx", "xls"])
            if up is not None:
                data_df = pd.read_csv(up, dtype=str) if up.name.endswith(".csv") else pd.read_excel(up, dtype=str)
                results = [module.run(row) for row in data_df.to_dict("records")]
                data_df["outcome"] = [r["outcome"] if isinstance(r["outcome"], str) else json.dumps(r["outcome"]) for r in results]
                data_df["status"] = [r["status"] for r in results]
                data_df["explanation"] = [r["reason"] for r in results]
                filled = [messages.for_result(wf, r) for r in results]
                table(data_df)
                if any(filled):
                    for part in ("to", "subject", "body"):
                        data_df[f"message_{part}"] = [m[part] if m else "" for m in filled]
                buf = io.StringIO()
                data_df.to_csv(buf, index=False)
                st.download_button("download results (csv)", buf.getvalue(), "results.csv")
                if any(filled):
                    n = sum(1 for m in filled if m)
                    st.markdown(f"<p class='cl-section'>messages to send &nbsp; {n}</p>", unsafe_allow_html=True)
                    st.caption("drafts from the templates you saved. review them before sending; the csv above has them too.")
                    for k, m in enumerate(filled, 1):
                        if m:
                            body = html.escape(m["body"]).replace("\n", "<br>")
                            st.markdown(f"<div class='cl-card'><span class='cl-card-title'>row {k} · to {html.escape(m['to'])}"
                                        f"</span>{html.escape(m['subject'])}<br><br>{body}</div>", unsafe_allow_html=True)
            with st.expander("generated python code"):
                st.code(source, language=None)
    else:
        st.caption("the code appears once the rulebook has a decision.")

with tabs[6]:  # log
    if s.last_errors:
        st.markdown(f"<div class='cl-issue blocking'><b>refused</b> &nbsp;changes refused by the guardrails on the last turn:<br>"
                    + "<br>".join(html.escape(e) for e in s.last_errors) + "</div>", unsafe_allow_html=True)
    st.markdown("<p class='cl-section'>changes</p>", unsafe_allow_html=True)
    if s.changelog:
        table(pd.DataFrame([{"turn": c.turn, "version": c.version, "by": c.by, "op": c.op, "kind": c.kind,
                             "id": c.id, "reason": c.reason} for c in reversed(s.changelog)]))
    st.markdown(f"<p class='cl-section'>cost &nbsp; ${s.ledger.total:.4f}</p>", unsafe_allow_html=True)
    if s.ledger.calls:
        table(pd.DataFrame([c.model_dump() for c in s.ledger.calls]))
    st.caption(" · ".join(f"{k}: {v}" for k, v in CERTAINTY_HELP.items()))
