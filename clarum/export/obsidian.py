"""Obsidian vaults: one rulebook as linked notes, and the shared ontology of all rulebooks."""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from ..rulebook.catalog import describe
from ..rulebook.ir import CERTAINTY_HELP, Workflow
from ..rulebook.refs import element_refs
from ..rulebook.render import POLICY_TEXT

# Obsidian graph colours (RGB ints), same palette as the app: off-white, warm grey, light rose
COLORS = {"confirmed": 0xEFE8DC, "stated": 0xBDB4A6, "inferred": 0xE8A1AC, "suggested": 0xC97B88}

ASSET_COLOR, RULEBOOK_COLOR = 0xE8A1AC, 0xEFE8DC


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "workflow"


def _asset_note(eid: str) -> str:
    return f"asset_{eid}"


def _graph_json(root: Path, groups: list[tuple[str, int]]) -> None:
    obs = root / ".obsidian"
    obs.mkdir(parents=True, exist_ok=True)
    graph = {"colorGroups": [{"query": q, "color": {"a": 1, "rgb": rgb}} for q, rgb in groups],
             "showTags": False, "showAttachments": False, "showOrphans": True}
    (obs / "graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")


def write_obsidian(wf: Workflow, root: Path, session_id: str | None = None, onto=None) -> Path:
    """One note per element, linked to what it uses and (if mapped) to the assets it is about."""
    if root.exists():
        shutil.rmtree(root)
    links = onto.links_for(session_id) if (onto is not None and session_id) else []
    about: dict[str, list] = {}
    for l in links:
        about.setdefault(l.element_id, []).append(l)
    folders = {"input": "Data dictionary/Inputs", "term": "Data dictionary/Terms", "derived": "Data dictionary/Derived values",
               "decision": "Decisions", "rule": "Rules", "judgment": "Judgments", "outcome": "Outcomes"}
    refs = element_refs(wf)
    outcome_ids = {o.id for o in wf.outcomes}
    for kind, e in wf.elements():
        name = f"outcome_{e.id}" if kind == "outcome" else e.id
        folder = root / folders[kind]
        folder.mkdir(parents=True, exist_ok=True)
        tags = [f"certainty/{e.certainty}", f"kind/{kind}", f"origin/{e.source.origin}"]
        body = [
            "---",
            f"kind: {kind}",
            f"certainty: {e.certainty}",
            f"origin: {e.source.origin}",
            f"turn: {e.source.turn if e.source.turn is not None else ''}",
            "tags: [" + ", ".join(tags) + "]",
            "---",
            f"# {getattr(e, 'name', '') or name}",
            "",
            f"> Certainty: **{e.certainty}**: {CERTAINTY_HELP[e.certainty]}",
            "",
        ]
        if e.description:
            body += [e.description, ""]
        if kind == "input":
            body += [f"- Type: `{e.type}`" + (f" ({', '.join(e.allowed_values)})" if e.allowed_values else ""),
                     f"- Required: {'yes' if e.required else 'no'}", f"- Unit: {e.unit or '-'}",
                     *([f"- Looked up: {describe(e.lookup)}"] if e.lookup else []), ""]
        elif kind == "term":
            body += [f"**Definition:** {e.definition}", ""]
        elif kind == "derived":
            body += [f"`{e.id} = {e.expression}`", ""]
        elif kind == "rule":
            body += ["**When:** " + (" AND ".join(f"`{w}`" for w in e.when) or "always"), f"**Then:** `{e.output}`", "", e.explanation, ""]
        elif kind == "decision":
            body += [f"**Question:** {e.question}", f"**Policy:** {POLICY_TEXT[e.hit_policy]}", ""]
        elif kind == "judgment":
            body += [f"**Question:** {e.question}", "", "Criteria:"] + [f"- {c}" for c in e.criteria] + [""]
        elif kind == "outcome":
            body += [f"**Action:** {e.action}", e.meaning, ""]
        if e.source.quote:
            body += [f"**Source** ({e.source.origin}, turn {e.source.turn}): “{e.source.quote}”", ""]
        if e.source.url:
            body += [f"Reference: {e.source.url}", ""]
        uses = sorted(r for r in refs.get(e.id, set()) if r != name and (wf.find(r) or r.removeprefix("outcome_") in outcome_ids))
        if uses:
            body += ["## Uses"] + [f"- [[{u}]]" for u in uses] + [""]
        if e.derived_from:
            body += ["## Stems from"] + [f"- [[{d}]]" for d in e.derived_from] + [""]
        if about.get(e.id):
            body += ["## About"] + [f"- [[{_asset_note(l.entity_id)}|{onto.entities[l.entity_id].name}]] ({l.role.replace('_', ' ')})"
                                    for l in about[e.id]] + [""]
        (folder / f"{name}.md").write_text("\n".join(body), encoding="utf-8")

    if links:
        adir = root / "Assets"
        adir.mkdir(parents=True, exist_ok=True)
        mapped = {l.entity_id for l in links if l.entity_id in onto.entities}
        shown = mapped | {a for eid in mapped for a in onto.ancestors(eid)}  # with the categories above them
        for eid in sorted(shown):
            body = _asset_body(onto, eid, shown)
            others = {k: v for k, v in onto.rulebooks_under(eid).items() if k != session_id}
            if others:
                body += ["## Also used by other rulebooks"] + [f"- {v}" for v in others.values()] + [""]
            (adir / f"{_asset_note(eid)}.md").write_text("\n".join(body), encoding="utf-8")

    (root / "README.md").write_text(
        f"# {wf.meta.name}\n\n{wf.meta.purpose}\n\nOpen this folder as an Obsidian vault and open the Graph view. "
        "Colours show certainty:\n\n" + "\n".join(f"- {k}: {v}" for k, v in CERTAINTY_HELP.items()) + "\n", encoding="utf-8")
    _graph_json(root, [("tag:#kind/category", ASSET_COLOR), ("tag:#kind/asset", ASSET_COLOR)]
                + [(f"tag:#certainty/{c}", rgb) for c, rgb in COLORS.items()])
    return root


def write_ontology_vault(onto, titles: dict[str, str], root: Path) -> Path:
    """The shared ontology across ALL rulebooks: one note per asset and per rulebook."""
    if root.exists():
        shutil.rmtree(root)
    (root / "Assets").mkdir(parents=True)
    (root / "Rulebooks").mkdir(parents=True)
    book_note = {sid: f"rulebook_{slug(titles.get(sid, sid))}_{sid[:6]}" for sid in {l.session_id for l in onto.links}}
    shown = onto.in_use()  # assets no rulebook maps to any more are left out
    for eid in sorted(shown):
        books = onto.rulebooks_for(eid)
        body = _asset_body(onto, eid, shown)
        if books:
            body += ["## Rulebooks that use it"] + [f"- [[{book_note[k]}|{titles.get(k, v)}]]" for k, v in books.items()] + [""]
        (root / "Assets" / f"{_asset_note(eid)}.md").write_text("\n".join(body), encoding="utf-8")
    for sid, note in book_note.items():
        mine = onto.links_for(sid)
        body = ["---", "kind: rulebook", "tags: [kind/rulebook]", "---", f"# {titles.get(sid, sid)}", "", "## Assets"]
        for eid in sorted({l.entity_id for l in mine}):
            els = ", ".join(f"`{l.element_id}`" for l in mine if l.entity_id == eid)
            body.append(f"- [[{_asset_note(eid)}|{onto.entities[eid].name}]]: {els}")
        (root / "Rulebooks" / f"{note}.md").write_text("\n".join(body) + "\n", encoding="utf-8")
    (root / "README.md").write_text("# Shared ontology\n\nEvery business asset mentioned by any rulebook, and which rulebooks "
                                    "map to it. Open as an Obsidian vault and use the Graph view.\n", encoding="utf-8")
    _graph_json(root, [("tag:#kind/category", ASSET_COLOR), ("tag:#kind/asset", ASSET_COLOR), ("tag:#kind/rulebook", RULEBOOK_COLOR)])
    return root


def _asset_body(onto, eid: str, shown: set[str]) -> list[str]:
    """Note text for one asset: what it is, its category or its kinds, and its relations (within the shown notes)."""
    ent = onto.entities[eid]
    kind = "category" if onto.is_category(eid) else "asset"
    link = lambda x: f"[[{_asset_note(x)}|{onto.entities[x].name}]]"  # noqa: E731
    body = ["---", f"kind: {kind}", f"tags: [kind/{kind}]", "---", f"# {ent.name}", "", ent.description, ""]
    if ent.aliases:
        body += ["Also called: " + ", ".join(ent.aliases), ""]
    if ent.kind_of in shown:
        body += [f"A kind of {link(ent.kind_of)}.", ""]
    kinds = [k for k in onto.kinds(eid) if k in shown]
    if kinds:
        body += ["## Kinds"] + [f"- {link(k)}" for k in kinds] + [""]
    rel = [r for r in onto.relations if eid in (r.source, r.target) and r.source in shown and r.target in shown]
    if rel:
        body += ["## Relations"] + [f"- {link(r.source)} {r.type.replace('_', ' ')} {link(r.target)}" for r in rel] + [""]
    return body
