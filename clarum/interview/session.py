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


class Expert(BaseModel):
    """Someone who works on this workflow, as the others and the interviewer see them."""

    id: str
    name: str
    area: str = ""  # what they know best


class Message(BaseModel):
    role: Literal["expert", "clarum", "system", "trace"]
    text: str
    turn: int = 0
    author: str = ""  # which expert wrote it
    kind: str = ""  # traces: thought | action | check | error
    detail: list[str] = Field(default_factory=list)


class Question(BaseModel):
    text: str
    why: str = ""
    options: list[str] = Field(default_factory=list)
    targets: list[str] = Field(default_factory=list)
    kind: Literal["interview", "suggestion", "test_review"] = "interview"
    ref: str = ""
    asked_to: str = ""  # the expert it was passed to; empty: anyone may answer


class ChangeLog(BaseModel):
    turn: int
    version: int
    op: str
    kind: str
    id: str
    reason: str = ""
    by: str = "llm"
    who: str = ""  # the expert whose message or click led to it
    before: dict | None = None
    after: dict | None = None


class Suggestion(BaseModel):
    title: str
    rationale: str = ""
    url: str = ""
    question: str = ""
    changes: list[dict] = Field(default_factory=list)
    status: Literal["pending", "accepted", "rejected", "modified"] = "pending"


class Case(BaseModel):
    """One case of a test round, filled in as it goes: written, run, judged, then answered by the expert."""

    # written by the tester, who read only the rulebook
    name: str = "case"
    kind: str = "normal"  # normal | boundary | invalid_input | missing_data | trap
    record: dict = Field(default_factory=dict)
    judgment_values: dict = Field(default_factory=dict)
    predicted_outcome: str = ""
    predicted_rules: list[str] = Field(default_factory=list)
    reasoning: str = ""
    ambiguity: str = ""
    # what the compiled code did
    actual_outcome: str = ""
    actual_status: str = ""
    actual_reason: str = ""
    fired: list[str] = Field(default_factory=list)  # the rules that applied
    # what the judge, who knows the expert's intent, says of it
    verdict: str = ""  # agree | tester_misread | logic_mismatch | needs_expert
    intended_outcome: str = ""
    explanation: str = ""
    fix_suggestion: str = ""
    question_for_expert: str = ""
    targets: list[str] = Field(default_factory=list)
    # the expert's review
    review: str = ""  # ok | open | resolved
    expert_answer: str = ""
    expected_by_expert: str | None = None  # the result the expert said is right
    still_wrong: bool = False  # the code disagrees with it even after the update
    model_changed: bool = False


class TestRun(BaseModel):
    round: int
    cases: list[Case] = Field(default_factory=list)
    summary: str = ""


class CallRef(BaseModel):
    """What this workflow already took from one of its live calls."""

    billed: int = 0  # requests of the call counted in this workflow's costs
    built: int = 0  # parts of the conversation the rulebook was built from
    taken: int = 0  # the lines with a lower number are in them
    done: bool = False


class Session(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:10])
    created: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    revision: int = 0  # goes up with every save, so that a save never erases somebody else's
    owner: str = ""  # has the last word in a disagreement; empty: a workflow from before there were accounts
    people: list[Expert] = Field(default_factory=list)  # empty: open to everyone
    speaker: str = Field(default="", exclude=True)  # who is acting right now; never saved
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
    calls: dict[str, CallRef] = Field(default_factory=dict)  # by call id
    review_queue: list[str] = Field(default_factory=list)
    issues: list[dict] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
    last_errors: list[str] = Field(default_factory=list)
    message_drafts: dict[str, dict] = Field(default_factory=dict)  # outcome id -> draft template, not yet approved
    report_drafts: dict[str, dict] = Field(default_factory=dict)  # report id -> draft report template, not yet approved

    def trace(self, kind: str, title: str, detail: list[str] | None = None) -> None:
        """A process step shown in the chat: thought (grey), action/check (green), error (rose)."""
        self.transcript.append(Message(role="trace", text=title, kind=kind, detail=detail or [], turn=self.turn))

    def name_of(self, expert_id: str) -> str:
        return next((p.name for p in self.people if p.id == expert_id), expert_id or "someone")

    def say(self, text: str, role: str = "clarum") -> None:
        if text.strip():
            self.transcript.append(Message(role=role, text=text.strip(), turn=self.turn))


def expert_corpus(s: Session) -> str:
    return "\n".join(m.text for m in s.transcript if m.role == "expert")


def who_said(s: Session, said) -> str:
    """The expert whose messages satisfy said(text): the speaker first, then the most recent."""
    texts: dict[str, list[str]] = {}
    for m in reversed(s.transcript):
        if m.role == "expert" and m.author:
            texts.setdefault(m.author, []).append(m.text)
    order = sorted(texts, key=lambda a: a != s.speaker)
    return next((a for a in order if said("\n".join(texts[a]))), "")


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
