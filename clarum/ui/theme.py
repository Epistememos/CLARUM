"""Colours, fonts, and what is in assets/: stylesheets, browser code and drawings."""
from __future__ import annotations

from pathlib import Path
from string import Template

import streamlit as st

INK, BG, ACCENT = "#21201C", "#FDFDFC", "#221FC3"  # warm near-black ink, paper white, one ultramarine accent
CARD, PANEL, LINE = "#0B0B0A", "#F3F3F0", "#E4E3DE"  # black cards, light panels, hairline rules
HOVER = "#EDEDE9"  # hover and selection in the sidebar
DIM, GREY, SOFT, RED = "#6F6E69", "#8A8984", "#A3A1E8", "#C0392B"
SANS = '"Inter Tight", "Inter", "Segoe UI", sans-serif'
MONO = '"Cascadia Mono", "Cascadia Code", Consolas, "JetBrains Mono", monospace'

_ASSETS = Path(__file__).parent / "assets"
_VALUES = {"INK": INK, "BG": BG, "ACCENT": ACCENT, "CARD": CARD, "PANEL": PANEL, "LINE": LINE, "HOVER": HOVER, "DIM": DIM,
           "GREY": GREY, "SOFT": SOFT, "RED": RED, "SANS": SANS, "MONO": MONO}


def css(name: str) -> str:
    """A stylesheet from assets/, its $NAMES replaced by the values above."""
    return Template((_ASSETS / f"{name}.css").read_text(encoding="utf-8")).substitute(_VALUES)


def js(name: str) -> str:
    return (_ASSETS / f"{name}.js").read_text(encoding="utf-8")


def svg(name: str, width: str, style: str = "") -> str:
    """An ink drawing from assets/, in the colours above. The code that drew them is in git: clarum/ui/art.py, before 2026-12-28."""
    text = (_ASSETS / f"{name}.svg").read_text(encoding="utf-8").strip()
    return Template(text).substitute(_VALUES, SIZE=f"width:{width};height:auto;{style}")


def apply() -> None:
    st.markdown(f"<style>\n{css('theme')}</style>", unsafe_allow_html=True)
