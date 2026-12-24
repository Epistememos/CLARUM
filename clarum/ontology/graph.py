"""Graph data for the force-directed view: one rulebook, or every rulebook around the assets they share."""
from __future__ import annotations

from ..rulebook.refs import element_refs
from .store import Ontology


def graph_for_session(s, o: Ontology) -> dict:
    wf = s.workflow
    nodes, links = [], []
    known = set()
    for kind, e in wf.elements():
        nid = f"outcome_{e.id}" if kind == "outcome" else e.id
        nodes.append({"id": nid, "label": nid, "kind": kind, "certainty": e.certainty})
        known.add(nid)
    for src, dsts in element_refs(wf).items():
        links += [{"source": src, "target": d, "type": "uses"} for d in sorted(dsts) if d in known]
    mine = [l for l in o.links_for(s.id) if l.entity_id in o.entities]
    mapped = {l.entity_id for l in mine}
    shown = mapped | {a for eid in mapped for a in o.ancestors(eid)}  # with the categories above them
    nodes += [_entity_node(o, eid) for eid in sorted(shown)]
    links += _hierarchy_links(o, shown)
    for l in mine:
        nid = f"outcome_{l.element_id}" if l.element_kind == "outcome" else l.element_id
        if nid in known:
            links.append({"source": nid, "target": f"entity:{l.entity_id}", "type": l.role})
    for r in o.relations:
        if r.source in mapped and r.target in mapped:
            links.append({"source": f"entity:{r.source}", "target": f"entity:{r.target}", "type": r.type})
    return {"nodes": nodes, "links": links}


def _entity_node(o: Ontology, eid: str) -> dict:
    """A general category (something other assets are kinds of) or a specific asset."""
    cat = o.is_category(eid)
    return {"id": f"entity:{eid}", "label": o.entities[eid].name, "kind": "category" if cat else "entity",
            "certainty": "confirmed", "shared": len(o.rulebooks_under(eid) if cat else o.rulebooks_for(eid))}


def _hierarchy_links(o: Ontology, shown: set[str]) -> list[dict]:
    return [{"source": f"entity:{eid}", "target": f"entity:{o.entities[eid].kind_of}", "type": "kind_of"}
            for eid in sorted(shown) if o.entities[eid].kind_of in shown]


def graph_all(o: Ontology, titles: dict[str, str]) -> dict:
    """Every asset in use, the categories above them, every rulebook, and which rulebook maps to which asset."""
    shown = o.in_use()
    nodes = [_entity_node(o, eid) for eid in sorted(shown)]
    pairs = sorted({(l.session_id, l.entity_id) for l in o.links if l.entity_id in shown})
    for sid in sorted({p[0] for p in pairs}):
        nodes.append({"id": f"rulebook:{sid}", "label": titles.get(sid, sid), "kind": "rulebook", "certainty": "confirmed"})
    links = [{"source": f"rulebook:{sid}", "target": f"entity:{eid}", "type": "maps_to"} for sid, eid in pairs]
    links += _hierarchy_links(o, shown)
    links += [{"source": f"entity:{r.source}", "target": f"entity:{r.target}", "type": r.type}
              for r in o.relations if r.source in shown and r.target in shown]
    return {"nodes": nodes, "links": links}
