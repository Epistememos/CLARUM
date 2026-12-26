"""The local API as a background process, started and stopped from the app (what it serves: serve.py)."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from ..config import ROOT, write_file
from . import registry

DEFAULT_PORT = 8600


def _api_file() -> Path:
    return registry.DEPLOY_DIR / "api.json"


def url(port: int) -> str:
    return f"http://localhost:{port}"


def status() -> dict | None:
    """{pid, port} when the API answers, otherwise None."""
    if not _api_file().exists():
        return None
    info = json.loads(_api_file().read_text(encoding="utf-8"))
    try:
        with urllib.request.urlopen(url(info["port"]) + "/health", timeout=0.4) as r:
            return info if r.status == 200 else None
    except OSError:
        return None


def start(port: int = DEFAULT_PORT) -> dict:
    """Start `python -m clarum.deployment.serve` in the background; it keeps running when the page is closed.

    Already running: nothing is started, a second one would leave the first without anybody to stop it."""
    if running := status():
        return running
    registry.DEPLOY_DIR.mkdir(parents=True, exist_ok=True)
    flags = (subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS) if sys.platform == "win32" else 0
    log = open(registry.DEPLOY_DIR / "api.log", "a", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-m", "clarum.deployment.serve", "--port", str(port)], cwd=str(ROOT),
                         stdout=log, stderr=log, stdin=subprocess.DEVNULL, creationflags=flags,
                         start_new_session=sys.platform != "win32")
    info = {"pid": p.pid, "port": port, "since": registry.now()}
    write_file(_api_file(), json.dumps(info))
    for _ in range(25):  # wait until it answers, up to 5 seconds
        time.sleep(0.2)
        if p.poll() is not None:  # the port is taken: whoever answers there is not ours
            break
        if status():
            return info
    if p.poll() is None:
        p.terminate()
    _api_file().unlink(missing_ok=True)
    raise registry.DeployError([f"the api did not start on port {port} (see data/deployments/api.log)"])


def stop() -> None:
    """Stop the API. A process is ended only while the API answers: an old pid may belong to another program by now."""
    info = status()
    if info:
        os.kill(info["pid"], signal.SIGTERM)
    _api_file().unlink(missing_ok=True)
