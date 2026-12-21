"""Runs and the outbox: what a run of a deployed workflow produces, and the actions waiting for a person.

A run takes rows (an uploaded CSV or Excel file, or a Google Sheet), runs each one through the live version of a
deployed workflow, and plans the actions its rulebook asks for:
  report     a run report, or a report per case, as a new Google Doc (a Markdown file here without Google)
  draft      a Gmail draft from a result's message template
  send       sending one of those drafts                                       (needs a person to confirm it)
  writeback  the results written back into the source sheet, next to the data (needs a person to confirm it)
New Docs and drafts change nothing that already exists; sending and writing back do, so each of those waits in the
outbox until a person confirms that exact action. Code fills everything; no model runs during a run.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import uuid
from typing import Literal

from pydantic import BaseModel, Field

from . import deploy
from .config import DATA_DIR
from .reports import applies, render_case, render_run

RUNS_DIR = DATA_DIR / "runs"
NEEDS_CONFIRM = {"send", "writeback"}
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
    sheet: dict = Field(default_factory=dict)  # {spreadsheet_id, columns, rows} when the rows came from a Google Sheet
    started: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    rows: int = 0
    counts: dict[str, int] = Field(default_factory=dict)
    actions: list[Action] = Field(default_factory=list)


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---- a run ------------------------------------------------------------------------------------------

def start(workflow_id: str, rows: list[dict], source: str, sheet: dict | None = None) -> tuple[Run, list[dict]]:
    """Run every row through the live version and plan the actions. Returns the run and the results."""
    version = deploy.live_version(workflow_id)
    if version is None:
        raise deploy.DeployError([f"workflow {workflow_id} is not deployed: deploy it first"])
    _, wf = deploy._loaded(workflow_id, version)
    results = [deploy.run(workflow_id, r) for r in rows]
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
    for k, r in enumerate(results):
        m = r.get("message")
        if m:
            draft = Action(kind="draft", title=f"draft, row {k + 1}: {m['subject']}", preview={**m, "row": k + 1})
            run.actions.append(draft)
            run.actions.append(Action(kind="send", title=f"send, row {k + 1}: {m['subject']}", preview={**m, "row": k + 1},
                                      after=draft.id))
    if sheet:
        run.actions.append(Action(kind="writeback", title=f"write {len(results)} results back into the sheet",
                                  preview=_writeback_plan(sheet, results)))
    save(run)
    return run, results


def _col(n: int) -> str:
    """1 -> A, 27 -> AA."""
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _writeback_plan(sheet: dict, results: list[dict]) -> dict:
    first = sheet["columns"] + 1  # the first empty column to the right of the data
    rng = f"{_col(first)}1:{_col(first + 1)}{len(results) + 1}"
    values = [["clarum result", "clarum reason"]] + [[str(r["outcome"]), r["reason"]] for r in results]
    return {"spreadsheet_id": sheet["spreadsheet_id"], "range": rng, "values": values}


# ---- storing runs -----------------------------------------------------------------------------------

def save(run: Run) -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    (RUNS_DIR / f"{run.id}.json").write_text(run.model_dump_json(indent=1), encoding="utf-8")


def load(run_id: str) -> Run:
    return Run.model_validate_json((RUNS_DIR / f"{run_id}.json").read_text(encoding="utf-8"))


def recent(limit: int = 20) -> list[Run]:
    if not RUNS_DIR.exists():
        return []
    files = sorted(RUNS_DIR.glob("*.json"), reverse=True)[:limit]
    return [Run.model_validate_json(p.read_text(encoding="utf-8")) for p in files]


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


def _found(data, *keys: str) -> str:
    """The first of these keys anywhere in a tool's answer (ids and links come back in different shapes)."""
    if isinstance(data, dict):
        for k in keys:
            if data.get(k):
                return str(data[k])
        for v in data.values():
            got = _found(v, *keys)
            if got:
                return got
    elif isinstance(data, list):
        for v in data:
            got = _found(v, *keys)
            if got:
                return got
    return ""


def _carry_out(run: Run, a: Action, tools, confirmed: bool) -> str:
    p = a.preview
    if a.kind == "report":
        if tools is None:  # no Google: a Markdown file here
            folder = RUNS_DIR / run.id
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / (re.sub(r"[^a-z0-9]+", "_", p["title"].lower()).strip("_")[:60] + ".md")
            path.write_text(f"# {p['title']}\n\n{p['body']}\n", encoding="utf-8")
            return str(path)
        # Google's Docs server only reads and edits; a new Doc is a Drive file whose Markdown Drive converts
        out = tools.call_with("drive", ("create_file",), {"title": p["title"], "text_content": f"# {p['title']}\n\n{p['body']}",
                                                          "content_mime_type": "text/markdown"})
        doc = _found(out, "id", "fileId", "file_id", "documentId")
        return (f"https://docs.google.com/document/d/{doc}/edit" if doc else "") or _found(out, "webViewLink", "url") or json.dumps(out)[:200]
    if a.kind == "draft":
        if tools is None:
            raise RuntimeError("connect Google first: drafts are made in Gmail")
        to = p.get("to", "")
        body = p["body"] if _EMAIL.match(to) or not to else f"For: {to}\n\n{p['body']}"
        out = tools.call_with("gmail", ("create_draft",), {"to": to if _EMAIL.match(to) else None,
                                                          "subject": p["subject"], "body": body})
        return _found(out, "draftId", "draft_id", "id") or "draft created"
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
        return _found(out, "messageId", "message_id", "id") or "sent"
    if a.kind == "writeback":
        if tools is None:
            raise RuntimeError("connect Google first")
        tools.call_with("sheets", ("update_values",), {"spreadsheet_id": p["spreadsheet_id"], "range": p["range"],
                                                       "values": p["values"]}, confirmed=confirmed)
        return f"https://docs.google.com/spreadsheets/d/{p['spreadsheet_id']}/edit"
    raise ValueError(a.kind)


# ---- reading a Google Sheet -----------------------------------------------------------------------------

_SHEET_ID = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]+)")


def sheet_id(url_or_id: str) -> str:
    m = _SHEET_ID.search(url_or_id)
    return m.group(1) if m else url_or_id.strip()


def _grid(data) -> list[list]:
    """The rows of values in a get_values answer, whatever its shape."""
    if isinstance(data, list) and data and all(isinstance(r, list) for r in data):
        return data
    if isinstance(data, dict):
        for k in ("values", "rows", "data"):
            if k in data:
                got = _grid(data[k])
                if got:
                    return got
        for v in data.values():
            got = _grid(v)
            if got:
                return got
    if isinstance(data, list):
        for v in data:
            got = _grid(v)
            if got:
                return got
    return []


def read_sheet(tools, url_or_id: str) -> tuple[list[dict], dict]:
    """Rows of the first sheet as dicts (first row: column names), and what a writeback needs."""
    sid = sheet_id(url_or_id)
    grid = _grid(tools.call_with("sheets", ("get_values",), {"spreadsheet_id": sid, "range": "A1:ZZ"}))
    if not grid:
        raise RuntimeError("the sheet is empty")
    head = [str(h).strip() for h in grid[0]]
    rows = [{h: (row[i] if i < len(row) else "") for i, h in enumerate(head) if h} for row in grid[1:]
            if any(str(c).strip() for c in row)]
    return rows, {"spreadsheet_id": sid, "columns": len(head), "rows": len(rows)}
