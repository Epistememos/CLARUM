"""Capture screenshots of the running app (uses the Microsoft Edge installed on Windows).

    .venv\\Scripts\\python scripts\\demo_sessions.py
    .venv\\Scripts\\streamlit run app.py --server.port 8502
    .venv\\Scripts\\python scripts\\screenshots.py [base_url] [real_session_id] [account]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8502"
USER = sys.argv[3] if len(sys.argv) > 3 else None  # an account without a password; default: the first one
REAL = sys.argv[2] if len(sys.argv) > 2 else None  # optional: id of a real session to capture too
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "screenshots"
# the chat shot uses a short session recorded with a real model call (it shows the trace steps); without it, the demo
CHAT = "demo_live" if (ROOT / "data" / "sessions" / "demo_live.json").exists() else "demo_interview"
W, H = 1440, 1280
RECORD = {"amount": "250.00", "has_receipt": "yes", "category": "entertainment",
          "expense_date": "2025-03-01", "submission_date": "2025-03-12"}


def open_app(browser, session: str | None = None):
    # 2x pixels: stays sharp when GitHub shrinks it; reduced motion: the rotating quote is shown whole, never mid-typing
    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=2, reduced_motion="reduce")
    page.goto(BASE + (f"/?session={session}" if session else "/"))
    page.locator(".cl-login, .cl-side").first.wait_for(timeout=30000)
    if page.locator(".cl-login").count():
        accounts = page.locator('[data-testid="stButtonGroup"] button')
        (accounts.filter(has_text=re.compile(USER, re.I)) if USER else accounts).first.click()
        page.get_by_role("button", name="sign in as").click()
        page.locator(".cl-side").wait_for(timeout=30000)
    page.locator(".cl-title, .cl-poem").first.wait_for(timeout=30000)  # a workflow, or the home page
    page.wait_for_timeout(2500)  # fonts, svg, graph layout
    return page


def tab(page, name: str):
    page.get_by_role("tab", name=re.compile(f"^{name}", re.I)).click()
    page.wait_for_timeout(2500)


def shot(page, name: str):
    OUT.mkdir(parents=True, exist_ok=True)
    page.mouse.move(5, H - 5)  # no hover effects in the picture
    page.wait_for_timeout(300)
    page.screenshot(path=str(OUT / f"{name}.png"))
    print("saved", name)


def click_node(page, node_id: str):
    canvas = page.locator(".cl-graph canvas")
    box = canvas.bounding_box()
    node = next(n for n in canvas.evaluate("c => c.__clNodes()") if n["id"] == node_id)
    page.mouse.click(box["x"] + node["x"], box["y"] + node["y"])
    page.wait_for_timeout(2500)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")

    page = open_app(browser)
    shot(page, "00_home")
    page.locator(".cl-graph").scroll_into_view_if_needed()
    page.wait_for_timeout(2500)
    shot(page, "00_home_graph")
    page.locator(".cl-nav.new").click()
    page.locator(".cl-title").wait_for(timeout=30000)
    page.wait_for_timeout(2000)
    shot(page, "01_new_workflow")
    page.locator(".cl-icon.gear").click()  # settings open in a window from the gear in the sidebar
    page.locator('[data-testid="stDialog"]').wait_for(timeout=10000)
    page.wait_for_timeout(1500)
    shot(page, "01_settings")
    page.close()

    page = open_app(browser, CHAT)
    shot(page, "02_chat")
    page.close()

    page = open_app(browser, "demo_interview")
    tab(page, "rulebook")
    shot(page, "03_rulebook")
    tab(page, "checklist")
    shot(page, "04_checklist")
    tab(page, "code")
    area = page.get_by_label("Record (JSON)")
    area.fill(json.dumps(RECORD, indent=1))
    area.press("Control+Enter")
    page.wait_for_timeout(1000)
    page.get_by_role("button", name="Run", exact=True).click()
    page.wait_for_timeout(2000)
    shot(page, "07_code_run")
    tab(page, "log")
    shot(page, "09_log")
    page.close()

    page = open_app(browser, "demo_tested")
    tab(page, "graph")
    click_node(page, "entity:expense_report")
    shot(page, "05_graph_rulebook")
    page.get_by_text("all rulebooks", exact=True).click()
    page.wait_for_timeout(3000)
    shot(page, "06_graph_all_rulebooks")
    tab(page, "tests")
    shot(page, "08_tests")
    page.locator(".cl-item.sel").hover()
    page.locator(".cl-item.sel .more").click()  # the ··· button (a right-click opens the same menu)
    page.wait_for_timeout(500)
    page.screenshot(path=str(OUT / "10_context_menu.png"))
    print("saved 10_context_menu")
    page.locator(".cl-menu div", has_text="export").click()
    page.wait_for_timeout(4000)
    shot(page, "11_export")
    page.close()

    page = open_app(browser)
    page.locator(".cl-nav", has_text="workflows").click()  # manage and deploy (nothing is deployed for the picture)
    page.locator('[class*="st-key-card_"]').first.wait_for(timeout=60000)
    page.wait_for_timeout(2000)
    shot(page, "12_workflows")
    page.close()

    if REAL:
        page = open_app(browser, REAL)
        page.mouse.move(800, 600)
        page.mouse.wheel(0, 100000)  # chat: scroll to the latest messages
        page.wait_for_timeout(1000)
        shot(page, "real_chat")
        for name in ("rulebook", "checklist", "tests", "graph"):
            tab(page, name)
            shot(page, f"real_{name}")
        page.close()

    browser.close()
