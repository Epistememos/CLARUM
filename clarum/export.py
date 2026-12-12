"""Exports: PDF rulebook, Obsidian knowledge graph, Python module + tests, model JSON."""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from pathlib import Path

from fpdf import FPDF

from . import compiler
from .config import OUTPUTS_DIR
from .engine import Session
from .ir import CERTAINTY_HELP, SYSTEM_OUTCOMES, Workflow
from .render import POLICY_TEXT, rulebook_markdown

# Obsidian graph colours (RGB ints), same palette as the app: off-white, warm grey, light rose
COLORS = {"confirmed": 0xEFE8DC, "stated": 0xBDB4A6, "inferred": 0xE8A1AC, "suggested": 0xC97B88}
ASSET_COLOR, RULEBOOK_COLOR = 0xE8A1AC, 0xEFE8DC


def _asset_note(eid: str) -> str:
    return f"asset_{eid}"


def _graph_json(root: Path, groups: list[tuple[str, int]]) -> None:
    obs = root / ".obsidian"
    obs.mkdir(parents=True, exist_ok=True)
    graph = {"colorGroups": [{"query": q, "color": {"a": 1, "rgb": rgb}} for q, rgb in groups],
             "showTags": False, "showAttachments": False, "showOrphans": True}
    (obs / "graph.json").write_text(json.dumps(graph, indent=2), encoding="utf-8")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "workflow"


# ---- Obsidian --------------------------------------------------------------------------

def _refs(wf: Workflow) -> dict[str, set[str]]:
    """element id -> ids it uses (for 'Uses' links)."""
    from . import expr as X

    def safe(t):
        try:
            return X.names(t)
        except X.ExprError:
            return set()

    refs: dict[str, set[str]] = {}
    for d in wf.derived:
        refs[d.id] = safe(d.expression)
    for j in wf.judgments:
        refs[j.id] = set(j.inputs)
    for dec in wf.decisions:
        refs[dec.id] = {r.id for r in dec.rules}
        for r in dec.rules:
            refs[r.id] = set().union(*[safe(w) for w in r.when]) if r.when else set()
            refs[r.id].add(f"outcome_{r.output}" if dec.id == wf.meta.final_decision else dec.id)
    for t in wf.terms:
        refs[t.id] = set(t.maps_to)
    return refs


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
    refs = _refs(wf)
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
                     f"- Required: {'yes' if e.required else 'no'}", f"- Unit: {e.unit or '-'}", ""]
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


# ---- PDF -------------------------------------------------------------------------------

class _PDF(FPDF):
    font_name = "Helvetica"

    def setup_fonts(self) -> None:
        win = Path("C:/Windows/Fonts")
        if (win / "arial.ttf").exists():
            self.add_font("Arial", "", str(win / "arial.ttf"))
            self.add_font("Arial", "B", str(win / "arialbd.ttf"))
            self.add_font("Arial", "I", str(win / "ariali.ttf"))
            self.font_name = "Arial"

    def txt(self, s: str) -> str:
        s = s or ""
        if self.font_name == "Helvetica":
            s = s.encode("latin-1", "replace").decode("latin-1")
        return s

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font(self.font_name, "I", 8)
        self.cell(0, 8, f"Generated by CLARUM - page {self.page_no()}", align="C")


def write_pdf(wf: Workflow, path: Path) -> Path:
    pdf = _PDF()
    pdf.setup_fonts()
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()
    F = pdf.font_name

    def h(text, size=14):
        pdf.ln(2)
        pdf.set_font(F, "B", size)
        pdf.multi_cell(0, 7, pdf.txt(text))
        pdf.ln(1)

    def p(text, style="", size=10):
        pdf.set_font(F, style, size)
        pdf.multi_cell(0, 5, pdf.txt(text))
        pdf.ln(1)

    def table(header, rows, widths):
        pdf.set_font(F, "", 8)
        with pdf.table(col_widths=widths, text_align="LEFT", line_height=4.5) as t:
            r = t.row()
            for c in header:
                r.cell(pdf.txt(c))
            for row in rows:
                r = t.row()
                for c in row:
                    r.cell(pdf.txt(str(c)))
        pdf.ln(2)

    h(wf.meta.name, 20)
    p(wf.meta.purpose)
    p(f"Model version {wf.version}. Every rule below is traceable to the expert's words, an explicit confirmation, or an accepted best practice.", "I", 9)

    h("1. Input contract")
    table(["Field", "Type", "Required", "Allowed values / unit", "Meaning", "Certainty"],
          [[i.id, i.type, "yes" if i.required else "no", ", ".join(i.allowed_values) or i.unit, i.description, i.certainty] for i in wf.inputs],
          (22, 12, 12, 30, 50, 14))

    h("2. Definitions")
    for t in wf.terms:
        p(f"{t.name}: {t.definition}" + (f" (see {', '.join(t.maps_to)})" if t.maps_to else ""))
    for d in wf.derived:
        p(f"{d.id} ({d.type}) = {d.expression}. {d.description}")

    h("3. Decisions")
    for n, d in enumerate(wf.decisions, 1):
        final = " (final decision)" if d.id == wf.meta.final_decision else ""
        h(f"3.{n} {d.question}{final}", 11)
        p(f"Possible results: {', '.join(d.outputs)}. {POLICY_TEXT[d.hit_policy]}", size=9)
        table(["#", "Rule", "When", "Then", "Why", "Certainty"],
              [[k, r.id, " AND ".join(r.when) or "always (otherwise)", r.output, r.explanation or r.description, r.certainty] for k, r in enumerate(d.rules, 1)],
              (6, 26, 46, 24, 44, 14))

    if wf.judgments:
        h("4. Judgment steps")
        for j in wf.judgments:
            p(f"{j.question} ({j.id})", "B")
            for c in j.criteria:
                p(f"  - {c}", size=9)
            p(f"Possible answers: {', '.join(j.outputs)}", size=9)

    h("5. Outcomes")
    for o in wf.outcomes:
        p(f"{o.id}: action {o.action}. {o.meaning or o.description}")
    for k, v in SYSTEM_OUTCOMES.items():
        p(f"{k}: {v}")

    if wf.rejected:
        h("6. Practices considered and rejected")
        for r in wf.rejected:
            p(f"{r.summary}: {r.reason}")

    if wf.tests:
        h("7. Validated test cases")
        table(["Case", "Kind", "Record", "Expected"],
              [[t.name, t.kind, ", ".join(f"{k}={v}" for k, v in t.record.items()), t.expected_outcome] for t in wf.tests],
              (40, 16, 100, 24))

    pdf.output(str(path))
    return path


# ---- everything ------------------------------------------------------------------------

def export_all(s: Session) -> dict[str, Path]:
    wf = s.workflow
    out = OUTPUTS_DIR / s.id
    out.mkdir(parents=True, exist_ok=True)
    name = slug(wf.meta.name)
    module_name = f"workflow_{name}"
    files = {
        "rulebook_md": out / "rulebook.md",
        "rulebook_pdf": out / "rulebook.pdf",
        "code": out / f"{module_name}.py",
        "tests": out / f"test_{module_name}.py",
        "model": out / "model.json",
    }
    files["rulebook_md"].write_text(rulebook_markdown(wf), encoding="utf-8")
    write_pdf(wf, files["rulebook_pdf"])
    compiler.write_module(wf, str(files["code"]))
    files["tests"].write_text(compiler.compile_tests(wf, module_name), encoding="utf-8")
    files["model"].write_text(wf.model_dump_json(indent=2), encoding="utf-8")
    from . import ontology, storage

    onto = ontology.load()
    vault = write_obsidian(wf, out / "obsidian_vault", s.id, onto)
    files["vault"] = vault
    titles = {x["id"]: x["title"] for x in storage.list_sessions()}
    files["ontology_vault"] = write_ontology_vault(onto, titles, out / "ontology_vault")

    zpath = out / f"clarum_{name}_v{wf.version}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for key, f in files.items():
            if key in ("vault", "ontology_vault"):
                for p in f.rglob("*"):
                    if p.is_file():
                        z.write(p, Path(f.name) / p.relative_to(f))
            else:
                z.write(f, f.name)
    files["zip"] = zpath
    return files
