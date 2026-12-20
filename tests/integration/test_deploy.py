"""Deploying a rulebook: only a checked, tested version goes live; requests are answered by its frozen code."""
import json
import threading
import urllib.request

import pytest

from clarum import deploy, serve
from clarum.ir import TestCase as Case

from fixtures.sample_workflow import expense_workflow

LATE = {"amount": "500", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-05-01"}
FINE = {"amount": "20", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-03-05"}


@pytest.fixture(autouse=True)
def tmp_deployments(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "DEPLOY_DIR", tmp_path)
    deploy._CACHE.clear()


def approved_workflow(version=3):
    wf = expense_workflow()
    wf.version = version
    wf.tests = [Case(id="t1", name="late", record=LATE, expected_outcome="reject"),
                Case(id="t2", name="fine", record=FINE, expected_outcome="approve")]
    return wf


def test_nothing_is_deployed_without_approved_tests_or_with_blocking_items():
    wf = expense_workflow()
    assert any("no approved regression tests" in p for p in deploy.preflight(wf, []))
    assert any("blocking" in p for p in deploy.preflight(approved_workflow(), [{"severity": "blocking"}]))
    with pytest.raises(deploy.DeployError):
        deploy.deploy("w1", wf, [])
    assert deploy.live_version("w1") is None


def test_a_failing_regression_test_blocks_the_deploy():
    wf = approved_workflow()
    wf.tests[0].expected_outcome = "approve"  # the code says reject
    problems = deploy.preflight(wf, [])
    assert problems and "1 of 2 regression tests fail" in problems[0]


def test_deploy_freezes_the_version_and_answers_with_it():
    wf = approved_workflow(version=3)
    m = deploy.deploy("w1", wf, [])
    assert m["version"] == 3 and m["tests_passed"] == 2 and len(m["sha256"]) == 64
    assert deploy.live_version("w1") == 3
    out = deploy.run("w1", LATE)
    assert out["outcome"] == "reject" and out["version"] == 3
    assert deploy.runs("w1")[-1]["outcome"] == "reject"
    assert deploy.summary("w1")["runs"] == 1


def test_going_back_and_stopping():
    deploy.deploy("w1", approved_workflow(version=3), [])
    deploy.deploy("w1", approved_workflow(version=4), [])
    assert deploy.versions("w1") == [3, 4] and deploy.live_version("w1") == 4
    deploy.set_live("w1", 3)
    assert deploy.run("w1", FINE)["version"] == 3
    deploy.set_live("w1", None)
    with pytest.raises(deploy.DeployError):
        deploy.run("w1", FINE)
    with pytest.raises(deploy.DeployError):
        deploy.set_live("w1", 9)


def test_the_api_runs_one_record_or_many():
    deploy.deploy("w1", approved_workflow(), [])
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
    wf = approved_workflow()
    next(i for i in wf.inputs if i.id == "category").follows_general_rules = []  # 'travel' and 'meals' now block
    problems = deploy.preflight(wf, [])  # the caller passes no blocking item, as an old saved checklist would
    assert problems and "blocking" in problems[0]
    with pytest.raises(deploy.DeployError):
        deploy.deploy("w1", wf, [])
