"""Everything a finished rulebook produces, in one folder and one zip."""
from __future__ import annotations

import zipfile
from pathlib import Path

from .. import storage
from ..config import OUTPUTS_DIR
from ..interview.session import Session
from ..ontology import store as ontology
from ..rulebook import compiler
from ..rulebook.render import rulebook_markdown
from .obsidian import slug, write_obsidian, write_ontology_vault
from .pdf import write_pdf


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
    onto = ontology.load()
    vault = write_obsidian(wf, out / "obsidian_vault", s.id, onto)
    files["vault"] = vault
    titles = {x["id"]: x["title"] for x in storage.list_sessions()}
    files["ontology_vault"] = write_ontology_vault(onto, titles, out / "ontology_vault")

    zpath = out / f"clarum_{name}_v{wf.version}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for key, f in files.items():
            # the vaults are folders
            if key in ("vault", "ontology_vault"):
                for p in f.rglob("*"):
                    if p.is_file():
                        z.write(p, Path(f.name) / p.relative_to(f))
            else:
                z.write(f, f.name)
    files["zip"] = zpath
    return files
