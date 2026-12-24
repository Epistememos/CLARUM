"""Colours, fonts and the page's stylesheet (assets/theme.css)."""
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


def apply() -> None:
    st.markdown(f"<style>\n{css('theme')}</style>", unsafe_allow_html=True)
