"""Shared ontology: merge rules, cross-rulebook reuse, graph data and vault export (no API calls)."""
import pytest

from clarum import engine, export, ontology

from sample_workflow import expense_workflow


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ontology, "ONTOLOGY_FILE", tmp_path / "ontology.json")
    monkeypatch.setattr(export, "OUTPUTS_DIR", tmp_path / "out")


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
    o = ontology.Ontology()
    wf = expense_workflow()
    notes = ontology.merge(o, "s1", wf.meta.name, ontology.workflow_elements(wf), proposal(
        links=proposal()["links"] + [{"element_id": "ghost", "entity_id": "employee", "role": "concerns"},
                                     {"element_id": "amount", "entity_id": "unknown_thing", "role": "concerns"}]))
    assert set(o.entities) == {"expense_report", "employee"}
    assert len(o.links_for("s1")) == 3
    assert any("ghost" in n for n in notes) and any("unknown_thing" in n for n in notes)
    assert o.relations[0].type == "submitted_by"


def test_second_rulebook_reuses_the_same_asset():
    o = ontology.Ontology()
    wf = expense_workflow()
    ontology.merge(o, "s1", "expense check", ontology.workflow_elements(wf), proposal())
    # another rulebook calls it a "reimbursement request": same entity id, new alias
    ontology.merge(o, "s2", "travel policy", ontology.workflow_elements(wf), proposal(
        entities=[{"id": "expense_report", "name": "x", "description": "", "aliases": ["Reimbursement request"]}],
        relations=[]))
    assert list(o.entities) == ["expense_report", "employee"]
    assert "reimbursement request" in o.entities["expense_report"].aliases
    assert o.entities["expense_report"].name == "expense report"  # existing entity not overwritten
    assert set(o.rulebooks_for("expense_report")) == {"s1", "s2"}


def test_remapping_replaces_old_links_and_rejects_bad_ids():
    o = ontology.Ontology()
    wf = expense_workflow()
    els = ontology.workflow_elements(wf)
    ontology.merge(o, "s1", "w", els, proposal())
    notes = ontology.merge(o, "s1", "w", els, {"entities": [{"id": "Bad Id!!", "name": "", "description": "", "aliases": []}],
                                               "links": [{"element_id": "amount", "entity_id": "employee", "role": "concerns"}],
                                               "relations": []})
    assert [(l.element_id, l.entity_id) for l in o.links_for("s1")] == [("amount", "employee")]
    assert "bad_id" in o.entities  # normalised to a valid id rather than dropped
    assert not notes or all("invalid" not in n for n in notes)


def test_graph_data_and_vaults(tmp_path):
    s = engine.Session(id="s1")
    s.workflow = expense_workflow()
    o = ontology.Ontology()
    ontology.merge(o, "s1", "expense check", ontology.workflow_elements(s.workflow), proposal())
    ontology.merge(o, "s2", "travel policy", ontology.workflow_elements(s.workflow), proposal())
    ontology.save(o)

    g = ontology.graph_for_session(s, ontology.load())
    ids = {n["id"] for n in g["nodes"]}
    assert "entity:expense_report" in ids and "amount" in ids and "outcome_approve" in ids
    assert {"source": "amount", "target": "entity:expense_report", "type": "attribute_of"} in g["links"]
    shared = next(n for n in g["nodes"] if n["id"] == "entity:expense_report")
    assert shared["shared"] == 2

    ga = ontology.graph_all(o, {"s1": "expense check", "s2": "travel policy"})
    assert {"rulebook:s1", "rulebook:s2", "entity:expense_report"} <= {n["id"] for n in ga["nodes"]}

    files = export.export_all(s)
    note = (files["vault"] / "Assets" / "asset_expense_report.md").read_text(encoding="utf-8")
    assert "travel policy" in note or "Also used by other rulebooks" in note
    amount = (files["vault"] / "Data dictionary" / "Inputs" / "amount.md").read_text(encoding="utf-8")
    assert "[[asset_expense_report|expense report]]" in amount
    assert len(list((files["ontology_vault"] / "Rulebooks").glob("*.md"))) == 2
