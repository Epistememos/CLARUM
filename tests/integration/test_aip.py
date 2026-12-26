"""The package for Palantir AIP: Foundry's own library is replaced by a stand-in that registers the function."""
import inspect
import io
import json
import sys
import types
import zipfile
from datetime import date
from decimal import Decimal
from typing import Optional

import pytest

from clarum.deployment import aip, registry
from clarum.rulebook.ir import InputField, TestCase as Case

from fixtures.sample_workflow import expense_workflow

LATE = {"amount": "500", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-05-01"}
FINE = {"amount": "20", "has_receipt": "yes", "category": "travel", "expense_date": "2025-03-01", "submission_date": "2025-03-05"}


@pytest.fixture(autouse=True)
def tmp_deployments(tmp_path, monkeypatch):
    monkeypatch.setattr(registry, "DEPLOY_DIR", tmp_path)
    registry._CACHE.clear()


@pytest.fixture
def registered(monkeypatch):
    """What `@function(api_name=...)` registered."""
    found = {}
    api = types.ModuleType("functions.api")
    api.function = lambda api_name: lambda f: found.setdefault(api_name, f)
    monkeypatch.setitem(sys.modules, "functions", types.ModuleType("functions"))
    monkeypatch.setitem(sys.modules, "functions.api", api)
    return found


def approved_workflow():
    wf = expense_workflow()
    wf.version = 3
    wf.tests = [Case(id="t1", name="late", record=LATE, expected_outcome="reject"),
                Case(id="t2", name="fine", record=FINE, expected_outcome="approve")]
    return wf


def deployed(registered, wf):
    registry.deploy("w1", wf)
    module = types.ModuleType("in_foundry")
    exec(compile(aip.source("w1", 3), "in_foundry", "exec"), module.__dict__)
    (name, f), = registered.items()
    return name, f, module


def test_the_function_answers_like_the_deployed_version(registered):
    wf = approved_workflow()
    name, f, module = deployed(registered, wf)
    assert name == aip.api_name(wf) and name[0].islower() and name.isalnum() and len(name) < 100
    for record in (LATE, FINE):
        typed = {k: module._coerce(k, module.INPUTS[k], v) for k, v in record.items()}  # Foundry passes Python values
        got, own = json.loads(f(**typed)), registry.run("w1", record)
        assert {k: got[k] for k in ("outcome", "status", "reason", "values")} == {k: own[k] for k in ("outcome", "status", "reason", "values")}
        assert got["rulebook_version"] == 3


def test_every_input_has_a_type_and_optional_ones_come_last(registered):
    wf = approved_workflow()
    wf.inputs.insert(0, InputField(id="class", description='a "note"', type="string", required=False, certainty="confirmed"))
    _, f, _ = deployed(registered, wf)
    p = inspect.signature(f).parameters
    assert p["amount"].annotation is Decimal and p["has_receipt"].annotation is bool and p["expense_date"].annotation is date
    assert list(p)[-1] == "class_" and p["class_"].annotation == Optional[str] and p["class_"].default is None
    assert inspect.signature(f).return_annotation is str and "travel" in f.__doc__


def test_the_package_holds_the_frozen_code_unchanged_and_refuses_an_edited_one(tmp_path):
    wf = approved_workflow()
    registry.deploy("w1", wf)
    z = zipfile.ZipFile(io.BytesIO(aip.package("w1", 3)))
    code = z.read(aip.function_name(wf) + ".py").decode("utf-8")
    assert code.startswith(registry.source("w1", 3).rstrip("\n"))
    assert aip.description(wf) in z.read("README.md").decode("utf-8")
    frozen = tmp_path / "w1" / "v3" / "workflow.py"
    frozen.write_text(frozen.read_text(encoding="utf-8") + "# edited\n", encoding="utf-8")
    with pytest.raises(registry.DeployError):
        aip.package("w1", 3)
