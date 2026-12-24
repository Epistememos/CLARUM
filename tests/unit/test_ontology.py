"""Shared ontology: merge rules, cross-rulebook reuse, graph data and vault export (no API calls)."""
import pytest

from clarum import interview
from clarum.export import bundle
from clarum.ontology import graph, store
from clarum.ontology.mapping import workflow_elements

from fixtures.sample_workflow import expense_workflow


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "ONTOLOGY_FILE", tmp_path / "ontology.json")
    monkeypatch.setattr(bundle, "OUTPUTS_DIR", tmp_path / "out")


def proposal(**extra):
    p = {
        "entities": [{"id": "expense_report", "name": "expense report", "description": "a claim for reimbursement", "aliases": ["claim"]},
                     {"id": "employee", "name": "employee", "description": "", "aliases": []}],
        "links": [{"element_id": "amount", "entity_id": "expense_report", "role": "attribute_of"},
                  {"element_id": "reject_late", "entity_id": "expense_report", "role": "concerns"},
                  {"element_id": "approve", "entity_id": "expense_report", "role": "applies_to"}],
        "relations": [{"source": "expense_report", "type": "submitted_by", "target": "employee"}],
    }
    p.update(extra)
    return p


def test_merge_validates_and_links():
    o = store.Ontology()
    wf = expense_workflow()
    notes = store.merge(o, "s1", wf.meta.name, workflow_elements(wf), proposal(
        links=proposal()["links"] + [{"element_id": "ghost", "entity_id": "employee", "role": "concerns"},
                                     {"element_id": "amount", "entity_id": "unknown_thing", "role": "concerns"}]))
    assert set(o.entities) == {"expense_report", "employee"}
    assert len(o.links_for("s1")) == 3
    assert any("ghost" in n for n in notes) and any("unknown_thing" in n for n in notes)
    assert o.relations[0].type == "submitted_by"


def test_second_rulebook_reuses_the_same_asset():
    o = store.Ontology()
    wf = expense_workflow()
    store.merge(o, "s1", "expense check", workflow_elements(wf), proposal())
    # another rulebook calls it a "reimbursement request": same entity id, new alias
    store.merge(o, "s2", "travel policy", workflow_elements(wf), proposal(
        entities=[{"id": "expense_report", "name": "x", "description": "", "aliases": ["Reimbursement request"]}],
        relations=[]))
    assert list(o.entities) == ["expense_report", "employee"]
    assert "reimbursement request" in o.entities["expense_report"].aliases
    assert o.entities["expense_report"].name == "expense report"  # existing entity not overwritten
    assert set(o.rulebooks_for("expense_report")) == {"s1", "s2"}


def test_remapping_replaces_old_links_and_rejects_bad_ids():
    o = store.Ontology()
    wf = expense_workflow()
    els = workflow_elements(wf)
    store.merge(o, "s1", "w", els, proposal())
    notes = store.merge(o, "s1", "w", els, {"entities": [{"id": "Bad Id!!", "name": "", "description": "", "aliases": []}],
                                               "links": [{"element_id": "amount", "entity_id": "employee", "role": "concerns"}],
                                               "relations": []})
    assert [(l.element_id, l.entity_id) for l in o.links_for("s1")] == [("amount", "employee")]
    assert "bad_id" in o.entities  # normalised to a valid id rather than dropped
    assert not notes or all("invalid" not in n for n in notes)


def _asset(eid, kind_of=""):
    return {"id": eid, "name": eid.replace("_", " "), "description": "", "aliases": [], "kind_of": kind_of}


def test_specific_assets_meet_at_their_general_category():
    o = store.Ontology()
    els = workflow_elements(expense_workflow())
    # the category is only named by kind_of here: code creates it
    store.merge(o, "s1", "expense check", els, {"entities": [_asset("employee_expense_report", "expense")],
                                                   "links": [{"element_id": "amount", "entity_id": "employee_expense_report", "role": "attribute_of"}],
                                                   "relations": []})
    store.merge(o, "s2", "it audit", els, {"entities": [_asset("expense"), _asset("it_ledger_expense", "expense")],
                                              "links": [{"element_id": "amount", "entity_id": "it_ledger_expense", "role": "attribute_of"}],
                                              "relations": []})
    assert o.entities["employee_expense_report"].kind_of == "expense" and o.entities["it_ledger_expense"].kind_of == "expense"
    assert o.is_category("expense") and o.kinds("expense") == ["employee_expense_report", "it_ledger_expense"]
    assert set(o.rulebooks_under("expense")) == {"s1", "s2"} and not o.rulebooks_for("expense")

    ga = graph.graph_all(o, {"s1": "expense check", "s2": "it audit"})
    cat = next(n for n in ga["nodes"] if n["id"] == "entity:expense")
    assert cat["kind"] == "category" and cat["shared"] == 2
    kind_links = {(l["source"], l["target"]) for l in ga["links"] if l["type"] == "kind_of"}
    assert kind_links == {("entity:employee_expense_report", "entity:expense"), ("entity:it_ledger_expense", "entity:expense")}

    s = interview.Session(id="s1")
    s.workflow = expense_workflow()
    g = graph.graph_for_session(s, o)  # one rulebook's view still shows the category above its asset
    assert {"source": "entity:employee_expense_report", "target": "entity:expense", "type": "kind_of"} in g["links"]
    assert "entity:it_ledger_expense" not in {n["id"] for n in g["nodes"]}


def test_hierarchy_never_loops_and_placements_are_kept():
    o = store.Ontology()
    els = workflow_elements(expense_workflow())
    store.merge(o, "s1", "w", els, {"entities": [_asset("a", "b"), _asset("b")], "links": [], "relations": []})
    notes = store.merge(o, "s2", "w", els, {"entities": [_asset("b", "a")], "links": [], "relations": []})
    assert o.entities["b"].kind_of == "" and any("loop" in n for n in notes)
    notes = store.merge(o, "s3", "w", els, {"entities": [_asset("a", "c")], "links": [], "relations": []})
    assert o.entities["a"].kind_of == "b" and any("kept" in n for n in notes)
    assert store.merge(o, "s4", "w", els, {"entities": [_asset("d", "d")], "links": [], "relations": []}) == []
    assert o.entities["d"].kind_of == ""


def test_leftover_assets_are_hidden():
    o = store.Ontology()
    els = workflow_elements(expense_workflow())
    store.merge(o, "s1", "w", els, proposal())  # maps to expense_report
    store.merge(o, "s1", "w", els, {"entities": [_asset("employee_expense_report", "expense")],  # re-mapped
                                       "links": [{"element_id": "amount", "entity_id": "employee_expense_report", "role": "attribute_of"}],
                                       "relations": []})
    assert o.in_use() == {"employee_expense_report", "expense"}
    ids = {n["id"] for n in graph.graph_all(o, {})["nodes"]}
    assert "entity:expense_report" not in ids and "entity:employee" not in ids and "entity:expense" in ids


def test_graph_data_and_vaults(tmp_path):
    s = interview.Session(id="s1")
    s.workflow = expense_workflow()
    o = store.Ontology()
    store.merge(o, "s1", "expense check", workflow_elements(s.workflow), proposal())
    store.merge(o, "s2", "travel policy", workflow_elements(s.workflow), proposal())
    store.save(o)

    g = graph.graph_for_session(s, store.load())
    ids = {n["id"] for n in g["nodes"]}
    assert "entity:expense_report" in ids and "amount" in ids and "outcome_approve" in ids
    assert {"source": "amount", "target": "entity:expense_report", "type": "attribute_of"} in g["links"]
    shared = next(n for n in g["nodes"] if n["id"] == "entity:expense_report")
    assert shared["shared"] == 2

    ga = graph.graph_all(o, {"s1": "expense check", "s2": "travel policy"})
    assert {"rulebook:s1", "rulebook:s2", "entity:expense_report"} <= {n["id"] for n in ga["nodes"]}

    files = bundle.export_all(s)
    note = (files["vault"] / "Assets" / "asset_expense_report.md").read_text(encoding="utf-8")
    assert "travel policy" in note or "Also used by other rulebooks" in note
    amount = (files["vault"] / "Data dictionary" / "Inputs" / "amount.md").read_text(encoding="utf-8")
    assert "[[asset_expense_report|expense report]]" in amount
    assert len(list((files["ontology_vault"] / "Rulebooks").glob("*.md"))) == 2


def test_vault_notes_show_the_hierarchy():
    s = interview.Session(id="s1")
    s.workflow = expense_workflow()
    o = store.Ontology()
    store.merge(o, "s1", "expense check", workflow_elements(s.workflow),
                   {"entities": [_asset("expense"), _asset("employee_expense_report", "expense")],
                    "links": [{"element_id": "amount", "entity_id": "employee_expense_report", "role": "attribute_of"}],
                    "relations": []})
    store.save(o)
    files = bundle.export_all(s)
    for vault in (files["vault"], files["ontology_vault"]):
        specific = (vault / "Assets" / "asset_employee_expense_report.md").read_text(encoding="utf-8")
        category = (vault / "Assets" / "asset_expense.md").read_text(encoding="utf-8")
        assert "A kind of [[asset_expense|expense]]" in specific
        assert "## Kinds" in category and "[[asset_employee_expense_report|" in category and "kind/category" in category
