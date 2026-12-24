"""The state of one interview, and the checklist kept with it.

Phases:
  intake -> clarify -> best_practices -> testing -> test_review -> complete
Any new expert message after "complete" reopens the workflow (clarify) and bumps the version.
"""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, Field

from ..config import Settings
from ..llm.client import Ledger
from ..rulebook import analysis
from ..rulebook.ir import Workflow

Phase = Literal["intake", "clarify", "best_practices", "testing", "test_review", "complete"]


class Message(BaseModel):
    role: Literal["expert", "clarum", "system", "trace"]
    text: str
    turn: int = 0
    kind: str = ""  # traces: thought | action | check | error
    detail: list[str] = Field(default_factory=list)


class Question(BaseModel):
    text: str
    why: str = ""
    options: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)
    kind: Literal["interview", "suggestion", "test_review"] = "interview"
    ref: str = ""


class ChangeLog(BaseModel):
    turn: int
    version: int
    op: str
    kind: str
    id: str
    reason: str = ""
    by: str = "llm"
    before: dict | None = None
    after: dict | None = None


class Suggestion(BaseModel):
    title: str
    rationale: str = ""
    url: str = ""
    question: str = ""
    changes: list[dict] = Field(default_factory=list)
    status: Literal["pending", "accepted", "rejected", "modified"] = "pending"


class TestRun(BaseModel):
    round: int
    cases: list[dict] = Field(default_factory=list)
    summary: str = ""


class Session(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    created: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    title: str = "New workflow"
    settings: Settings = Field(default_factory=Settings)
    phase: Phase = "intake"
    turn: int = 0
    workflow: Workflow = Field(default_factory=Workflow)
    transcript: list[Message] = Field(default_factory=list)
    question: Question | None = None
    changelog: list[ChangeLog] = Field(default_factory=list)
    ledger: Ledger = Field(default_factory=Ledger)
    suggestions: list[Suggestion] = Field(default_factory=list)
    suggestion_index: int = 0
    test_runs: list[TestRun] = Field(default_factory=list)
    review_queue: list[str] = Field(default_factory=list)
    issues: list[dict] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
    last_errors: list[str] = Field(default_factory=list)
    message_drafts: dict[str, dict] = Field(default_factory=dict)  # outcome id -> draft template, not yet approved
    report_drafts: dict[str, dict] = Field(default_factory=dict)  # report id -> draft report template, not yet approved

    def trace(self, kind: str, title: str, detail: list[str] | None = None) -> None:
        """A process step shown in the chat: thought (grey), action/check (green), error (rose)."""
        self.transcript.append(Message(role="trace", text=title, kind=kind, detail=detail or [], turn=self.turn))

    def say(self, text: str, role: str = "clarum") -> None:
        if text.strip():
            self.transcript.append(Message(role=role, text=text.strip(), turn=self.turn))


def expert_corpus(s: Session) -> str:
    return "\n".join(m.text for m in s.transcript if m.role == "expert")


def latest_expert(s: Session) -> str:
    for m in reversed(s.transcript):
        if m.role == "expert":
            return m.text
    return ""


def refresh_analysis(s: Session) -> None:
    issues, stats = analysis.analyze(s.workflow)
    s.issues = [i.to_dict() for i in issues]
    s.stats = stats


def blocking_issues(s: Session) -> list[dict]:
    return [i for i in s.issues if i["severity"] == "blocking"]
