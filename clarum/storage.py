"""Sessions are saved as JSON after every step, so an interview can be paused and resumed."""
from __future__ import annotations

from .config import SESSIONS_DIR
from .engine import Session


def save(s: Session) -> None:
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SESSIONS_DIR / f"{s.id}.json.tmp"
    tmp.write_text(s.model_dump_json(indent=1), encoding="utf-8")
    tmp.replace(SESSIONS_DIR / f"{s.id}.json")


def load(session_id: str) -> Session:
    return Session.model_validate_json((SESSIONS_DIR / f"{session_id}.json").read_text(encoding="utf-8"))


def list_sessions() -> list[tuple[str, str, str]]:
    """(id, title, phase), most recent first."""
    if not SESSIONS_DIR.exists():
        return []
    out = []
    for p in sorted(SESSIONS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            s = load(p.stem)
            out.append((s.id, s.title, s.phase))
        except Exception:
            continue
    return out
