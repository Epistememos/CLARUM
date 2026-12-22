"""CLARUM: test UI.   Run:  streamlit run app.py"""
from __future__ import annotations

import html
import io
import json
import re
from pathlib import Path

import pandas as pd
import streamlit as st

from clarum import actions, art, compiler, deploy, engine, export, google, messages, ontology, storage, testing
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
[data-testid="stBaseButton-secondary"]:disabled, [data-testid="stBaseButton-primary"]:disabled {{ background: #E9E8E4 !important; }}
[data-testid="stBaseButton-secondary"]:disabled *, [data-testid="stBaseButton-primary"]:disabled * {{ color: #A9A8A3 !important; }}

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
[data-testid="stCode"] * {{ text-transform: none !important; }}  /* code is shown exactly as it runs */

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

/* home: the poem set large and tight, then usage tiles (black, a blue square in the corner) */
.cl-poem p {{ font-size: 1.12rem !important; font-weight: 400; letter-spacing: -.012em; line-height: 1.5 !important; color: #3A3934;
  margin: 0 0 .9rem 0 !important; }}
.cl-poem p.blue {{ color: {ACCENT}; margin-bottom: 0 !important; }}
.cl-tiles {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: .6rem; margin-bottom: .4rem; }}
.cl-tile {{ position: relative; background: {CARD}; color: #F7F7F7; padding: .55rem .7rem .65rem .7rem; min-height: 5.6rem;
  display: flex; flex-direction: column; justify-content: space-between; }}
.cl-tile::after {{ content: ""; position: absolute; right: 0; bottom: 0; width: .65rem; height: .65rem; background: {ACCENT}; }}
.cl-tile .num {{ font-size: 2.5rem; font-weight: 500; letter-spacing: -.055em; line-height: 1; color: #fff; }}
.cl-tile .cap {{ font-size: .78rem; line-height: 1.25; color: #D9D8D3; padding-right: .8rem; }}

/* workflows page */
.cl-lede {{ color: {ACCENT}; font-size: 1rem; letter-spacing: -.012em; line-height: 1.4; margin: .35rem 0 .2rem 0; max-width: 46rem; }}
.cl-flash {{ border-left: 2px solid {ACCENT}; background: #ECECFA; padding: .35rem .7rem; font-size: .86rem; }}
.st-key-cl_api, .st-key-cl_google {{ background: {PANEL}; border-left: 2px solid #000; padding: .35rem .7rem; margin-top: .4rem; }}
.st-key-cl_api p, .st-key-cl_google p {{ font-size: .86rem; }}
.cl-tag {{ font-size: .64rem; font-weight: 500; text-transform: uppercase !important; letter-spacing: .01em; color: {DIM};
  border: 1px solid {LINE}; padding: .05rem .35rem; border-radius: 999px; white-space: nowrap; }}
.cl-tag.confirm {{ color: {ACCENT}; border-color: {ACCENT}; }}
[class*="st-key-act_"] {{ border-bottom: 1px solid {LINE}; padding: .1rem 0; }}
[class*="st-key-act_"] p {{ font-size: .84rem; }}
.cl-dot {{ display: inline-block; width: .5rem; height: .5rem; border-radius: 50%; background: {GREY}; margin-right: .45rem; }}
.cl-dot.on {{ background: {ACCENT}; box-shadow: 0 0 0 3px rgba(34,31,195,.15); }}
[class*="st-key-card_"] {{ border-bottom: 1px solid {LINE}; padding: .45rem 0 .5rem 0; }}
[class*="st-key-card_"] [data-testid="stBaseButton-tertiary"] p {{ font-size: 1rem !important; font-weight: 500 !important;
  letter-spacing: -.02em; color: #000; }}
.cl-track {{ display: flex; align-items: center; gap: .4rem; flex-wrap: wrap; margin: .15rem 0 0 0; font-size: .74rem; }}
.cl-track b {{ flex: 0 0 1.2rem; height: 1px; background: {LINE}; }}
.cl-track .st {{ display: inline-flex; align-items: baseline; gap: .3rem; color: {GREY}; white-space: nowrap; }}
.cl-track .st i {{ width: .5rem; height: .5rem; border-radius: 50%; border: 1px solid {GREY}; display: inline-block; align-self: center; }}
.cl-track .st em {{ font-style: normal; color: {GREY}; }}
.cl-track .done {{ color: {INK}; }} .cl-track .done i {{ background: {ACCENT}; border-color: {ACCENT}; }}
.cl-track .done em {{ color: {DIM}; }}
.cl-track .now {{ color: #000; font-weight: 500; }} .cl-track .now i {{ border: 2px solid #000; }}
.cl-track .now em {{ color: {ACCENT}; font-weight: 400; }}
.cl-th {{ font-size: .66rem; font-weight: 500; color: {DIM}; text-transform: uppercase !important; letter-spacing: .01em;
  border-bottom: 1px solid {INK}; padding-bottom: .2rem; }}
[class*="st-key-row_"] {{ border-bottom: 1px solid {LINE}; padding: .15rem 0 .25rem 0; }}
[class*="st-key-row_"] p {{ font-size: .84rem; }}
.cl-blue {{ color: {ACCENT}; }}
.cl-why {{ font-size: .76rem; color: {DIM}; }}
[data-testid="stBaseButton-tertiary"] {{ padding: 0 !important; min-height: 0 !important; justify-content: flex-start !important; }}
[data-testid="stBaseButton-tertiary"] p {{ font-size: .88rem !important; color: {INK}; text-align: left; }}
[data-testid="stBaseButton-tertiary"]:hover p {{ color: {ACCENT} !important; }}
.cl-steps .live {{ color: {ACCENT}; margin-left: .4rem; }}
.cl-steps .live::before {{ content: ""; display: inline-block; width: .5rem; height: .5rem; border-radius: 50%;
  background: {ACCENT}; box-shadow: 0 0 0 3px rgba(34,31,195,.15); margin-right: .35rem; vertical-align: .02rem; }}

/* sidebar: one component fills it (brand row, menu, recents, budget row). Streamlit's own header is hidden;
   the panel icon in the brand row presses its collapse button. */
[data-testid="stSidebarHeader"] {{ display: none !important; }}
[data-testid="stSidebarUserContent"] {{ padding: .65rem .7rem .65rem .7rem !important; }}
[data-testid="stSidebarContent"] {{ overflow: hidden !important; }}
[data-testid="stDialog"] [data-testid="stVerticalBlock"] {{ gap: .45rem; }}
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


def recent_items(sessions: list[dict]) -> list[dict]:
    """The sidebar's recents: most recently active first (storage already sorts them)."""
    return [{"id": x["id"], "title": x["title"], "phase": PHASE_LABEL[x["phase"]], "complete": x["phase"] == "complete",
             "live": deploy.live_version(x["id"])} for x in sessions]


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


# ---- graph helpers ---------------------------------------------------------------------------

def graph_details(sel: str, s: engine.Session, o: ontology.Ontology, titles: dict[str, str], can_open: bool = False) -> None:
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
        if can_open and sid in titles and st.button("open this rulebook", type="primary", key=f"open_{sid}"):
            open_session(sid)
            show_workflow()
            st.rerun()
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


# ---- sidebar ---------------------------------------------------------------------------------

sessions = storage.list_sessions()
wanted = st.query_params.get("session")  # direct link: ?session=<id>
if wanted and "session" not in st.session_state and any(x["id"] == wanted for x in sessions):
    st.session_state.session = storage.load(wanted)
    st.session_state.view = "workflow"
if "view" not in st.session_state and st.query_params.get("view") == "workflows":
    st.session_state.view = "manage"
st.session_state.setdefault("view", "home")  # home: poem, usage, graph | manage: workflows and deploys | workflow
view = st.session_state.view
home = view in ("home", "manage")  # no workflow open


def show_workflow(new: bool = False) -> None:
    """Leave home for a workflow. A new one reuses the blank workflow (and the settings chosen on the home page)."""
    if new and current().transcript:
        st.session_state.session = engine.Session()
    st.session_state.view = "workflow"
    st.session_state.pop("graph_sel", None)

@st.dialog("settings")
def settings_dialog() -> None:
    s = current()
    cfg = s.settings
    before = cfg.model_dump()
    c1, c2 = st.columns(2)
    cfg.user_mode = c1.radio("Expert", ["non_technical", "technical"], index=["non_technical", "technical"].index(cfg.user_mode),
                             format_func=lambda v: "Non-technical" if v == "non_technical" else "Technical")
    cfg.domain = c2.radio("Domain", ["compliance", "operations"], index=["compliance", "operations"].index(cfg.domain),
                          format_func=str.capitalize)
    models = list(PRICES)
    cfg.model = c1.selectbox("Interviewer model", models, index=models.index(cfg.model) if cfg.model in models else 0)
    cfg.tester_model = c2.selectbox("Tester model", models, index=models.index(cfg.tester_model) if cfg.tester_model in models else 0)
    cfg.effort = c1.select_slider("Effort", ["low", "medium", "high"], value=cfg.effort)
    cfg.budget_usd = c2.number_input("Budget per interview (USD)", min_value=0.05, value=float(cfg.budget_usd), step=0.25)
    cfg.max_suggestions = st.slider("Best-practice suggestions", 0, 10, cfg.max_suggestions)
    cfg.mask_pii = st.checkbox("Mask personal data", cfg.mask_pii)
    cfg.web_search = st.checkbox("Web search for best practices", cfg.web_search)
    cfg.use_fallbacks = st.checkbox("Refusal fallback", cfg.use_fallbacks)
    if s.transcript and cfg.model_dump() != before:
        storage.save(s)  # only when a setting really changed: viewing never reorders the list
    st.caption("these settings apply to the next workflow you start." if not s.transcript else
               "these settings belong to the open workflow. a new workflow starts with the defaults.")
    if st.button("done", type="primary"):
        st.rerun()


with st.sidebar:
    s = current()
    saved_ids = {x["id"] for x in sessions}
    if home:
        total = storage.usage()
        foot = {"cost": f"${total['spent']:.3f} spent", "share": 0,
                "sub": f"across {total['workflows']} workflow{'s' if total['workflows'] != 1 else ''}"}
    else:
        spent, budget = s.ledger.total, s.settings.budget_usd
        foot = {"cost": f"${spent:.3f} of ${budget:.2f}", "share": spent / budget if budget else 1.0,
                "sub": f"{s.settings.model.removeprefix('claude-')} · {s.settings.effort} effort"}
    sel = None if home or s.id not in saved_ids else s.id
    res = session_list(recent_items(sessions), sel, foot, art.ivy_hanging("46%"), view=view)
    if res.manage:
        if s.transcript:
            st.session_state.session = engine.Session()
        st.session_state.view = "manage"
        st.rerun()
    if res.home:
        if s.transcript:
            st.session_state.session = engine.Session()
        st.session_state.view = "home"
        st.rerun()
    if res.new:
        show_workflow(new=True)
        st.rerun()
    if res.open:
        open_session(res.open)
        show_workflow()
        st.rerun()
    if res.action:
        with st.spinner("working..."):
            run_action(res.action["id"], res.action["action"])
        show_workflow()
        st.rerun()
    if res.settings:
        settings_dialog()
    s = current()


# ---- home --------------------------------------------------------------------------------------

POEM = [  # "mimesis", written for clarum. the last stanza is set in blue.
    ["the child learns a word by watching a mouth.",
     "the hand learns a knot by watching a hand.",
     "the moth puts on the bark, the hoverfly the wasp,",
     "and half the meadow is pretending to be the other half."],
    ["we want what we see wanted.",
     "a thing is worth the eyes upon it;",
     "a fashion is one wish, copied until it runs,",
     "a market is a rumour that came to believe itself."],
    ["every craft is a copy that learned to stand:",
     "the apprentice at the elbow, the clerk at the ledger,",
     "the rule that began as one person's habit",
     "and outlived the person."],
    ["so we copy with care.",
     "we write the habit down, word by word,",
     "until the copy can stand without the hand,",
     "and the world, still imitating, turns."],
]


def home_page(sessions: list[dict]) -> None:
    p1, p2 = st.columns([3, 1], vertical_alignment="center")
    with p1:
        stanzas = "".join(f"<p class='{'blue' if i == len(POEM) - 1 else ''}'>" + "<br>".join(html.escape(l) for l in lines) + "</p>"
                          for i, lines in enumerate(POEM))
        st.markdown(f"<div class='cl-steps'><span class='now'>mimesis</span></div><div class='cl-poem'>{stanzas}</div>",
                    unsafe_allow_html=True)
    with p2:
        show(art.rose_vine("62%"))

    u = storage.usage()
    o = ontology.load()
    used = o.in_use()
    assets = [e for e in used if not o.is_category(e)]
    shared = [e for e in assets if len(o.rulebooks_for(e)) > 1]
    tiles = [(u["workflows"], f"rulebooks, {u['done']} done"), (u["rules"], "rules written down"),
             (u["answers"], "answers from experts"), (u["tests"], "approved regression tests"),
             (len(shared), f"shared assets, of {len(assets)}"), (f"${u['spent']:.2f}", f"spent over {u['calls']} model calls")]
    st.markdown("<p class='cl-section'>usage</p><div class='cl-tiles'>"
                + "".join(f"<div class='cl-tile'><div class='num'>{html.escape(str(n))}</div><div class='cap'>{html.escape(c)}</div></div>"
                          for n, c in tiles) + "</div>", unsafe_allow_html=True)

    titles = {x["id"]: x["title"] for x in sessions}
    data = ontology.graph_all(o, titles)
    st.markdown("<p class='cl-section'>all rulebooks</p>", unsafe_allow_html=True)
    if not data["nodes"]:
        st.caption("no rulebook is mapped to the ontology yet. open one, then map it from its graph tab.")
        return
    mapped = len({l.session_id for l in o.links})
    st.markdown(f"<div class='cl-legend'><span class='cl-swatch' style='background:{BG};border:1px solid {INK};margin-left:0'></span>rulebook"
                f"<span class='cl-swatch' style='background:{ACCENT}'></span>asset"
                f"<span class='cl-swatch' style='background:{ACCENT};box-shadow:0 0 6px 3px rgba(34,31,195,.3)'></span>category"
                f" &nbsp;·&nbsp; {len(assets)} assets, {mapped} of {u['workflows']} rulebooks mapped</div>", unsafe_allow_html=True)
    gres = force_graph(data, height=520, key="graph_home")
    if gres.select == "-":
        st.session_state.pop("home_sel", None)
    elif gres.select:
        st.session_state.home_sel = gres.select
    st.caption("click a node to focus it: a flat map of what it connects to, each line named by its relationship. "
               "click a neighbour to move on; esc, a click on empty space or back to 3d returns. drag to turn, scroll to zoom.")
    if st.session_state.get("home_sel"):
        graph_details(st.session_state.home_sel, current(), o, titles, can_open=True)


# the address follows the page, so a reload stays where you are
_want = {"home": {}, "manage": {"view": "workflows"}}.get(view, {"session": s.id} if s.transcript else {})
if dict(st.query_params) != _want:
    st.query_params.from_dict(_want)


# ---- workflows: manage and deploy -----------------------------------------------------------------

API_PORT = 8600


@st.dialog("delete workflow")
def delete_dialog(sid: str, title: str) -> None:
    st.markdown(f"delete **{html.escape(title)}**? its rulebook, chat, tests and deployed versions are removed. "
                "this cannot be undone.")
    c1, c2 = st.columns(2)
    if c1.button("delete", type="primary", width="stretch"):
        storage.delete(sid)
        deploy.remove(sid)
        o = ontology.load()
        o.links = [l for l in o.links if l.session_id != sid]
        ontology.save(o)
        if current().id == sid:
            st.session_state.session = engine.Session()
        st.session_state.flash = f"deleted {title}."
        st.rerun()
    if c2.button("cancel", width="stretch"):
        st.rerun()


def deploy_session(sid: str) -> None:
    s = storage.load(sid)
    try:
        m = deploy.deploy(sid, s.workflow, [])  # deploy runs the checklist again itself
    except deploy.DeployError as e:
        st.session_state.flash = "not deployed: " + "; ".join(e.problems)
        return
    s.say(f"Deployed version {m['version']}: {m['tests_passed']} regression tests passed. "
          f"It answers at POST /workflows/{sid}/run while the api runs.", "system")
    storage.save(s)
    st.session_state.flash = f"{m['name']} v{m['version']} is live."


def example_record(wf) -> dict:
    """A record to try: the first approved test case, otherwise the inputs' examples."""
    if wf.tests:
        return dict(wf.tests[0].record)
    return {i.id: (i.example or (i.allowed_values[0] if i.allowed_values else "")) for i in wf.inputs}


def gtools():
    """Google's MCP servers with the signed-in account, or None when Google is not connected."""
    if not google.signed_in():
        return None
    if "gtools" not in st.session_state:
        st.session_state.gtools = google.Tools()
    return st.session_state.gtools


def google_panel() -> None:
    with st.container(key="cl_google"):
        if google.signed_in():
            g1, g2, g3 = st.columns([4, 1, 1], vertical_alignment="center")
            g1.markdown("<span class='cl-dot on'></span>google connected: gmail, drive, docs and sheets.", unsafe_allow_html=True)
            if g2.button("check tools", width="stretch"):
                found = []
                for product in google.SERVERS:
                    try:
                        found.append(f"{product}: {len(gtools().list_tools(product))} tools")
                    except Exception as e:
                        found.append(f"{product}: {type(e).__name__}: {str(e)[:120]}")
                st.session_state.flash = " · ".join(found)
                st.rerun()
            if g3.button("sign out", width="stretch"):
                google.sign_out()
                st.session_state.pop("gtools", None)
                st.rerun()
        elif google.has_client():
            g1, g2 = st.columns([5, 1], vertical_alignment="center")
            g1.markdown("<span class='cl-dot'></span>google not connected. signing in opens your browser once; the token "
                        "stays on this computer.", unsafe_allow_html=True)
            if g2.button("sign in with google", type="primary", width="stretch"):
                try:
                    with st.spinner("waiting for you to finish in the browser..."):
                        google.sign_in()
                    st.session_state.flash = "google connected."
                except Exception as e:
                    st.session_state.flash = f"google sign-in failed: {e}"
                st.rerun()
        else:
            st.markdown("<span class='cl-dot'></span>google not set up. once: open google's "
                        f"<a href='{google.QUICK_SETUP}' target='_blank'>quick setup</a>, create a desktop oauth client "
                        "for an ai agent, download its json and add it here.", unsafe_allow_html=True)
            up = st.file_uploader("oauth client json", type=["json"], key="gclient", label_visibility="collapsed")
            if up is not None:
                try:
                    data = json.loads(up.getvalue())
                    assert "installed" in data or "web" in data
                except Exception:
                    st.error("that is not an oauth client file (it should have an \"installed\" section).")
                else:
                    google.GOOGLE_DIR.mkdir(parents=True, exist_ok=True)
                    google.CLIENT_FILE.write_bytes(up.getvalue())
                    st.session_state.flash = "oauth client saved. now sign in with google."
                    st.rerun()


@st.dialog("run")
def run_dialog(sid: str, name: str) -> None:
    st.markdown(f"run **{html.escape(name)}** on a google sheet or a file. each row is decided by the live version; "
                "what the rulebook asks for then waits in the outbox.")
    url = st.text_input("google sheet (link)", placeholder="https://docs.google.com/spreadsheets/d/...",
                        disabled=not google.signed_in(), help=None if google.signed_in() else "connect google first (connections)")
    up = st.file_uploader("or a file (csv or excel)", type=["csv", "xlsx", "xls"])
    if st.button("run", type="primary", width="stretch"):
        try:
            if url.strip():
                rows, sheet = actions.read_sheet(gtools(), url)
                run, _ = actions.start(sid, rows, "google sheet", sheet)
            elif up is not None:
                df = pd.read_csv(up, dtype=str) if up.name.endswith(".csv") else pd.read_excel(up, dtype=str)
                run, _ = actions.start(sid, df.fillna("").to_dict("records"), f"file {up.name}")
            else:
                st.error("give a sheet link or a file.")
                return
        except Exception as e:
            st.error(f"run failed: {e}")
            return
        counts = ", ".join(f"{n} {o}" for o, n in run.counts.items())
        st.session_state.flash = f"ran {run.rows} rows ({counts}). {len(run.actions)} action(s) wait below."
        st.session_state.wf_tab_next = "outbox"  # applied before the view control is drawn
        st.rerun()


@st.dialog("use the api", width="large")
def api_dialog(sid: str) -> None:
    s, info = storage.load(sid), deploy.summary(sid)
    m = deploy.manifest(sid, info["live"])
    api = deploy.api_status()
    url = f"{deploy.api_url(api['port'] if api else API_PORT)}/workflows/{sid}/run"
    body = json.dumps(example_record(s.workflow), ensure_ascii=False)
    st.markdown(f"<div class='cl-why'>live v{info['live']} · deployed {html.escape(m['deployed'].replace('T', ' '))} · "
                f"{m['tests_passed']} tests passed · code sha256 {m['sha256'][:12]}"
                + ("" if api else " · the api is stopped: start it under connections") + "</div>", unsafe_allow_html=True)
    st.code(f"curl -X POST {url} -H \"Content-Type: application/json\" -d '{body}'", language="bash")
    st.code(f"Invoke-RestMethod -Method Post -Uri {url} -ContentType application/json -Body '{body}'", language="powershell")
    st.caption("several records at once: send {\"records\": [ ... ]}. the answer has the outcome, the reason, the computed "
               "values, and the message to send when a template is saved for that outcome.")
    recent = deploy.runs(sid, last=8)
    if recent:
        table(pd.DataFrame([{**r, "at": r["at"].replace("T", " ")} for r in reversed(recent)]))


KIND = {"report": "report", "draft": "draft", "send": "send", "writeback": "write back"}


def outbox_panel() -> None:
    runs = [r for r in actions.recent(12) if r.actions]
    if not runs:
        st.caption("nothing waits. each run puts what its rulebook asks for here: reports, drafts, sending, writing "
                   "results back. nothing leaves until you click.")
        return
    tools = gtools()
    for n, run in enumerate(runs):
        open_ = [a for a in run.actions if a.status == "pending"]
        counts = ", ".join(f"{n} {o}" for o, n in run.counts.items())
        head = f"{run.workflow} v{run.version} · {run.source} · {run.started.replace('T', ' ')} · {run.rows} rows ({counts})"
        with st.expander(head + (f" · {len(open_)} waiting" if open_ else " · done"), expanded=bool(open_) or n == 0):
            free = [a for a in open_ if not a.needs_confirm and not (a.kind == "draft" and tools is None)]
            if free and st.button(f"create all {len(free)} reports and drafts", key=f"all_{run.id}"):
                for a in free:
                    actions.do(run, a.id, tools)
                st.rerun()
            for a in run.actions:
                with st.container(key=f"act_{a.id}"):
                    c = st.columns([0.8, 4.2, 2.6, 1.4], vertical_alignment="center")
                    c[0].markdown(f"<span class='cl-tag {'confirm' if a.needs_confirm else ''}'>{KIND[a.kind]}</span>",
                                  unsafe_allow_html=True)
                    c[1].markdown(html.escape(a.title))
                    if a.status == "done":
                        if a.result.startswith("http"):
                            c[2].markdown(f"<a href='{html.escape(a.result)}' target='_blank'>open</a> · done", unsafe_allow_html=True)
                        elif a.result.endswith(".md") and Path(a.result).exists():
                            c[2].download_button("download .md", Path(a.result).read_bytes(), Path(a.result).name, key=f"dl_{a.id}")
                        else:
                            c[2].markdown(f"done · {html.escape(a.result[:40])}")
                    elif a.status == "cancelled":
                        c[2].markdown("cancelled")
                    else:
                        c[2].markdown(f"<span class='cl-why'>{html.escape(a.error) if a.error else 'waiting'}</span>",
                                      unsafe_allow_html=True)
                        with c[3]:
                            if a.needs_confirm:
                                with st.popover("confirm", width="stretch"):
                                    p = a.preview
                                    if a.kind == "send":
                                        st.markdown(f"send to **{html.escape(p.get('to', ''))}**: *{html.escape(p['subject'])}*")
                                        st.text(p["body"])
                                    else:
                                        st.markdown(f"write {len(p['values']) - 1} results into range **{p['range']}** of the sheet "
                                                    "(two new columns to the right of the data).")
                                        st.dataframe(pd.DataFrame(p["values"][1:6], columns=p["values"][0]), hide_index=True)
                                    if st.button("confirm: " + KIND[a.kind], key=f"ok_{a.id}", type="primary", width="stretch"):
                                        actions.do(run, a.id, tools, confirmed=True)
                                        st.rerun()
                                    if st.button("cancel", key=f"no_{a.id}", width="stretch"):
                                        actions.cancel(run, a.id)
                                        st.rerun()
                            else:
                                if st.button("create", key=f"do_{a.id}", type="primary", width="stretch",
                                             disabled=a.kind == "draft" and tools is None,
                                             help="connect google first" if a.kind == "draft" and tools is None else None):
                                    actions.do(run, a.id, tools)
                                    st.rerun()
                    if a.kind == "report" and a.status != "cancelled":
                        with st.expander("preview"):
                            st.markdown(a.preview["body"])


def api_panel() -> None:
    api = deploy.api_status()
    with st.container(key="cl_api"):
        a1, a2 = st.columns([5, 1], vertical_alignment="center")
        if api:
            a1.markdown(f"<span class='cl-dot on'></span>api running at <code>{deploy.api_url(api['port'])}</code>"
                        f" &nbsp;·&nbsp; {len(deploy.live_workflows())} live workflow(s) answer there", unsafe_allow_html=True)
            if a2.button("stop api", width="stretch"):
                deploy.stop_api()
                st.rerun()
        else:
            a1.markdown(f"<span class='cl-dot'></span>api stopped. while it runs, other programs on this computer can send "
                        f"records to live workflows (port {API_PORT}).", unsafe_allow_html=True)
            if a2.button("start api", type="primary", width="stretch"):
                try:
                    deploy.start_api(API_PORT)
                except deploy.DeployError as e:
                    st.session_state.flash = str(e)
                st.rerun()


EARLY = ("intake", "clarify", "best_practices")


def workflow_state(s) -> dict:
    """Where a workflow stands on the way to live, and the one next step."""
    wf, sid = s.workflow, s.id
    key = (sid, wf.version)  # the checklist is run again with today's checks, once per version
    cache = st.session_state.setdefault("fresh_checks", {})
    if key not in cache:
        cache[key] = (deploy.fresh_blocking(wf), deploy.preflight(wf))
    blocking, problems = cache[key]
    info = deploy.summary(sid)
    live = info["live"]
    failing = next((p for p in problems if "regression tests fail" in p), "")
    if blocking or s.phase in EARLY:
        nxt = ("interview", f"answer {len(blocking)} open item{'s' if len(blocking) != 1 else ''}" if blocking else "continue the interview",
               "the checklist still has open items; the interview asks about each one." if blocking else
               "the interview is not finished yet.")
    elif not wf.tests:
        nxt = ("interview", "test it", "run a test round in the chat, review it, and approve it as the regression suite.")
    elif failing:
        nxt = ("interview", "fix failing tests", failing)
    elif live != wf.version and not problems:
        nxt = ("deploy", f"deploy v{wf.version}", "everything is checked: deploying freezes this version and makes it live.")
    elif live is not None:
        nxt = ("run", "run", "run it on a google sheet or a file; what it asks for waits in the outbox.")
    else:
        nxt = ("interview", "open", problems[0] if problems else "")
    steps = [
        ("interview", not blocking and s.phase not in EARLY,
         f"{len(blocking)} to answer" if blocking else PHASE_LABEL[s.phase] if s.phase in EARLY else "done"),
        ("tests", bool(wf.tests) and not failing,
         "failing" if failing else f"{len(wf.tests)} approved" if wf.tests else "none yet"),
        ("live", live is not None,
         f"v{live}" + (f", v{wf.version} ready" if live != wf.version and not problems else "") if live is not None
         else f"stopped (v{info['versions'][-1]})" if info["versions"] else "not deployed"),
        ("runs", info["runs"] > 0, f"{info['runs']} request{'s' if info['runs'] != 1 else ''}"),
    ]
    return {"next": nxt, "steps": steps, "info": info, "live": live, "problems": problems}


def track_html(steps: list) -> str:
    now = next((i for i, (_, done, _) in enumerate(steps) if not done), len(steps))
    out = []
    for i, (name, done, detail) in enumerate(steps):
        cls = "done" if done else "now" if i == now else "todo"
        out.append(f"<span class='st {cls}'><i></i>{name}<em>{html.escape(detail)}</em></span>")
    return "<div class='cl-track'>" + "<b></b>".join(out) + "</div>"


def workflow_card(x: dict, s) -> None:
    st_ = workflow_state(s)
    sid, wf, live, info = s.id, s.workflow, st_["live"], st_["info"]
    kind, label, why = st_["next"]
    with st.container(key=f"card_{sid}"):
        c1, c2, c3 = st.columns([6, 1.5, 0.45], vertical_alignment="center")
        with c1:
            if st.button(x["title"], key=f"open_{sid}", type="tertiary", help="open this workflow"):
                open_session(sid)
                show_workflow()
                st.rerun()
            st.markdown(track_html(st_["steps"]), unsafe_allow_html=True)
        if c2.button(label, key=f"next_{sid}", type="primary", width="stretch"):
            if kind == "deploy":
                deploy_session(sid)
                st.session_state.get("fresh_checks", {}).pop((sid, wf.version), None)
                st.rerun()
            elif kind == "run":
                run_dialog(sid, x["title"])
            else:
                s2 = open_session(sid)
                engine.refresh_analysis(s2)  # the checklist saved in the workflow can predate today's checks
                open_items = engine.blocking_issues(s2)
                if open_items and s2.phase not in EARLY:
                    s2.phase, s2.question = "clarify", None
                if open_items:
                    s2.say(f"{len(open_items)} item(s) are open in the checklist (see the checklist tab). Send any message, "
                           "for example \"continue\", and I will ask about them one at a time.", "system")
                    storage.save(s2)
                show_workflow()
                st.rerun()
        with c3.popover("", icon=":material/more_horiz:", width="stretch"):
            if st.button("open", key=f"o2_{sid}", width="stretch"):
                open_session(sid)
                show_workflow()
                st.rerun()
            if live is not None:
                if kind != "run" and st.button(f"run v{live}", key=f"run_{sid}", width="stretch"):
                    run_dialog(sid, x["title"])
                if st.button("use the api", key=f"api_{sid}", width="stretch"):
                    api_dialog(sid)
            for v in reversed(info["versions"]):
                if v != live and st.button(f"make v{v} live", key=f"back_{sid}_{v}", width="stretch"):
                    deploy.set_live(sid, v)
                    st.session_state.flash = f"{x['title']}: v{v} is live."
                    st.rerun()
            if live is not None and st.button("stop answering", key=f"stop_{sid}", width="stretch"):
                deploy.set_live(sid, None)
                st.session_state.flash = f"{x['title']} no longer answers requests."
                st.rerun()
            if st.button("delete workflow", key=f"del_{sid}", width="stretch", disabled=live is not None,
                         help="stop answering first" if live is not None else None):
                delete_dialog(sid, x["title"])
        st.markdown(f"<div class='cl-why'>{html.escape(why)}</div>", unsafe_allow_html=True)


def manage_page(sessions: list[dict]) -> None:
    st.markdown("<div class='cl-steps'><span class='now'>workflows</span></div><h1 class='cl-title'>your workflows</h1>"
                "<div class='cl-lede'>take each workflow from interview to live: answer what is left, approve its tests, "
                "deploy it, then run it. nothing leaves CLARUM until you confirm.</div>", unsafe_allow_html=True)
    if st.session_state.get("flash"):
        st.markdown(f"<div class='cl-flash'>{html.escape(st.session_state.pop('flash'))}</div>", unsafe_allow_html=True)

    waiting = len(actions.pending(actions.recent(12)))
    conn = "google on" if google.signed_in() else "google off"
    labels = {"workflows": f"workflows · {len(sessions)}", "outbox": f"outbox · {waiting}" if waiting else "outbox",
              "connections": f"connections · {conn}"}
    if "wf_tab_next" in st.session_state:
        st.session_state.wf_tab = st.session_state.pop("wf_tab_next")
    tab = st.segmented_control("view", list(labels), format_func=labels.get, key="wf_tab", default="workflows",
                               label_visibility="collapsed") or "workflows"

    if tab == "workflows":
        if not sessions:
            st.caption("no workflow yet: start one with new workflow in the sidebar.")
        for x in sessions:
            try:
                s = storage.load(x["id"])
            except Exception:
                continue
            workflow_card(x, s)
    elif tab == "outbox":
        outbox_panel()
    else:
        st.markdown("<p class='cl-section'>google</p>", unsafe_allow_html=True)
        google_panel()
        st.caption("through google's own mcp servers, with your sign-in. reports become docs in your drive, messages "
                   "become gmail drafts; sending and changing a sheet wait for your confirm in the outbox.")
        st.markdown("<p class='cl-section'>local api</p>", unsafe_allow_html=True)
        api_panel()
        st.caption("for other programs: each live workflow answers POST /workflows/<id>/run. see use the api in its menu.")


if view == "home":
    home_page(sessions)
    st.stop()
if view == "manage":
    manage_page(sessions)
    st.stop()


# ---- header ----------------------------------------------------------------------------------

title = storage.display_title(s) if s.transcript else "new workflow"
now = PHASE_LABEL[s.phase]
trail = "".join(f"<span class='{'now' if PHASE_LABEL[p] == now else ''}'><i>/{k}</i>{PHASE_LABEL[p]}</span>"
                for k, p in enumerate(PHASES, 1))
if (lv := deploy.live_version(s.id)) is not None:
    trail += f"<span class='live'>live v{lv}</span>"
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

        if wf.decisions:
            st.markdown("<p class='cl-section'>reports</p>", unsafe_allow_html=True)
            st.caption("the reports this workflow produces, if any: one per run of a sheet or file, or one per case. "
                       "code fills every figure. run reports: {total}, {count:result}, {percent:result}, {sum:value}, "
                       "{cases:result}, {outcomes}. case reports: any value, {outcome}, {reasons}. both: {date}, {workflow}.")
            if st.button("draft reports with claude", disabled=s.question is not None):
                act(engine.draft_reports, s, spinner="drafting...")
            results = [o.id for o in wf.outcomes]
            shown = {r.id: ("saved", r.model_dump()) for r in wf.reports}
            shown.update({rid: ("draft, not saved", d) for rid, d in s.report_drafts.items()})
            for rid, (state, cur) in list(shown.items()) + [("", ("new", {}))]:
                with st.expander(f"{rid} · {state}" if rid else "add a report", expanded=state.startswith("draft")):
                    if cur.get("why"):
                        st.caption(cur["why"])
                    with st.form(f"rep_{rid or 'new'}"):
                        f1, f2 = st.columns([1, 2])
                        name = f1.text_input("name", rid, disabled=bool(rid))
                        title = f2.text_input("title", cur.get("title") or "")
                        f3, f4, f5 = st.columns([1, 2, 2])
                        scope = f3.radio("one per", ["run", "case"], index=1 if cur.get("scope") == "case" else 0, horizontal=True)
                        outs = f4.multiselect("for results (case reports)", results, [o for o in (cur.get("outcomes") or []) if o in results])
                        audience = f5.text_input("for whom", cur.get("audience") or "")
                        body = st.text_area("body (markdown)", cur.get("body") or "", height=180)
                        if st.form_submit_button("save report"):
                            errs = engine.save_report(s, rid or name, title, scope, outs, audience, body)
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
        if gres.select == "-":
            st.session_state.pop("graph_sel", None)
        elif gres.select:
            st.session_state.graph_sel = gres.select
        st.caption("click a node to focus it: a flat map of what it connects to, each line named by its relationship, and its "
                   "details below. click a neighbour to move on; esc, a click on empty space or back to 3d returns. "
                   "drag to turn, drag a node to move it, shift-drag to pan, scroll to zoom, double-click to reset.")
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
