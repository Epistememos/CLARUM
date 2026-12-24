"""Sessions are saved as JSON after every step, so an interview can be paused and resumed."""
from __future__ import annotations

from .config import SESSIONS_DIR
from .interview.session import Session


def save(s: Session) -> None:
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SESSIONS_DIR / f"{s.id}.json.tmp"
    tmp.write_text(s.model_dump_json(indent=1), encoding="utf-8")
    tmp.replace(SESSIONS_DIR / f"{s.id}.json")


def load(session_id: str) -> Session:
    return Session.model_validate_json((SESSIONS_DIR / f"{session_id}.json").read_text(encoding="utf-8"))


def display_title(s: Session) -> str:
    """The workflow's own name once the model has set it, otherwise the first words of the description."""
    name = s.workflow.meta.name
    return name if name and name != "Untitled workflow" else s.title


def list_sessions() -> list[dict]:
    """Most recent first: id, title, phase, modified (unix time)."""
    if not SESSIONS_DIR.exists():
        return []
    out = []
    for p in sorted(SESSIONS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            s = load(p.stem)
        except Exception:
            continue
        out.append({"id": s.id, "title": display_title(s), "phase": s.phase, "modified": p.stat().st_mtime})
    return out


def usage() -> dict:
    """Totals over every saved workflow, for the home page."""
    out = {"workflows": 0, "done": 0, "rules": 0, "answers": 0, "tests": 0, "spent": 0.0, "calls": 0}
    if not SESSIONS_DIR.exists():
        return out
    for p in SESSIONS_DIR.glob("*.json"):
        try:
            s = load(p.stem)
        except Exception:
            continue
        out["workflows"] += 1
        out["done"] += s.phase == "complete"
        out["rules"] += sum(len(d.rules) for d in s.workflow.decisions)
        out["answers"] += sum(1 for m in s.transcript if m.role == "expert")
        out["tests"] += len(s.workflow.tests)
        out["spent"] += s.ledger.total
        out["calls"] += len(s.ledger.calls)
    return out


def delete(session_id: str) -> None:
    (SESSIONS_DIR / f"{session_id}.json").unlink(missing_ok=True)
