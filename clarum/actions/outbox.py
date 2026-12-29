"""Runs and the outbox: what a run of a deployed workflow produces, and the actions waiting for a person.

A run takes rows (an uploaded CSV or Excel file, or a Google Sheet), runs each one through the live version of a
deployed workflow, and plans the actions its rulebook asks for:
  report     a run report, or a report per case, as a new Google Doc (a Markdown file here without Google)
  draft      a Gmail draft from a result's message template
  send       sending one of those drafts                                       (needs a person to confirm it)
  writeback  the results written back into the source sheet, next to the data (needs a person to confirm it)
New Docs and drafts change nothing that already exists; sending and writing back do, so each of those waits in the
outbox until a person confirms that exact action. Code fills everything; no model runs during a run.
The decision on every row is kept next to the run, as a table (<run id>.csv).
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import uuid
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from .. import files, lookups
from ..config import DATA_DIR
from ..deployment import registry
from ..rulebook.reports import applies, render_case, render_run
from . import sheets
from .google import find_value

RUNS_DIR = DATA_DIR / "runs"
NEEDS_CONFIRM = {"send", "writeback"}
_NUMBER = re.compile(r"^[+-]?[\d.,]+$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class Action(BaseModel):
    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:8])
    kind: Literal["report", "draft", "send", "writeback"]
    title: str
    preview: dict = Field(default_factory=dict)
    status: Literal["pending", "done", "failed", "cancelled"] = "pending"
    result: str = ""  # link, id or file path once done
    error: str = ""
    done_at: str = ""
    after: str = ""  # an action that must be done first (a send waits for its draft)

    @property
    def needs_confirm(self) -> bool:
        return self.kind in NEEDS_CONFIRM


class Run(BaseModel):
    id: str = Field(default_factory=lambda: dt.datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4])
    workflow_id: str
    workflow: str
    version: int
    source: str  # what the rows came from, in words
    sheet: dict = Field(default_factory=dict)  # what sheets.read says about it when the rows came from a Google Sheet
    started: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    rows: int = 0
    counts: dict[str, int] = Field(default_factory=dict)
    actions: list[Action] = Field(default_factory=list)

    @property
    def counts_text(self) -> str:
        return ", ".join(f"{n} {outcome}" for outcome, n in self.counts.items())


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---- a run ------------------------------------------------------------------------------------------

def start(workflow_id: str, rows: list[dict], source: str, sheet: dict | None = None) -> tuple[Run, list[dict]]:
    """Run every row through the live version and plan the actions. Returns the run and the results."""
    version = registry.live_version(workflow_id)
    if version is None:
        raise registry.DeployError([f"workflow {workflow_id} is not deployed: deploy it first"])
    _, wf = registry.load_version(workflow_id, version)
    # one version for every row, even if another goes live meanwhile
    results = [registry.run(workflow_id, r, version) for r in rows]
    counts: dict[str, int] = {}
    for r in results:
        counts[str(r["outcome"])] = counts.get(str(r["outcome"]), 0) + 1
    run = Run(workflow_id=workflow_id, workflow=wf.meta.name, version=version, source=source, sheet=sheet or {},
              rows=len(rows), counts=counts)
    for t in wf.reports:
        if t.scope == "run":
            title, body = render_run(t, wf, rows, results, version)
            run.actions.append(Action(kind="report", title=f"report: {title or t.id}",
                                      preview={"title": title or t.id, "body": body, "audience": t.audience}))
        else:
            for k, r in enumerate(results):
                if applies(t, r):
                    title, body = render_case(t, wf, r, version)
                    run.actions.append(Action(kind="report", title=f"report, row {k + 1}: {title or t.id}",
                                              preview={"title": title or f"{t.id} row {k + 1}", "body": body, "audience": t.audience}))
    # a send always comes with the draft it waits for
    for k, r in enumerate(results):
        m = r.get("message")
        if m:
            draft = Action(kind="draft", title=f"draft, row {k + 1}: {m['subject']}", preview={**m, "row": k + 1})
            run.actions.append(draft)
            run.actions.append(Action(kind="send", title=f"send, row {k + 1}: {m['subject']}", preview={**m, "row": k + 1},
                                      after=draft.id))
    if sheet:
        run.actions.append(Action(kind="writeback", title=f"write {len(results)} results back into the sheet",
                                  preview=sheets.writeback(sheet, results)))
    files.write(results_file(run.id), _results_csv(rows, results))
    save(run)
    return run, results


def _cell(v) -> str:
    """As text a spreadsheet will not run as a formula: the rows can come from anybody."""
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in "=+-@\t\r" and s and not _NUMBER.match(s) else s


def _results_csv(rows: list[dict], results: list[dict]) -> str:
    found = [r.get("looked_up", {}) for r in results]
    rows = [{**row, **{i: n["value"] for i, n in f.items()}} for row, f in zip(rows, found, strict=True)]
    if any(found):
        rows = [{**row, "looked_up": lookups.in_words(f)} for row, f in zip(rows, found, strict=True)]
    columns = list(dict.fromkeys(c for r in rows for c in r))
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["row", "result", "reason", *map(_cell, columns)])
    for k, (row, r) in enumerate(zip(rows, results, strict=True), 1):
        w.writerow([k, _cell(r["outcome"]), _cell(r["reason"]), *(_cell(row.get(c)) for c in columns)])
    return out.getvalue()


def results_file(run_id: str) -> Path:
    """The decision on every row of a run. Runs from before this was kept have none."""
    return RUNS_DIR / f"{run_id}.csv"


# ---- storing runs -----------------------------------------------------------------------------------

def save(run: Run) -> None:
    files.save(RUNS_DIR / f"{run.id}.json", run)


def load(run_id: str) -> Run:
    return files.load(Run, RUNS_DIR / f"{run_id}.json")


def recent(limit: int = 12) -> list[Run]:
    if not RUNS_DIR.exists():
        return []
    return [files.load(Run, p) for p in sorted(RUNS_DIR.glob("*.json"), reverse=True)[:limit]]


def pending(runs: list[Run]) -> list[tuple[Run, Action]]:
    return [(r, a) for r in runs for a in r.actions if a.status == "pending"]


# ---- doing an action ----------------------------------------------------------------------------------

def cancel(run: Run, action_id: str) -> None:
    for a in run.actions:
        if a.id == action_id or a.after == action_id:  # cancelling a draft cancels sending it
            if a.status == "pending":
                a.status = "cancelled"
    save(run)


def do(run: Run, action_id: str, tools=None, confirmed: bool = False) -> Action:
    """Carry out one action. `tools` is a google.Tools (None: reports are written here as Markdown files).
    An action that needs confirming runs only with confirmed=True, which the UI passes when a person clicked it."""
    a = next(x for x in run.actions if x.id == action_id)
    if a.status != "pending":
        return a
    if a.needs_confirm and not confirmed:
        raise PermissionError(f"{a.kind} needs a person to confirm it")
    try:
        a.result = _carry_out(run, a, tools, confirmed)
        a.status, a.error = "done", ""
    except Exception as e:  # keep it in the outbox with the reason; it can be tried again
        a.error = f"{type(e).__name__}: {e}"[:500]
    a.done_at = _now() if a.status == "done" else ""
    save(run)
    return a


def _carry_out(run: Run, a: Action, tools, confirmed: bool) -> str:
    p = a.preview
    if a.kind == "report":
        if tools is None:  # no Google: a Markdown file here
            path = RUNS_DIR / run.id / (re.sub(r"[^a-z0-9]+", "_", p["title"].lower()).strip("_")[:60] + ".md")
            files.write(path, f"# {p['title']}\n\n{p['body']}\n")
            return str(path)
        # Google's Docs server only reads and edits; a new Doc is a Drive file whose Markdown Drive converts
        out = tools.call_with("drive", ("create_file",), {"title": p["title"], "text_content": f"# {p['title']}\n\n{p['body']}",
                                                          "content_mime_type": "text/markdown"})
        doc = find_value(out, "id", "fileId", "file_id", "documentId")
        return (f"https://docs.google.com/document/d/{doc}/edit" if doc else "") or find_value(out, "webViewLink", "url") or json.dumps(out)[:200]
    if a.kind == "draft":
        if tools is None:
            raise RuntimeError("connect Google first: drafts are made in Gmail")
        to = p.get("to", "")
        # a role ("the manager") is not an address: say who it is for in the text
        body = p["body"] if _EMAIL.match(to) or not to else f"For: {to}\n\n{p['body']}"
        out = tools.call_with("gmail", ("create_draft",), {"to": to if _EMAIL.match(to) else None,
                                                          "subject": p["subject"], "body": body})
        return find_value(out, "draftId", "draft_id", "id") or "draft created"
    if a.kind == "send":
        if tools is None:
            raise RuntimeError("connect Google first")
        draft = next((x for x in run.actions if x.id == a.after), None)
        if draft is not None and draft.status != "done":
            raise RuntimeError("create the draft first")
        if not _EMAIL.match(p.get("to", "")):
            raise RuntimeError(f"no email address to send to ({p.get('to') or 'empty'}): send it from Gmail after adding one")
        out = tools.call_with("gmail", ("send_message",),  # with draftId, Gmail sends that draft as it is
                              {"draft_id": draft.result if draft else None, "to": p["to"], "subject": p["subject"],
                               "body": p["body"]}, confirmed=confirmed)
        return find_value(out, "messageId", "message_id", "id") or "sent"
    if a.kind == "writeback":
        if tools is None:
            raise RuntimeError("connect Google first")
        tools.call_with("sheets", ("update_values",), {"spreadsheet_id": p["spreadsheet_id"], "range": p["range"],
                                                       "values": p["values"]}, confirmed=confirmed)
        return f"https://docs.google.com/spreadsheets/d/{p['spreadsheet_id']}/edit"
    raise ValueError(a.kind)
