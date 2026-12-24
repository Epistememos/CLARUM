"""A workflow's way to live: its next step, reopening the interview, deploying and deleting."""
import pytest

from clarum import lifecycle, storage
from clarum.deployment import api, registry
from clarum.deployment.checks import run_checks
from clarum.interview import Session
from clarum.ontology import store

from integration.test_deploy import FINE, approved_workflow, blocked_workflow


@pytest.fixture(autouse=True)
def tmp_data(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "DEPLOY_DIR", tmp_path / "deployments")
    monkeypatch.setattr(storage, "SESSIONS_DIR", tmp_path / "sessions")
    monkeypatch.setattr(store, "ONTOLOGY_FILE", tmp_path / "ontology.json")
    registry._CACHE.clear()


def saved(wf, phase="complete"):
    s = Session(id="w1", workflow=wf, phase=phase)
    storage.delete(s.id)
    storage.save(s)
    return s


def step(s):
    n = lifecycle.progress(s, run_checks(s.workflow)).next
    return n.kind, n.label


def test_the_next_step_follows_the_checks():
    assert step(saved(blocked_workflow())) == ("open", "answer 1 open item")
    assert step(saved(approved_workflow(), "clarify")) == ("open", "continue the interview")
    untested = approved_workflow()
    untested.tests = []
    assert step(saved(untested, "testing")) == ("open", "test it")
    failing = approved_workflow()
    failing.tests[0].expected_outcome = "approve"
    assert step(saved(failing)) == ("open", "fix failing tests")

    s = saved(approved_workflow(version=3))
    assert step(s) == ("deploy", "deploy v3")
    lifecycle.deploy("w1")
    assert step(s) == ("run", "run")
    registry.run("w1", FINE)
    p = lifecycle.progress(s, run_checks(s.workflow))
    assert [(x.name, x.done, x.detail) for x in p.steps] == [("interview", True, "done"), ("tests", True, "2 approved"),
                                                             ("live", True, "v3"), ("runs", True, "1 request")]


def test_open_items_reopen_the_interview():
    s = saved(blocked_workflow())
    assert lifecycle.reopen_for_open_items(s) == 1
    assert s.phase == "clarify" and "1 item(s) are open" in s.transcript[-1].text
    ready = saved(approved_workflow())
    assert lifecycle.reopen_for_open_items(ready) == 0 and ready.phase == "complete" and not ready.transcript


def test_a_live_workflow_is_not_deleted_and_a_deleted_one_leaves_nothing():
    saved(approved_workflow())
    lifecycle.deploy("w1")
    o = store.Ontology(links=[store.Link(session_id=i, workflow="w", element_id="amount", element_kind="input", entity_id="expense")
                              for i in ("w1", "other")])
    store.save(o)
    with pytest.raises(registry.DeployError):
        lifecycle.delete("w1")
    registry.set_live("w1", None)
    lifecycle.delete("w1")
    assert storage.list_sessions() == [] and registry.versions("w1") == []
    assert [l.session_id for l in store.load().links] == ["other"]


def test_stopping_an_api_that_is_gone_ends_no_other_program(monkeypatch):
    registry.DEPLOY_DIR.mkdir(parents=True)
    api._api_file().write_text('{"pid": 4242, "port": 1}', encoding="utf-8")  # nothing answers on port 1
    killed = []
    monkeypatch.setattr(api.os, "kill", lambda pid, sig: killed.append(pid))
    api.stop()
    assert killed == [] and not api._api_file().exists()
