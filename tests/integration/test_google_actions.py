"""Google tools, report templates and the outbox, against in-process MCP servers standing in for Google's."""
import pytest
from pydantic import BaseModel

from mcp.server import MCPServer
from mcp.server.mcpserver import Context

from clarum import actions, deploy, engine, google, reports
from clarum.ir import MessageTemplate, ReportTemplate, TestCase as Case

from fixtures.sample_workflow import expense_workflow

LATE = {"amount": "500", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-05-01"}
FINE = {"amount": "20", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-03-05"}
COLS = list(LATE)


class Confirm(BaseModel):
    confirm: bool


def fake_google():
    """Stand-ins for Google's Gmail, Docs and Sheets MCP servers; `log` records what reached them."""
    log = {"drafts": [], "sent": [], "docs": [], "updates": []}
    gmail, drive, docs, sheets = MCPServer("gmail"), MCPServer("drive"), MCPServer("docs"), MCPServer("sheets")

    @gmail.tool()
    def create_draft(subject: str, body: str, to: list[str] | None = None) -> dict:
        log["drafts"].append({"to": to, "subject": subject, "body": body})
        return {"draft": {"draftId": f"d-{len(log['drafts'])}"}}

    @gmail.tool()
    async def send_message(ctx: Context, draftId: str = "", to: list[str] | None = None, subject: str = "", body: str = "") -> dict:
        r = await ctx.elicit("Send this email?", Confirm)
        if r.action != "accept":
            raise ValueError("the user did not confirm")
        log["sent"].append(draftId)
        return {"messageId": "m-1"}

    @drive.tool()
    def create_file(title: str, textContent: str = "", contentMimeType: str = "") -> dict:
        log["docs"].append({"title": title, "content": textContent, "type": contentMimeType})
        return {"id": "doc-1", "mimeType": "application/vnd.google-apps.document"}

    @docs.tool()
    def read_doc(documentId: str) -> dict:  # Google's Docs server only reads and edits
        return {}

    @sheets.tool()
    def get_values(spreadsheet_id: str, range: str) -> dict:
        return {"range": range, "values": [COLS, list(LATE.values()), list(FINE.values())]}

    @sheets.tool()
    async def update_values(spreadsheet_id: str, range: str, values: list[list[str]], ctx: Context) -> dict:
        r = await ctx.elicit("Change this spreadsheet?", Confirm)
        if r.action != "accept":
            raise ValueError("the user did not confirm")
        log["updates"].append({"id": spreadsheet_id, "range": range, "values": values})
        return {"updatedCells": len(values) * 2}

    return google.Tools(servers={"gmail": gmail, "drive": drive, "docs": docs, "sheets": sheets}, mode="legacy"), log


@pytest.fixture(autouse=True)
def tmp_dirs(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "DEPLOY_DIR", tmp_path / "deployments")
    monkeypatch.setattr(actions, "RUNS_DIR", tmp_path / "runs")
    deploy._CACHE.clear()


def workflow_with_actions():
    wf = expense_workflow()
    wf.version = 2
    wf.tests = [Case(id="t1", name="late", record=LATE, expected_outcome="reject"),
                Case(id="t2", name="fine", record=FINE, expected_outcome="approve")]
    rej = next(o for o in wf.outcomes if o.id == "reject")
    rej.message = MessageTemplate(to="the employee", subject="Expense of {amount} rejected", body="Why: {reasons}.")
    rej.certainty = "confirmed"
    wf.reports = [ReportTemplate(id="summary", title="Expense check {date}", scope="run",
                                 body="{total} lines: {count:reject} rejected ({percent:reject}), {sum:amount} in all.\n\n{cases:reject}"),
                  ReportTemplate(id="rejection", title="Rejected: {amount}", scope="case", outcomes=["reject"],
                                 body="Result {outcome}. {reasons}")]
    return wf


# ---- matching fields to a tool's arguments ----------------------------------------------------------

def test_fields_are_matched_to_the_tools_own_argument_names():
    schema = {"properties": {"spreadsheetId": {"type": "string"}, "range": {"type": "string"},
                             "recipients": {"type": "array"}}, "required": ["spreadsheetId", "range"]}
    out = google.match_args(schema, {"spreadsheet_id": "abc", "range": "A1:B2", "to": "a@b.c"})
    assert out == {"spreadsheetId": "abc", "range": "A1:B2", "recipients": ["a@b.c"]}
    with pytest.raises(google.ToolError, match="needs range"):
        google.match_args(schema, {"spreadsheet_id": "abc"})


def test_a_tool_is_found_by_its_name_or_reported_with_what_the_server_offers():
    tools, _ = fake_google()
    assert tools.find("drive", "upload", "create_file") == "create_file"
    with pytest.raises(google.ToolError, match="it offers: read_doc"):
        tools.find("docs", "create_document")


# ---- report templates ----------------------------------------------------------------------------------

def test_run_report_figures_come_from_the_results():
    wf = workflow_with_actions()
    deploy.deploy("w1", wf, [])
    results = [deploy.run("w1", r) for r in (LATE, FINE, LATE)]
    title, body = reports.render_run(wf.reports[0], wf, [LATE, FINE, LATE], results)
    assert body.startswith("3 lines: 2 rejected (67%), 1,020 in all.")
    assert "| 1 | 500 |" in body and "Late submissions are rejected" in body
    assert reports.unknown_placeholders(wf, wf.reports[0]) == []
    bad = ReportTemplate(id="x", scope="run", body="{count:nope} {sum:amount:reject} {cases:all} {amount}")
    assert reports.unknown_placeholders(wf, bad) == ["{amount}", "{count:nope}"]


def test_the_expert_saves_a_report_and_bad_placeholders_are_refused():
    s = engine.Session()
    s.workflow = expense_workflow()
    v = s.workflow.version
    assert engine.save_report(s, "Monthly summary", "{total} lines", "run", [], "the controller", "{count:reject} of {total}") == []
    assert [r.id for r in s.workflow.reports] == ["monthly_summary"] and s.workflow.version == v + 1
    assert s.changelog[-1].kind == "report" and s.changelog[-1].by == "expert"
    errors = engine.save_report(s, "bad", "t", "run", [], "", "{count:maybe}")
    assert errors and "unknown placeholder" in errors[0]
    assert engine.save_report(s, "monthly_summary", "", "run", [], "", "") == []  # an empty body removes it
    assert s.workflow.reports == []


# ---- a run on a Google Sheet, and the outbox -------------------------------------------------------------

def test_a_run_on_a_sheet_plans_reports_drafts_and_a_writeback():
    tools, log = fake_google()
    deploy.deploy("w1", workflow_with_actions(), [])
    rows, sheet = actions.read_sheet(tools, "https://docs.google.com/spreadsheets/d/SHEET123/edit#gid=0")
    assert sheet == {"spreadsheet_id": "SHEET123", "columns": 5, "rows": 2} and rows[0]["amount"] == "500"
    run, results = actions.start("w1", rows, "google sheet", sheet)
    assert run.counts == {"reject": 1, "approve": 1}
    kinds = [a.kind for a in run.actions]
    assert kinds == ["report", "report", "draft", "send", "writeback"]
    wb = run.actions[-1].preview
    assert wb["range"] == "F1:G3" and wb["values"][0] == ["clarum result", "clarum reason"]

    report = actions.do(run, run.actions[0].id, tools)
    assert report.status == "done" and report.result.endswith("/document/d/doc-1/edit")
    assert "1 rejected (50%)" in log["docs"][0]["content"] and log["docs"][0]["type"] == "text/markdown"

    draft = actions.do(run, run.actions[2].id, tools)
    assert draft.status == "done" and draft.result == "d-1"
    assert log["drafts"][0]["to"] is None and log["drafts"][0]["body"].startswith("For: the employee")


def test_sending_and_writing_back_need_a_person_and_google_asks_too():
    tools, log = fake_google()
    deploy.deploy("w1", workflow_with_actions(), [])
    rows, sheet = actions.read_sheet(tools, "SHEET123")
    run, _ = actions.start("w1", rows, "google sheet", sheet)
    wb = run.actions[-1]
    with pytest.raises(PermissionError):
        actions.do(run, wb.id, tools)  # nobody confirmed
    assert log["updates"] == []
    # even if the code tried, Google's own confirmation question is answered no without a person's confirm
    with pytest.raises(google.ToolError, match="update_values"):
        tools.call("sheets", "update_values", {"spreadsheet_id": "S", "range": "A1", "values": [["x"]]})
    assert log["updates"] == [] and tools.confirmations == ["Change this spreadsheet?"]
    assert actions.do(run, wb.id, tools, confirmed=True).status == "done"
    assert log["updates"][0]["range"] == "F1:G3" and log["updates"][0]["values"][1][0] == "reject"
    assert tools.confirmations[-1] == "Change this spreadsheet?"


def test_a_send_waits_for_its_draft_and_an_address():
    tools, log = fake_google()
    deploy.deploy("w1", workflow_with_actions(), [])
    run, _ = actions.start("w1", [LATE], "upload")
    send = next(a for a in run.actions if a.kind == "send")
    assert actions.do(run, send.id, tools, confirmed=True).error.endswith("create the draft first")
    actions.do(run, next(a for a in run.actions if a.kind == "draft").id, tools)
    assert "no email address" in actions.do(run, send.id, tools, confirmed=True).error  # "the employee" is a role
    assert log["sent"] == []


def test_without_google_reports_are_written_here_and_cancelling_a_draft_cancels_its_send():
    deploy.deploy("w1", workflow_with_actions(), [])
    run, _ = actions.start("w1", [LATE, FINE], "upload")
    report = actions.do(run, run.actions[0].id, None)
    assert report.status == "done" and report.result.endswith(".md")
    draft = next(a for a in run.actions if a.kind == "draft")
    actions.cancel(run, draft.id)
    assert {a.kind: a.status for a in actions.load(run.id).actions if a.kind in ("draft", "send")} == {"draft": "cancelled", "send": "cancelled"}
    assert [a.title for _, a in actions.pending(actions.recent())] == [run.actions[1].title]
