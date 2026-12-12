"""Shared ontology of business assets.

Every rulebook talks about real-world things: invoices, employees, vendors,
ledger accounts... The ontology is ONE store shared by all rulebooks, so two
workflows that mention the same asset (even with different words) point to
the same entity. That is what lets rulebooks be compared, combined and
queried by asset.

    entity  : a business asset (invoice, ledger_account, employee...)
    kind_of : entity -> its general category. Each rulebook names the asset it really handles
              (employee_expense_report, it_ledger_expense), and those specific assets sit
              under one general category (expense) that connects them all.
    link    : rulebook element -> entity, with a role (attribute_of, describes, concerns, applies_to)
    relation: entity -> entity (expense_report submitted_by employee)

The mapping is proposed by the model (one call per rulebook), then validated and
merged by code: entity ids must be valid, links must point to existing
elements and entities, existing entities are reused instead of duplicated, and
the kind_of hierarchy can never loop. The ontology never affects the compiled
decision logic.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from pydantic import BaseModel, Field

from . import prompts
from .config import DATA_DIR
from .ir import ID_RE

ONTOLOGY_FILE = DATA_DIR / "ontology.json"
ROLES = ("attribute_of", "identifies", "describes", "concerns", "applies_to")


class Entity(BaseModel):
    id: str
    name: str
    description: str = ""
    aliases: list[str] = Field(default_factory=list)
    kind_of: str = ""  # id of the general category this asset is a kind of ("" for a top-level asset)
    created: str = Field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))


class Link(BaseModel):
    session_id: str
    workflow: str
    element_id: str
    element_kind: str
    entity_id: str
    role: str = "concerns"


class Relation(BaseModel):
    source: str
    type: str
    target: str
    session_ids: list[str] = Field(default_factory=list)


class Ontology(BaseModel):
    entities: dict[str, Entity] = Field(default_factory=dict)
    links: list[Link] = Field(default_factory=list)
    relations: list[Relation] = Field(default_factory=list)

    def links_for(self, session_id: str) -> list[Link]:
        return [l for l in self.links if l.session_id == session_id]

    def rulebooks_for(self, entity_id: str) -> dict[str, str]:
        """session id -> workflow name, for every rulebook mapped to this entity."""
        return {l.session_id: l.workflow for l in self.links if l.entity_id == entity_id}

    def ancestors(self, entity_id: str) -> list[str]:
        """General categories above an entity, nearest first (stops safely on a broken chain)."""
        out, cur = [], self.entities.get(entity_id)
        while cur is not None and cur.kind_of and cur.kind_of not in out and cur.kind_of != entity_id:
            out.append(cur.kind_of)
            cur = self.entities.get(cur.kind_of)
        return out

    def kinds(self, entity_id: str) -> list[str]:
        """Entities that are directly a kind of this one."""
        return sorted(e.id for e in self.entities.values() if e.kind_of == entity_id)

    def is_category(self, entity_id: str) -> bool:
        return any(e.kind_of == entity_id for e in self.entities.values())

    def rulebooks_under(self, entity_id: str) -> dict[str, str]:
        """Rulebooks mapped to this entity or to any kind of it, however deep."""
        return {l.session_id: l.workflow for l in self.links
                if l.entity_id == entity_id or entity_id in self.ancestors(l.entity_id)}

    def in_use(self) -> set[str]:
        """Entities some rulebook maps to, plus their categories. The others are leftovers from older mappings."""
        used = {l.entity_id for l in self.links if l.entity_id in self.entities}
        return used | {a for eid in used for a in self.ancestors(eid)}


def load() -> Ontology:
    if ONTOLOGY_FILE.exists():
        return Ontology.model_validate_json(ONTOLOGY_FILE.read_text(encoding="utf-8"))
    return Ontology()


def save(o: Ontology) -> None:
    ONTOLOGY_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = ONTOLOGY_FILE.with_suffix(".json.tmp")
    tmp.write_text(o.model_dump_json(indent=1), encoding="utf-8")
    tmp.replace(ONTOLOGY_FILE)


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
    return s if ID_RE.match(s or "") else ""


def merge(o: Ontology, session_id: str, workflow_name: str, elements: dict[str, str], proposal: dict) -> list[str]:
    """Validate a mapping proposal and merge it into the ontology. Returns notes about what was refused."""
    notes: list[str] = []
    for raw in proposal.get("entities", []):
        eid = _slug(raw.get("id", ""))
        if not eid:
            notes.append(f"invalid entity id {raw.get('id')!r}")
            continue
        aliases = sorted({a.strip().lower() for a in raw.get("aliases", []) if a and a.strip()})
        if eid in o.entities:  # reuse: only enrich aliases / missing description
            ent = o.entities[eid]
            ent.aliases = sorted(set(ent.aliases) | set(aliases))
            if not ent.description and raw.get("description"):
                ent.description = raw["description"]
        else:
            o.entities[eid] = Entity(id=eid, name=raw.get("name") or eid.replace("_", " "),
                                     description=raw.get("description", ""), aliases=aliases)

    # second pass, once every proposed entity exists: place each one under its general category
    for raw in proposal.get("entities", []):
        eid, parent = _slug(raw.get("id", "")), _slug(raw.get("kind_of") or "")
        if not eid or not parent or parent == eid:
            continue
        ent = o.entities[eid]
        if ent.kind_of == parent:
            continue
        if ent.kind_of:  # an existing placement is never silently changed
            notes.append(f"{eid} is already a kind of {ent.kind_of}; kept it (proposed: {parent})")
            continue
        if parent not in o.entities:  # the category was named but not described: create it
            o.entities[parent] = Entity(id=parent, name=parent.replace("_", " "))
        if eid in o.ancestors(parent) + [parent]:
            notes.append(f"refused: {eid} kind of {parent} would make a loop")
            continue
        ent.kind_of = parent

    new_links: list[Link] = []
    seen = set()
    for raw in proposal.get("links", []):
        el, ent, role = raw.get("element_id", ""), _slug(raw.get("entity_id", "")), raw.get("role", "concerns")
        if el not in elements:
            notes.append(f"link to unknown element {el!r}")
            continue
        if ent not in o.entities:
            notes.append(f"link to unknown entity {raw.get('entity_id')!r}")
            continue
        if (el, ent) in seen:
            continue
        seen.add((el, ent))
        new_links.append(Link(session_id=session_id, workflow=workflow_name, element_id=el, element_kind=elements[el],
                              entity_id=ent, role=role if role in ROLES else "concerns"))
    # a rulebook's mapping is replaced as a whole: re-mapping never leaves stale links
    o.links = [l for l in o.links if l.session_id != session_id] + new_links

    for raw in proposal.get("relations", []):
        src, tgt, typ = _slug(raw.get("source", "")), _slug(raw.get("target", "")), _slug(raw.get("type", "")) or "related_to"
        if src not in o.entities or tgt not in o.entities or src == tgt:
            continue
        existing = next((r for r in o.relations if (r.source, r.type, r.target) == (src, typ, tgt)), None)
        if existing:
            if session_id not in existing.session_ids:
                existing.session_ids.append(session_id)
        else:
            o.relations.append(Relation(source=src, type=typ, target=tgt, session_ids=[session_id]))
    return notes


def workflow_elements(wf) -> dict[str, str]:
    return {e.id: kind for kind, e in wf.elements()}


def _element_brief(wf) -> list[dict]:
    out = []
    for kind, e in wf.elements():
        text = getattr(e, "name", "") or getattr(e, "question", "") or e.description or getattr(e, "explanation", "")
        extra = getattr(e, "definition", "") or getattr(e, "expression", "") or " AND ".join(getattr(e, "when", []) or [])
        out.append({"id": e.id, "kind": kind, "text": text[:160], "detail": extra[:160]})
    return out


def map_session(s) -> list[str]:
    """One model call: map this rulebook's elements to (existing or new) entities, then merge by code."""
    from .engine import _llm  # local import: engine imports nothing from here

    o = load()
    used = o.in_use()  # leftovers from older mappings are not offered for reuse
    known = [{"id": e.id, "name": e.name, "aliases": e.aliases, "description": e.description[:120], "kind_of": e.kind_of,
              "category": o.is_category(e.id)} for e in o.entities.values() if e.id in used]
    user = (f"<existing_entities>\n{json.dumps(known)}\n</existing_entities>\n\n"
            f"<workflow name=\"{s.workflow.meta.name}\">\n{s.workflow.meta.purpose}\n</workflow>\n\n"
            f"<elements>\n{json.dumps(_element_brief(s.workflow))}\n</elements>")
    from .engine import trace_call

    llm = _llm(s)
    out = llm.call(purpose="ontology", system=prompts.ONTOLOGY_SYSTEM, user=user, schema=prompts.ONTOLOGY_SCHEMA)
    trace_call(s, llm, "map rulebook to business assets")
    before = set(o.entities)
    notes = merge(o, s.id, s.workflow.meta.name, workflow_elements(s.workflow), out)
    save(o)
    mine = o.links_for(s.id)
    ents = sorted({l.entity_id for l in mine})
    s.trace("action", "update shared ontology", [f"{len(mine)} links to {len(ents)} assets"]
            + [f"{'+' if e not in before else '='} asset {e}" + (f" (shared by {len(o.rulebooks_for(e))} rulebooks)" if len(o.rulebooks_for(e)) > 1 else "")
               for e in ents[:6]] + ([f"{len(notes)} refused" ] if notes else []))
    return notes


# ---- graph data (for the force-directed view) -----------------------------------------------

def graph_for_session(s, o: Ontology) -> dict:
    from .export import _refs

    wf = s.workflow
    nodes, links = [], []
    known = set()
    for kind, e in wf.elements():
        nid = f"outcome_{e.id}" if kind == "outcome" else e.id
        nodes.append({"id": nid, "label": nid, "kind": kind, "certainty": e.certainty})
        known.add(nid)
    for src, dsts in _refs(wf).items():
        links += [{"source": src, "target": d, "type": "uses"} for d in dsts if d in known]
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
