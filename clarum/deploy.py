"""Deploy a rulebook: freeze one version of its compiled code and answer requests with it.

Each deployed workflow has a folder under data/deployments/<workflow id>/:
  v<version>/workflow.py    the compiled module (deterministic: no model is called at run time)
  v<version>/model.json     the formal rulebook it was compiled from
  v<version>/manifest.json  name, version, when, the checks it passed, sha256 of the code
  live.json                 which version answers requests; no file means not deployed
  runs.jsonl                one line per request: when, version, outcome, status

A version is deployed only when the code compiles, nothing blocks in the checklist, and every approved
regression test passes. Earlier versions are kept, so going back is one click.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path

from . import compiler, messages
from .config import DATA_DIR
from .ir import Workflow

DEPLOY_DIR = DATA_DIR / "deployments"


class DeployError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _dir(workflow_id: str) -> Path:
    return DEPLOY_DIR / workflow_id


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---- checks before deploying -------------------------------------------------------------------

def run_suite(wf: Workflow, module) -> list[str]:
    """Run the approved regression tests; return the names of those that fail."""
    failed = []
    for t in wf.tests:
        jv = t.judgment_values or {}
        judge = (lambda node, q, crit, inputs, outs, jv=jv: jv.get(node)) if jv else None
        try:
            got = module.run(t.record, judge=judge)["outcome"]
        except Exception as e:  # a crash is a failure, not a reason to stop
            got = f"error: {e}"
        if got != t.expected_outcome:
            failed.append(f"{t.name} (expected {t.expected_outcome}, got {got})")
    return failed


def fresh_blocking(wf: Workflow) -> list[dict]:
    """The checklist run now, with today's checks (a saved checklist can predate a check)."""
    from . import analysis

    return [i.to_dict() for i in analysis.analyze(wf)[0] if i.severity == "blocking"]


def preflight(wf: Workflow, blocking: list[dict] | None = None) -> list[str]:
    """What stops this rulebook from being deployed (empty: it can be). The checklist is always run again here;
    `blocking` can add items the caller already knows about."""
    if not wf.decisions:
        return ["the rulebook has no decision yet"]
    try:
        module = compiler.load(compiler.compile_workflow(wf))
    except Exception as e:
        return [f"the code does not compile: {e}"]
    blocking = fresh_blocking(wf) + list(blocking or [])
    problems = []
    if blocking:
        problems.append(f"{len(blocking)} blocking item{'s' if len(blocking) > 1 else ''} in the checklist")
    if not wf.tests:
        problems.append("no approved regression tests: run and approve a test round first")
    else:
        failed = run_suite(wf, module)
        if failed:
            problems.append(f"{len(failed)} of {len(wf.tests)} regression tests fail: " + ", ".join(failed[:3]))
    return problems


# ---- deploying, going back, stopping ------------------------------------------------------------

def deploy(workflow_id: str, wf: Workflow, blocking: list[dict], by: str = "expert") -> dict:
    """Freeze this version and make it the live one. Raises DeployError with the reasons if it cannot."""
    problems = preflight(wf, blocking)
    if problems:
        raise DeployError(problems)
    source = compiler.compile_workflow(wf)
    vdir = _dir(workflow_id) / f"v{wf.version}"
    vdir.mkdir(parents=True, exist_ok=True)
    (vdir / "workflow.py").write_text(source, encoding="utf-8")
    (vdir / "model.json").write_text(wf.model_dump_json(indent=1), encoding="utf-8")
    manifest = {"workflow_id": workflow_id, "name": wf.meta.name, "version": wf.version, "deployed": _now(), "by": by,
                "rules": sum(len(d.rules) for d in wf.decisions), "tests_passed": len(wf.tests),
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()}
    (vdir / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    set_live(workflow_id, wf.version)
    return manifest


def set_live(workflow_id: str, version: int | None) -> None:
    """Make a deployed version the live one (going back), or stop answering with None."""
    live = _dir(workflow_id) / "live.json"
    if version is None:
        live.unlink(missing_ok=True)
        return
    if not (_dir(workflow_id) / f"v{version}" / "workflow.py").exists():
        raise DeployError([f"version {version} was never deployed"])
    live.write_text(json.dumps({"version": version, "since": _now()}), encoding="utf-8")


def remove(workflow_id: str) -> None:
    """Forget every deployed version of a workflow (used when the workflow itself is deleted)."""
    shutil.rmtree(_dir(workflow_id), ignore_errors=True)


# ---- what is deployed ---------------------------------------------------------------------------

def live_version(workflow_id: str) -> int | None:
    p = _dir(workflow_id) / "live.json"
    return json.loads(p.read_text(encoding="utf-8"))["version"] if p.exists() else None


def versions(workflow_id: str) -> list[int]:
    d = _dir(workflow_id)
    if not d.exists():
        return []
    return sorted(int(p.name[1:]) for p in d.glob("v*") if p.name[1:].isdigit() and (p / "workflow.py").exists())


def manifest(workflow_id: str, version: int) -> dict:
    return json.loads((_dir(workflow_id) / f"v{version}" / "manifest.json").read_text(encoding="utf-8"))


def runs(workflow_id: str, last: int | None = None) -> list[dict]:
    p = _dir(workflow_id) / "runs.jsonl"
    if not p.exists():
        return []
    lines = p.read_text(encoding="utf-8").splitlines()
    return [json.loads(x) for x in (lines[-last:] if last else lines) if x.strip()]


def summary(workflow_id: str) -> dict:
    """Live version, all versions, how many requests, the last one."""
    r = runs(workflow_id)
    return {"live": live_version(workflow_id), "versions": versions(workflow_id), "runs": len(r),
            "last_run": r[-1]["at"] if r else None}


def live_workflows() -> list[dict]:
    """Every workflow that answers requests: id, name, version and its input contract."""
    out = []
    if not DEPLOY_DIR.exists():
        return out
    for d in sorted(DEPLOY_DIR.iterdir()):
        v = live_version(d.name) if d.is_dir() else None
        if v is None:
            continue
        wf = _model(d.name, v)
        out.append({"id": d.name, "name": wf.meta.name, "version": v,
                    "inputs": [{"id": i.id, "type": i.type, "required": i.required, "allowed": i.allowed_values}
                               for i in wf.inputs],
                    "outcomes": wf.final_outcomes()})
    return out


# ---- answering a request ------------------------------------------------------------------------

_CACHE: dict[tuple[str, int], tuple] = {}


def _model(workflow_id: str, version: int) -> Workflow:
    return Workflow.model_validate_json((_dir(workflow_id) / f"v{version}" / "model.json").read_text(encoding="utf-8"))


def _loaded(workflow_id: str, version: int):
    key = (workflow_id, version)
    if key not in _CACHE:  # a deployed version never changes, so it is loaded once
        src = (_dir(workflow_id) / f"v{version}" / "workflow.py").read_text(encoding="utf-8")
        _CACHE[key] = (compiler.load(src, f"deployed_{workflow_id}_v{version}"), _model(workflow_id, version))
    return _CACHE[key]


def run(workflow_id: str, record: dict) -> dict:
    """Run one record through the live version, log it, and add the message to send if a template is saved."""
    version = live_version(workflow_id)
    if version is None:
        raise DeployError([f"workflow {workflow_id} is not deployed"])
    module, wf = _loaded(workflow_id, version)
    result = module.run(record)  # no judge: a judgment step returns ESCALATE rather than guessing
    out = {"workflow": workflow_id, "version": version, "outcome": result["outcome"], "status": result["status"],
           "reason": result["reason"], "values": result.get("values", {}), "trace": result.get("trace", [])}
    msg = messages.for_result(wf, result)
    if msg:
        out["message"] = msg
    with open(_dir(workflow_id) / "runs.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": _now(), "version": version, "outcome": out["outcome"], "status": out["status"]},
                           default=str) + "\n")
    return out


# ---- the API process (started and stopped from the app) -------------------------------------------

API_FILE = DEPLOY_DIR / "api.json"


def api_url(port: int) -> str:
    return f"http://localhost:{port}"


def api_status() -> dict | None:
    """{pid, port} when the API answers, otherwise None."""
    import urllib.request

    if not API_FILE.exists():
        return None
    info = json.loads(API_FILE.read_text(encoding="utf-8"))
    try:
        with urllib.request.urlopen(api_url(info["port"]) + "/health", timeout=0.4) as r:
            return info if r.status == 200 else None
    except OSError:
        return None


def start_api(port: int) -> dict:
    """Start `python -m clarum.serve` in the background; it keeps running when the page is closed."""
    import subprocess
    import sys
    import time

    from .config import ROOT

    DEPLOY_DIR.mkdir(parents=True, exist_ok=True)
    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS) if sys.platform == "win32" else 0
    log = open(DEPLOY_DIR / "api.log", "a", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-m", "clarum.serve", "--port", str(port)], cwd=str(ROOT),
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags,
                         start_new_session=sys.platform != "win32")
    info = {"pid": p.pid, "port": port, "since": _now()}
    API_FILE.write_text(json.dumps(info), encoding="utf-8")
    for _ in range(25):  # wait until it answers, up to 5 seconds
        if api_status():
            return info
        if p.poll() is not None:
            break
        time.sleep(0.2)
    raise DeployError([f"the api did not start on port {port} (see data/deployments/api.log)"])


def stop_api() -> None:
    import os
    import signal

    if not API_FILE.exists():
        return
    info = json.loads(API_FILE.read_text(encoding="utf-8"))
    try:
        os.kill(info["pid"], signal.SIGTERM)
    except OSError:
        pass  # already gone
    API_FILE.unlink(missing_ok=True)
