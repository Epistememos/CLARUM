from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("CLARUM_DATA") or ROOT / "data")  # another folder: try things without touching yours
SESSIONS_DIR = DATA_DIR / "sessions"
OUTPUTS_DIR = DATA_DIR / "outputs"
CALLS_DIR = DATA_DIR / "calls"

# USD per million tokens: input, output, cache write (5 min), cache read
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.00, 20.00, 5.00, 0.20),
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
    "claude-opus-4-8": (5.00, 25.00, 6.25, 0.50),
    "claude-sonnet-5": (2.00, 10.00, 2.50, 0.20),
}
WEB_SEARCH_PRICE = 0.01  # USD per search
# Models that accept server-side refusal fallbacks ("default" routing)
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}

DOMAINS = {
    "compliance": (
        "Compliance workflows: policy checks, controls testing, approvals, KYC/AML-style screening, "
        "expense and procurement controls. Typical best practices: segregation of duties, approval "
        "thresholds and delegation of authority, documented evidence for every decision, audit trail, "
        "retention periods, conflict-of-interest checks, escalation paths, periodic review of rules."
    ),
    "operations": (
        "Operational workflows: order handling, incident triage, inventory, supplier management, "
        "quality checks, SLA management. Typical best practices: clear ownership per step, SLAs and "
        "timeouts, exception queues, idempotent handling of duplicates, data validation at intake, "
        "escalation paths, monitoring of volumes and error rates."
    ),
}


class Settings(BaseModel):
    user_mode: Literal["non_technical", "technical"] = "non_technical"
    domain: Literal["compliance", "operations"] = "compliance"
    model: str = "claude-opus-5-5"
    tester_model: str = "claude-opus-5-5"
    call_model: str = "claude-haiku-5-5"  # asked every few seconds of a live call: it has to be fast
    effort: Literal["low", "medium", "high"] = "low"
    budget_usd: float = 1.00
    mask_pii: bool = True
    use_fallbacks: bool = True
    web_search: bool = True
    max_suggestions: int = 5


def write_file(path: Path, text: str) -> None:
    """Replace a file in one go. Windows refuses while somebody reads the old one, which takes a moment."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")  # the same bytes on every system, so a checksum holds
    for wait in (0.01, 0.03, 0.1, 0.3, 0.5, None):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)
