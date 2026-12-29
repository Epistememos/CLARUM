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
import re
import threading
from contextlib import contextmanager

from pydantic import BaseModel, Field

from .. import files
from ..config import DATA_DIR
from ..rulebook.ir import ID_RE

ONTOLOGY_FILE = DATA_DIR / "ontology.json"
_LOCK = threading.Lock()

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
    return files.load(Ontology, ONTOLOGY_FILE) if ONTOLOGY_FILE.exists() else Ontology()


def save(o: Ontology) -> None:
    files.save(ONTOLOGY_FILE, o)


@contextmanager
def changing():
    """The newest ontology, to change and save in one go: every rulebook shares it, so a save must not erase another's."""
    with _LOCK:
        o = load()
        yield o
        save(o)


def forget(session_id: str) -> None:
    """Drop a deleted rulebook's links; the assets it shared with others stay."""
    with changing() as o:
        o.links = [l for l in o.links if l.session_id != session_id]


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text).lower()).strip("_")
    return s if ID_RE.match(s or "") else ""


def merge(o: Ontology, session_id: str, workflow_name: str, elements: dict[str, str], proposal: dict) -> list[str]:
    """Validate a mapping proposal and merge it into the ontology. Returns notes about what was refused."""
    # first pass: the assets themselves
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

    # the same relation from several rulebooks is kept once, with all of them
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
