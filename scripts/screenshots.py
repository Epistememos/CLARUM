"""Capture screenshots of the running app (uses the Microsoft Edge installed on Windows).

    .venv\\Scripts\\python scripts\\demo_sessions.py
    .venv\\Scripts\\streamlit run app.py --server.port 8502
    .venv\\Scripts\\python scripts\\screenshots.py [base_url]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8502"
REAL = sys.argv[2] if len(sys.argv) > 2 else None  # optional: id of a real session to capture too
OUT = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
RECORD = {"amount": "250.00", "has_receipt": "yes", "category": "entertainment",
          "expense_date": "2025-03-01", "submission_date": "2025-03-12"}


def open_app(browser, session: str | None = None):
    page = browser.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
    page.goto(BASE + (f"/?session={session}" if session else "/"))
    page.get_by_text("rose is a rose", exact=False).first.wait_for(timeout=30000)
    page.wait_for_timeout(2500)  # fonts, svg, graph layout
    return page


def tab(page, name: str):
    page.get_by_role("tab", name=re.compile(f"^{name}", re.I)).click()
    page.wait_for_timeout(2000)


def shot(page, name: str):
    OUT.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(OUT / f"{name}.png"))
    print("saved", name)


with sync_playwright() as p:
    browser = p.chromium.launch(channel="msedge")

    page = open_app(browser)
    shot(page, "01_new_workflow")
    page.close()

    page = open_app(browser, "demo_interview")
    shot(page, "02_interview_rulebook")
    tab(page, "Checklist")
    shot(page, "03_checklist")
    tab(page, "Graph")
    shot(page, "04_graph")
    tab(page, "Code")
    area = page.get_by_label("Record (JSON)")
    area.fill(json.dumps(RECORD, indent=1))
    area.press("Control+Enter")
    page.wait_for_timeout(1000)
    page.get_by_role("button", name="Run", exact=True).click()
    page.wait_for_timeout(2000)
    shot(page, "05_code_run")
    tab(page, "Log")
    shot(page, "06_log")
    page.close()

    page = open_app(browser, "demo_tested")
    tab(page, "Tests")
    shot(page, "07_tests")
    page.close()

    if REAL:
        page = open_app(browser, REAL)
        page.mouse.move(600, 600)
        page.mouse.wheel(0, 100000)  # chat: scroll to the latest messages
        page.wait_for_timeout(1000)
        for name in ("Rulebook", "Checklist", "Tests", "Graph"):
            tab(page, name)
            shot(page, f"real_{name.lower()}")
        page.close()

    browser.close()
