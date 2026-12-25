"""Small interactive components (Streamlit components v2, no external libraries). Their code is in assets/.

* session_list: Claude-style sidebar: brand row with hide and settings icons, new workflow, search,
  recents (click opens; the ··· button or a right-click opens re-check / skip phase / export) and a budget row.
* call_board: the question cards and the transcript of a live call. Returns triggers: close (card id), reopen (card id).
* force_graph: Obsidian-style 3D force-directed graph (drag to turn, drag a node to move it,
  scroll to zoom, hover highlights neighbours). A click focuses a node: it moves to the middle of a flat
  map with its neighbours around it, each line named by its relationship, and is reported to Python. Drawn on a canvas with
  its own small perspective projection, so no 3D library is needed.

All text coming from sessions or the model is inserted with textContent / canvas fillText,
never as HTML.
"""
from __future__ import annotations

import streamlit as st

from .theme import ACCENT, BG, DIM, INK, css, js

_component = st.components.v2.component
_session_list = _component("clarum_session_list", css=css("sidebar"), js=js("sidebar"))
_force_graph = _component("clarum_force_graph", css=css("graph"), js=js("graph"))
_cookie = _component("clarum_cookie", js=js("cookie"))
_autoscroll = _component("clarum_autoscroll", js=js("autoscroll"))
_call_board = _component("clarum_call_board", css=css("call"), js=js("call"))
_rotating_quote = _component("clarum_quote", css=css("quote"), js=js("quote"))


def session_list(items: list[dict], current: str | None, foot: dict, art_svg: str = "", view: str = "", user: str = "", key: str = "sessions"):
    """Claude-style sidebar. Returns triggers: home, manage, account, open (id), new, action ({id, action}), settings."""
    return _session_list(data={"items": items, "current": current, "foot": foot, "art": art_svg, "view": view, "user": user}, key=key,
                         on_open_change=lambda: None, on_action_change=lambda: None, on_new_change=lambda: None,
                         on_settings_change=lambda: None, on_home_change=lambda: None, on_manage_change=lambda: None,
                         on_account_change=lambda: None)


def force_graph(graph: dict, height: int = 560, key: str = "graph"):
    colors = {"bg": BG, "ink": INK, "accent": ACCENT, "dim": DIM, "glow": "rgba(34,31,195,.28)", "glow0": "rgba(34,31,195,0)"}
    return _force_graph(data={**graph, "colors": colors, "height": height}, key=key, on_select_change=lambda: None)


def call_board(data: dict, key: str = "call_board"):
    return _call_board(data=data, key=key, on_close_change=lambda: None, on_reopen_change=lambda: None)


def cookie(name: str, value: str) -> None:
    """Keep a value in the browser for a month; an empty one is removed."""
    _cookie(data={"name": name, "value": value}, key="cookie")


def autoscroll(container_key: str, length: int) -> None:
    """Keep the transcript pinned to its latest line."""
    _autoscroll(data={"key": container_key, "n": length}, key=f"autoscroll_{container_key}")


def rotating_quote(quotes: list[tuple[str, str]], every_ms: int = 10000) -> None:
    """A poem line, erased and replaced by another one every 10 seconds."""
    _rotating_quote(data={"quotes": [list(q) for q in quotes], "every": every_ms}, key="quote")
