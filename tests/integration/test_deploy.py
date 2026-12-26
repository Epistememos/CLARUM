"""Deploying a rulebook: only a checked, tested version goes live; requests are answered by its frozen code."""
import hashlib
import http.client
import json
import socket
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pytest

from clarum.deployment import api, registry, serve
from clarum.deployment.checks import run_checks
from clarum.rulebook.ir import TestCase as Case

from fixtures.sample_workflow import expense_workflow

LATE = {"amount": "500", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-05-01"}
FINE = {"amount": "20", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-03-05"}


@pytest.fixture(autouse=True)
def tmp_deployments(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "DEPLOY_DIR", tmp_path)
    registry._CACHE.clear()


def approved_workflow(version=3):
    wf = expense_workflow()
    wf.version = version
    wf.tests = [Case(id="t1", name="late", record=LATE, expected_outcome="reject"),
                Case(id="t2", name="fine", record=FINE, expected_outcome="approve")]
    return wf


def blocked_workflow():
    wf = approved_workflow()
    next(i for i in wf.inputs if i.id == "category").follows_general_rules = []  # 'travel' and 'meals' now block
    return wf


def test_nothing_is_deployed_without_approved_tests_or_with_blocking_items():
    wf = expense_workflow()
    assert any("no approved regression tests" in p for p in run_checks(wf).problems)
    assert any("blocking" in p for p in run_checks(blocked_workflow()).problems)
    with pytest.raises(registry.DeployError):
        registry.deploy("w1", wf)
    assert registry.live_version("w1") is None


def test_a_failing_regression_test_blocks_the_deploy():
    wf = approved_workflow()
    wf.tests[0].expected_outcome = "approve"  # the code says reject
    problems = run_checks(wf).problems
    assert problems and "1 of 2 regression tests fail" in problems[0]


def test_deploy_freezes_the_version_and_answers_with_it():
    wf = approved_workflow(version=3)
    m = registry.deploy("w1", wf)
    assert m["version"] == 3 and m["tests_passed"] == 2 and len(m["sha256"]) == 64
    assert hashlib.sha256((registry.DEPLOY_DIR / "w1" / "v3" / "workflow.py").read_bytes()).hexdigest() == m["sha256"]
    assert registry.live_version("w1") == 3
    out = registry.run("w1", LATE)
    assert out["outcome"] == "reject" and out["version"] == 3
    assert registry.runs("w1")[-1]["outcome"] == "reject"
    assert registry.summary("w1")["runs"] == 1


def test_going_back_and_stopping():
    registry.deploy("w1", approved_workflow(version=3))
    registry.deploy("w1", approved_workflow(version=4))
    assert registry.versions("w1") == [3, 4] and registry.live_version("w1") == 4
    registry.set_live("w1", 3)
    assert registry.run("w1", FINE)["version"] == 3
    registry.set_live("w1", None)
    with pytest.raises(registry.DeployError):
        registry.run("w1", FINE)
    with pytest.raises(registry.DeployError):
        registry.set_live("w1", 9)


def test_the_api_runs_one_record_or_many():
    registry.deploy("w1", approved_workflow())
    srv = serve.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        listed = json.load(urllib.request.urlopen(base + "/workflows"))["workflows"]
        assert [w["id"] for w in listed] == ["w1"] and any(i["id"] == "amount" for i in listed[0]["inputs"])

        def post(body):
            req = urllib.request.Request(base + "/workflows/w1/run", data=json.dumps(body).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            return json.load(urllib.request.urlopen(req))

        assert post(LATE)["outcome"] == "reject"
        assert [r["outcome"] for r in post({"records": [LATE, FINE]})["results"]] == ["reject", "approve"]
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(urllib.request.Request(base + "/workflows/nope/run", data=b"{}", method="POST"))
        assert e.value.code == 404
    finally:
        srv.shutdown()


def test_a_stale_checklist_cannot_let_a_blocked_version_through():
    wf = blocked_workflow()
    problems = run_checks(wf).problems  # nothing saved is trusted: the checklist runs again
    assert problems and "blocking" in problems[0]
    with pytest.raises(registry.DeployError):
        registry.deploy("w1", wf)


def test_the_api_refuses_broken_requests_and_stays_up():
    registry.deploy("w1", approved_workflow())
    srv = serve.make_server(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def status(body, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        c.request("POST", "/workflows/w1/run", body, headers or {})
        return c.getresponse().status

    try:
        assert status(b"\xff\xfe\x00") == 400
        assert status(b'{"records": "x"}') == 400
        assert status(None, {"Content-Length": "abc"}) == 400
        assert status(None, {"Content-Length": "-1"}) == 400
        assert status(json.dumps(FINE)) == 200
        with pytest.raises(OSError):  # two servers on one port: requests would go to either
            serve.make_server(srv.server_address[1])
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("amount", ["Infinity", "NaN", "1e999999", "7.500,50", "7,5", "1,23,456", ",500", True, [1]])
def test_a_number_that_cannot_be_read_is_never_decided(amount):
    registry.deploy("w1", approved_workflow())
    assert registry.run("w1", {**FINE, "amount": amount})["outcome"] == "INVALID_INPUT"


@pytest.mark.parametrize("amount", ["20", " 20.50 ", 20, 20.5, "1,234.50", "-1,234", "0"])
def test_ordinary_numbers_are_read(amount):
    registry.deploy("w1", approved_workflow())
    assert registry.run("w1", {**FINE, "amount": amount})["status"] == "ok"


def test_requests_at_the_same_time_are_all_answered_and_logged_while_versions_switch():
    registry.deploy("w1", approved_workflow(version=3))
    registry.deploy("w1", approved_workflow(version=4))
    with ThreadPoolExecutor(8) as pool:
        answers = [pool.submit(registry.run, "w1", FINE) for _ in range(300)]
        for i in range(60):
            registry.set_live("w1", 3 + i % 2)
        assert all(a.result()["outcome"] == "approve" for a in answers)
    assert len(registry.runs("w1")) == 300


def test_only_the_code_that_passed_the_checks_runs(tmp_path):
    registry.deploy("w1", approved_workflow())
    assert registry.run("w1", FINE)["outcome"] == "approve"
    f = tmp_path / "w1" / "v3" / "workflow.py"
    f.write_text(f.read_text(encoding="utf-8") + "\n# edited\n", encoding="utf-8")
    registry._CACHE.clear()
    with pytest.raises(registry.DeployError, match="changed after it was deployed"):
        registry.run("w1", FINE)


def test_deploying_the_same_number_again_replaces_what_is_in_memory():
    registry.deploy("w1", approved_workflow())
    before = registry.load_version("w1", 3)[0]
    wf = approved_workflow()
    wf.meta.name = "renamed"
    registry.deploy("w1", wf)
    assert registry.load_version("w1", 3)[0] is not before


def test_starting_the_api_twice_keeps_one():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    first = api.start(port)
    try:
        assert api.start(port)["pid"] == first["pid"]
    finally:
        api.stop()
    assert api.status() is None
