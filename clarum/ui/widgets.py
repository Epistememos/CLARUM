"""Small pieces every page uses."""
from __future__ import annotations

import html
import json
import re

import pandas as pd
import streamlit as st

from .theme import ACCENT, BG, INK


def markup(text: str) -> None:
    """Our own HTML. Anything from a session, a file or the model must go through html.escape first."""
    st.markdown(text, unsafe_allow_html=True)


def section(title: str) -> None:
    markup(f"<p class='cl-section'>{title}</p>")


def notice(message: str) -> None:
    if message:
        markup(f"<div class='cl-flash'>{html.escape(message)}</div>")


def card(title: str, body: str) -> None:
    """A black card. Both parts are HTML."""
    markup(f"<div class='cl-card'><span class='cl-card-title'>{title}</span>{body}</div>")


def md_html(text: str) -> str:
    """Tiny Markdown subset (bold, italic, code, line breaks) rendered safely as HTML."""
    t = html.escape(text)
    t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<!\*)\*(?!\s)(.+?)(?<!\s)\*(?!\*)", r"<i>\1</i>", t)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    return t.replace("\n", "<br>")


def drawing(svg: str, align: str = "") -> None:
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


def read_table(upload) -> pd.DataFrame:
    """An uploaded CSV or Excel file, every cell as text."""
    return pd.read_csv(upload, dtype=str) if upload.name.endswith(".csv") else pd.read_excel(upload, dtype=str)


_SWATCH = {
    "category": f"background:{ACCENT};box-shadow:0 0 6px 3px rgba(34,31,195,.3)",
    "asset": f"background:{ACCENT}",
    "rulebook": f"background:{BG};border:1px solid {INK}",
    "confirmed": f"background:{INK}",
    "stated": f"background:{INK};opacity:.6",
    "inferred": f"background:{BG};border:1px dashed {ACCENT}",
    "suggested": f"background:{BG};border:1px solid {ACCENT}",
}


def legend(*names: str, note: str = "") -> None:
    """What the dots of a graph mean."""
    dots = "".join(f"<span class='cl-swatch' style='{_SWATCH[n]}{'' if i else ';margin-left:0'}'></span>{n}" for i, n in enumerate(names))
    markup(f"<div class='cl-legend'>{dots}{note}</div>")
