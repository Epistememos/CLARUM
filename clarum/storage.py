"""Sessions are saved as JSON after every step, so an interview can be paused and resumed, by one person or several."""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager

from .config import SESSIONS_DIR
from .interview import Session, waiting_for

_LOCK = threading.Lock()
_EDITING: dict[str, str] = {}  # session id -> name of the person whose step is running (all users share this process)


class Stale(RuntimeError):
    """Somebody else saved this workflow since it was loaded: saving would erase their work."""


class Busy(RuntimeError):
    """Somebody else's step is running on this workflow."""


def revision(session_id: str) -> int:
    """The saved revision; 0 when nothing is saved."""
    try:
        return json.loads((SESSIONS_DIR / f"{session_id}.json").read_text(encoding="utf-8")).get("revision", 0)
    except FileNotFoundError:
        return 0


def save(s: Session) -> None:
    with _LOCK:
        if revision(s.id) > s.revision:
            raise Stale(f"{display_title(s)} was changed by someone else meanwhile")
        s.revision += 1
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = SESSIONS_DIR / f"{s.id}.json.tmp"
        tmp.write_text(s.model_dump_json(indent=1), encoding="utf-8")
        tmp.replace(SESSIONS_DIR / f"{s.id}.json")


@contextmanager
def editing(session_id: str, name: str):
    """One step at a time per workflow: a model call takes seconds, and two would work from the same rulebook."""
    with _LOCK:
        if session_id in _EDITING:
            raise Busy(_EDITING[session_id])
        _EDITING[session_id] = name
    try:
        yield
    finally:
        _EDITING.pop(session_id, None)


def editor(session_id: str) -> str:
    """Who is working on it right now, if anyone."""
    return _EDITING.get(session_id, "")


def load(session_id: str) -> Session:
    return Session.model_validate_json((SESSIONS_DIR / f"{session_id}.json").read_text(encoding="utf-8"))


def delete(session_id: str) -> None:
    (SESSIONS_DIR / f"{session_id}.json").unlink(missing_ok=True)


def display_title(s: Session) -> str:
    """The workflow's own name once the model has set it, otherwise the first words of the description."""
    name = s.workflow.meta.name
    return name if name and name != "Untitled workflow" else s.title


def _all() -> list[tuple[float, Session]]:
    """(saved at, session), most recent first. A damaged file is left out."""
    if not SESSIONS_DIR.exists():
        return []
    out = []
    for p in sorted(SESSIONS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            out.append((p.stat().st_mtime, load(p.stem)))
        except Exception:
            continue
    return out


def list_sessions() -> list[dict]:
    """Most recent first: id, title, phase, modified (unix time), the people on it and who it waits for."""
    return [{"id": s.id, "title": display_title(s), "phase": s.phase, "modified": at, "people": [p.id for p in s.people],
             "waiting": waiting_for(s)} for at, s in _all()]


def usage(ids: set[str]) -> dict:
    """Totals over these workflows, for the home page."""
    out = {"workflows": 0, "done": 0, "rules": 0, "answers": 0, "tests": 0, "spent": 0.0, "calls": 0}
    for _, s in _all():
        if s.id not in ids:
            continue
        out["workflows"] += 1
        out["done"] += s.phase == "complete"
        out["rules"] += sum(len(d.rules) for d in s.workflow.decisions)
        out["answers"] += sum(1 for m in s.transcript if m.role == "expert")
        out["tests"] += len(s.workflow.tests)
        out["spent"] += s.ledger.total
        out["calls"] += len(s.ledger.calls)
    return out
