"""The steps shown in the chat between an answer and the next question: calls, changes, checks."""
from __future__ import annotations

from ..llm.client import LLM
from .session import ChangeLog, Session, blocking_issues


def short_model(model: str) -> str:
    """claude-opus-5-5 -> opus 5.5"""
    parts = model.replace("claude-", "").split("-")
    return parts[0] + (" " + ".".join(parts[1:]) if len(parts) > 1 else "")


def trace_call(s: Session, llm: LLM, label: str, extra: list[str] | None = None) -> None:
    """Grey 'thought' trace: the model's reasoning summary (when it gave one) and what the call cost."""
    lines = [ln.strip(" -*#") for ln in (getattr(llm, "last_thinking", "") or "").splitlines() if ln.strip(" -*#")]
    lines = [ln if len(ln) <= 170 else ln[:167] + "..." for ln in lines[:3]]
    if s.ledger.calls:
        c = s.ledger.calls[-1]
        meta = (f"{short_model(c.model)} · {c.input_tokens + c.cache_read + c.cache_write:,} in · {c.output_tokens:,} out"
                + (f" · {c.searches} search" + ("es" if c.searches != 1 else "") if c.searches else "")
                + f" · ${c.cost:.3f} · {c.seconds}s")
        lines.append(meta)
    s.trace("thought", label, lines + (extra or []))


def change_lines(entries: list[ChangeLog], before: int, after: int) -> list[str]:
    """What changed, in short: the versions, then + added, ~ changed, - removed."""
    sign = lambda c: "-" if c.op == "delete" else ("+" if c.before is None else "~")  # noqa: E731
    lines = [f"v{before} -> v{after} · {len(entries)} change" + ("s" if len(entries) > 1 else "")]
    lines += [f"{sign(c)} {c.kind} {c.id}" for c in entries[:6]]
    if len(entries) > 6:
        lines.append(f"... {len(entries) - 6} more")
    return lines


def trace_changes(s: Session, start: int, v0: int) -> None:
    """Green 'action' trace listing what changed in the rulebook since changelog index `start`."""
    entries = s.changelog[start:]
    if entries:
        s.trace("action", "update rulebook", change_lines(entries, v0, s.workflow.version))


def trace_checks(s: Session) -> None:
    nb = len(blocking_issues(s))
    nw = len(s.issues) - nb
    samples = s.stats.get("samples")
    line = f"{nb} blocking · {nw} warning" + ("s" if nw != 1 else "") + (f" · {samples} boundary cases per decision" if samples else "")
    first = [i["message"] for i in blocking_issues(s)[:2]]
    s.trace("check", "run checks", [line] + first)
