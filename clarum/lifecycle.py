"""A workflow's way from interview to live: where it stands, its one next step, and the moves between steps."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from . import storage
from .call import board, coach, handover
from .call.live import Draft
from .deployment import registry
from .deployment.checks import Checks
from .interview.session import Session, blocking_issues, refresh_analysis
from .ontology import store as ontology

PHASES = ["intake", "clarify", "best_practices", "testing", "complete"]
PHASE_LABEL = {"intake": "describe", "clarify": "clarify", "best_practices": "best practices",
               "testing": "test", "test_review": "test", "complete": "done"}
INTERVIEWING = ("intake", "clarify", "best_practices")  # the rulebook is still being written


@dataclass(frozen=True)
class Step:
    name: str
    done: bool
    detail: str


@dataclass(frozen=True)
class NextStep:
    kind: Literal["open", "deploy", "run"]  # open: something is left to do inside the workflow
    label: str
    why: str


@dataclass(frozen=True)
class Progress:
    steps: list[Step]
    next: NextStep
    live: int | None
    versions: list[int]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _next_step(s: Session, checks: Checks, live: int | None) -> NextStep:
    wf, open_items = s.workflow, len(checks.blocking)
    if open_items:
        return NextStep("open", f"answer {_plural(open_items, 'open item')}",
                        "the checklist still has open items; the interview asks about each one.")
    if s.phase in INTERVIEWING:
        return NextStep("open", "continue the interview", "the interview is not finished yet.")
    if not checks.tests:
        return NextStep("open", "test it", "run a test round in the chat, review it, and approve it as the regression suite.")
    if checks.failing:
        return NextStep("open", "fix failing tests", checks.failing_text)
    if live != wf.version and not checks.problems:
        return NextStep("deploy", f"deploy v{wf.version}", "everything is checked: deploying freezes this version and makes it live.")
    if live is not None:
        return NextStep("run", "run", "run it on a google sheet or a file; what it asks for waits in the outbox.")
    return NextStep("open", "open", checks.problems[0] if checks.problems else "")


def progress(s: Session, checks: Checks) -> Progress:
    """`checks` comes from deployment.checks.run_checks(s.workflow); the caller may keep it per version."""
    wf, info = s.workflow, registry.summary(s.id)
    live, versions, interviewing = info["live"], info["versions"], s.phase in INTERVIEWING
    if checks.blocking:
        interview = f"{len(checks.blocking)} to answer"
    else:
        interview = PHASE_LABEL[s.phase] if interviewing else "done"
    tests = "failing" if checks.failing else f"{checks.tests} approved" if checks.tests else "none yet"
    if live is not None:
        where = f"v{live}" + (f", v{wf.version} ready" if live != wf.version and not checks.problems else "")
    else:
        where = f"stopped (v{versions[-1]})" if versions else "not deployed"
    steps = [Step("interview", not checks.blocking and not interviewing, interview),
             Step("tests", checks.tests > 0 and not checks.failing, tests),
             Step("live", live is not None, where),
             Step("runs", info["runs"] > 0, _plural(info["runs"], "request"))]
    return Progress(steps, _next_step(s, checks, live), live, versions)


def reopen_for_open_items(s: Session) -> int:
    """Bring the saved checklist up to today's checks; with open items, go back to the interview and say so."""
    refresh_analysis(s)
    n = len(blocking_issues(s))
    if n:
        if s.phase not in INTERVIEWING:
            s.phase, s.question = "clarify", None
        s.say(f"{n} item(s) are open in the checklist (see the checklist tab). Send any message, "
              "for example \"continue\", and I will ask about them one at a time.", "system")
    return n


def deploy(workflow_id: str) -> dict:
    """Freeze the saved version, make it live and note it in the chat. Raises DeployError with the reasons if it cannot."""
    s = storage.load(workflow_id)
    m = registry.deploy(workflow_id, s.workflow)
    s.say(f"Deployed version {m['version']}: {m['tests_passed']} regression tests passed. "
          f"It answers at POST /workflows/{workflow_id}/run while the api runs.", "system")
    storage.save(s)
    return m


def delete(workflow_id: str) -> None:
    """Remove a workflow everywhere: its session and calls, its deployed versions and its links to the shared assets."""
    if registry.live_version(workflow_id) is not None:
        raise registry.DeployError(["it is live: stop it from answering first"])
    storage.delete(workflow_id)
    registry.remove(workflow_id)
    ontology.forget(workflow_id)
    board.delete_of(workflow_id)


def process_call(call: board.Call) -> Draft:
    """Put what was said so far in a call in its rulebook, while the call goes on. Raises with the reason when it cannot."""
    try:
        with storage.editing(call.session_id, f"the call with {call.expert}"):
            s = storage.load(call.session_id)
            try:
                refused = handover.build(s, call, ended=False)
            finally:
                storage.save(s)  # what a failed try cost, and the steps before it, count too
    except storage.Busy as e:
        raise RuntimeError(f"{e} is working on this workflow right now") from e
    if refused:
        raise RuntimeError(refused[0])
    return Draft(about=coach.background(s), revision=s.revision, budget=max(0.0, s.settings.budget_usd - s.ledger.total + call.ledger.total))
