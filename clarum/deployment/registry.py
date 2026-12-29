"""Deployed rulebooks: freeze one version of its compiled code and answer requests with it.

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
import os
import shutil
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .. import files, lookups
from ..config import DATA_DIR
from ..rulebook import compiler, messages
from ..rulebook.ir import Workflow
from .checks import run_checks

DEPLOY_DIR = DATA_DIR / "deployments"


class DeployError(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _dir(workflow_id: str) -> Path:
    return DEPLOY_DIR / workflow_id


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


# ---- deploying, going back, stopping ------------------------------------------------------------

def deploy(workflow_id: str, wf: Workflow, by: str = "expert") -> dict:
    """Freeze this version and make it the live one. Raises DeployError with the reasons if it cannot."""
    problems = run_checks(wf).problems
    if problems:
        raise DeployError(problems)
    source = compiler.compile_workflow(wf)
    vdir = _dir(workflow_id) / f"v{wf.version}"
    vdir.mkdir(parents=True, exist_ok=True)
    files.write(vdir / "workflow.py", source)
    files.write(vdir / "model.json", wf.model_dump_json(indent=1))
    manifest = {"workflow_id": workflow_id, "name": wf.meta.name, "version": wf.version, "deployed": now(), "by": by,
                "rules": sum(len(d.rules) for d in wf.decisions), "tests_passed": len(wf.tests),
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest()}
    files.write(vdir / "manifest.json", json.dumps(manifest, indent=1))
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
    files.write(live, json.dumps({"version": version, "since": now()}))


def remove(workflow_id: str) -> None:
    """Forget every deployed version of a workflow (used when the workflow itself is deleted)."""
    shutil.rmtree(_dir(workflow_id), ignore_errors=True)


# ---- what is deployed ---------------------------------------------------------------------------

def live_version(workflow_id: str) -> int | None:
    p = _dir(workflow_id) / "live.json"
    try:
        return json.loads(files.read(p))["version"]
    except FileNotFoundError:
        return None


def versions(workflow_id: str) -> list[int]:
    d = _dir(workflow_id)
    if not d.exists():
        return []
    return sorted(int(p.name[1:]) for p in d.glob("v*") if p.name[1:].isdigit() and (p / "workflow.py").exists())


def manifest(workflow_id: str, version: int) -> dict:
    return json.loads(files.read(_dir(workflow_id) / f"v{version}" / "manifest.json"))


def runs(workflow_id: str, last: int | None = None) -> list[dict]:
    p = _dir(workflow_id) / "runs.jsonl"
    if not p.exists():
        return []
    lines = files.read(p).splitlines()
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
                    "inputs": [{"id": i.id, "type": i.type, "required": i.required, "allowed": i.allowed_values,
                                **({"looked_up": i.lookup.source} if i.lookup else {})}
                               for i in wf.inputs],
                    "outcomes": wf.final_outcomes()})
    return out


# ---- answering a request ------------------------------------------------------------------------

_CACHE: dict[tuple[str, int, str], tuple] = {}
_LOG_LOCK = threading.Lock()


@contextmanager
def _alone(path: Path):
    """One writer at a time, among threads and among programs (the app and the API log to the same file)."""
    with _LOG_LOCK, open(path, "a+b") as f:
        if os.name == "nt":
            import msvcrt
            while True:
                try:
                    f.seek(0)
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.002)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)  # released when the file closes
            yield


def _model(workflow_id: str, version: int) -> Workflow:
    return Workflow.model_validate_json(files.read(_dir(workflow_id) / f"v{version}" / "model.json"))


def source(workflow_id: str, version: int) -> str:
    """The frozen code of one version, refused if it is not the code that passed the checks."""
    src = files.read(_dir(workflow_id) / f"v{version}" / "workflow.py")
    if hashlib.sha256(src.encode("utf-8")).hexdigest() != manifest(workflow_id, version)["sha256"]:
        raise DeployError([f"the code of version {version} was changed after it was deployed: deploy it again"])
    return src


def load_version(workflow_id: str, version: int) -> tuple:
    """(module, rulebook) of one deployed version. Code that is not the code that passed the checks never runs."""
    sha = manifest(workflow_id, version)["sha256"]
    key = (workflow_id, version, sha)  # deployed again under the same number: loaded again
    if key not in _CACHE:
        _CACHE[key] = (compiler.load(source(workflow_id, version), f"deployed_{workflow_id}_v{version}"), _model(workflow_id, version))
    return _CACHE[key]


def run(workflow_id: str, record: dict, version: int | None = None) -> dict:
    """Run one record, log it, and add the message to send if a template is saved.

    The live version answers unless `version` is given: a run over many rows names it, so that every row is
    decided by the same version even if another one goes live meanwhile.
    """
    version = version if version is not None else live_version(workflow_id)
    if version is None:
        raise DeployError([f"workflow {workflow_id} is not deployed"])
    module, wf = load_version(workflow_id, version)
    record, found = lookups.fill(wf, record)  # the facts first, then the frozen code
    result = module.run(record)  # no judge: a judgment step returns ESCALATE rather than guessing
    if result["status"] == "missing_data" and any(n["missing"] for n in found.values()):
        result["reason"] += f". Looked up: {lookups.in_words(found)}"
    out = {"workflow": workflow_id, "version": version, "outcome": result["outcome"], "status": result["status"],
           "reason": result["reason"], "values": result.get("values", {}), "trace": result.get("trace", [])}
    if found:
        out["looked_up"] = found
    msg = messages.for_result(wf, result)
    if msg:
        out["message"] = msg
    folder = _dir(workflow_id)
    with _alone(folder / "runs.lock"), open(folder / "runs.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"at": now(), "version": version, "outcome": out["outcome"], "status": out["status"],
                            **({"looked_up": found} if found else {})},
                           default=str) + "\n")
    return out
